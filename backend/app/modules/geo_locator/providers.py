import json
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
from ipaddress import ip_network
from typing import Protocol

import geoip2.database
import maxminddb
from geoip2.errors import AddressNotFoundError

from .addresses import Address, check
from .config import GeoSettings


@dataclass(frozen=True)
class Answer:
    country: str | None = None  # ISO alpha-2
    region: str | None = None
    city: str | None = None
    lat: float | None = None
    lon: float | None = None
    accuracy_radius: int | None = None
    timezone: str | None = None
    postal: str | None = None
    continent: str | None = None
    asn: str | None = None
    organisation: str | None = None

    def __post_init__(self):
        if (self.lat is None) != (self.lon is None) or (
            self.lat is not None and not (-90 <= self.lat <= 90 and -180 <= self.lon <= 180)
        ):
            raise ValueError("Invalid coordinates")
        if self.accuracy_radius is not None and self.accuracy_radius <= 0:
            raise ValueError("Invalid accuracy radius")


class Unavailable(RuntimeError):
    """Safe setup or availability message without provider payloads or secrets."""


class GeoProvider(Protocol):
    def lookup(self, addr: Address) -> Answer | None: ...


class Overrides:
    """Caller supplies only rules already authorized for the run owner."""

    def __init__(self, rules=()):
        self.networks = {}
        for prefix, answer in rules:
            network = ip_network(prefix)
            if network in self.networks:
                raise ValueError("Duplicate override")
            self.networks[network] = answer
        self.lengths = sorted({n.prefixlen for n in self.networks}, reverse=True)

    def lookup(self, addr):
        for length in self.lengths:
            if length <= addr.max_prefixlen:
                network = ip_network((addr, length), strict=False)
                if network in self.networks:
                    return self.networks[network]
        return None


class CityDatabase:
    def __init__(self, cfg: GeoSettings):
        path = getattr(cfg, self.name + "_path")
        self.reader = None
        self.build_date = None
        self.stale = False
        self.setup = f"Install the {self.label} City .mmdb, set GEO_{self.name.upper()}_PATH and retry."
        if not path or not path.is_file():
            return
        try:
            self.reader = self.open_reader(str(path))
            meta = self.reader.metadata()
            if "city" not in meta.database_type.lower():
                raise ValueError("Expected City data")
            self.build_date = datetime.fromtimestamp(meta.build_epoch, timezone.utc)
            age = (datetime.now(timezone.utc) - self.build_date).days
            self.stale = age > getattr(cfg, self.name + "_max_age_days")
        except Exception:
            self.close()

    def close(self):
        if self.reader is not None:
            self.reader.close()
            self.reader = None

    def lookup(self, addr):
        if self.reader is None:
            raise Unavailable(self.setup)
        try:
            answer = self.read(str(addr))
            return answer if answer and (answer.country or answer.region or answer.city) else None
        except AddressNotFoundError:
            return None
        except Exception:
            raise Unavailable(self.setup) from None


class GeoLite(CityDatabase):
    name = "geolite"
    label = "GeoLite2"
    open_reader = staticmethod(geoip2.database.Reader)

    def read(self, ip):
        record = self.reader.city(ip)
        loc = record.location
        return Answer(
            record.country.iso_code,
            record.subdivisions.most_specific.name,
            record.city.name,
            loc.latitude,
            loc.longitude,
            loc.accuracy_radius,
            loc.time_zone,
            record.postal.code,
        )


class DBIP(CityDatabase):
    name = "dbip"
    label = "DB-IP Lite"
    open_reader = staticmethod(maxminddb.open_database)

    def read(self, ip):
        raw = self.reader.get(ip)
        if not raw:
            return None
        loc = raw.get("location") or {}
        region = (raw.get("subdivisions") or [{}])[-1]
        return Answer(
            raw.get("country", {}).get("iso_code"),
            region.get("names", {}).get("en"),
            raw.get("city", {}).get("names", {}).get("en"),
            loc.get("latitude"),
            loc.get("longitude"),
            loc.get("accuracy_radius"),
            loc.get("time_zone"),
            raw.get("postal", {}).get("code"),
        )


class IPinfoLite:
    def __init__(self, cfg: GeoSettings):
        self.enabled = cfg.ipinfo_enabled
        self.token = cfg.ipinfo_token

    def lookup(self, addr):
        if not self.enabled or check(str(addr)).status != "ok":
            return None
        if not self.token:
            raise Unavailable("Set GEO_IPINFO_TOKEN to enable IPinfo Lite.")
        conn = HTTPSConnection("api.ipinfo.io", timeout=5)
        try:
            conn.request(
                "GET",
                f"/lite/{addr}",
                headers={
                    "Authorization": "Bearer " + self.token.get_secret_value(),
                    "Accept": "application/json",
                },
            )
            response = conn.getresponse()
            if response.status == 404:
                return None
            if response.status != 200:
                raise Unavailable("IPinfo Lite unavailable. Check token and service status.")
            data = json.loads(response.read(16384))
            if not isinstance(data, dict):
                raise ValueError
            return Answer(
                country=data.get("country_code"),
                continent=data.get("continent"),
                asn=data.get("asn"),
                organisation=data.get("as_name"),
            )
        except (HTTPException, OSError, ValueError):
            raise Unavailable("IPinfo Lite request failed.") from None
        finally:
            conn.close()


class MlGeoProvider:
    def lookup(self, addr):
        return None
