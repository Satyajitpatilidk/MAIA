"""One lookup per normalized public address per batch. No storage or network by default."""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace

from .addresses import Address, check, masked
from .clean import Batch
from .config import GeoSettings
from .providers import (
    DBIP,
    Answer,
    GeoLite,
    GeoProvider,
    IPinfoLite,
    Overrides,
    Unavailable,
)


@dataclass
class Result:
    prefix: str
    status: str
    location: Answer | None
    confidence: str
    reason: str
    sources: dict[str, Answer | None]
    warnings: dict[str, str]

    @property
    def precision(self):
        for field in ("city", "region", "country"):
            if getattr(self.location, field, None):
                return field
        return "unknown"


def confidence(a: Answer | None, b: Answer | None, countries: set[str], cfg: GeoSettings):
    if not a or not b or not a.country or not b.country:
        return "low", "Missing city database evidence"
    if a.country.upper() != b.country.upper() or (countries and countries != {a.country.upper()}):
        return "low", "Country disagreement"
    if a.region and b.region and a.region.casefold() != b.region.casefold():
        return "low", "Region disagreement"
    radius = a.accuracy_radius
    if not radius or radius > cfg.medium_km:
        return "low", "Missing or large accuracy radius"
    if not a.city or not b.city:
        return "low", "Missing city"
    if a.city.casefold() != b.city.casefold():
        if a.region and b.region:
            return "medium", "Region and country agree, cities differ"
        return "low", "Cities differ without a matching region"
    if radius > cfg.high_km:
        return "medium", "City agreement with moderate radius"
    if not countries:
        return "medium", "City agreement without a log country check"
    return "high", "City and log country agree within the small radius threshold"


class Engine:
    def __init__(
        self,
        cfg: GeoSettings,
        geolite: GeoProvider,
        dbip: GeoProvider,
        overrides: GeoProvider | None = None,
        enrichment: GeoProvider | None = None,
    ):
        self.cfg = cfg
        self.providers = {"override": overrides or Overrides(), "geolite": geolite, "dbip": dbip}
        if enrichment and cfg.ipinfo_enabled:
            self.providers["ipinfo"] = enrichment

    def lookup(self, addr: Address, countries: set[str]) -> Result:
        if check(str(addr)).status != "ok":
            raise ValueError("Only public addresses can be looked up")
        sources, warnings = {}, {}
        for name, provider in self.providers.items():
            try:
                sources[name] = provider.lookup(addr)
                if getattr(provider, "stale", False):
                    warnings[name] = "City database needs updating"
            except Unavailable as exc:
                warnings[name] = str(exc)
        a, b = sources.get("geolite"), sources.get("dbip")
        location = sources.get("override")
        if location:
            level, reason = "verified", "Verified by team"
        elif a or b:
            location = a or b
            level, reason = confidence(a, b, countries, self.cfg)
        else:
            if "geolite" not in sources or "dbip" not in sources:
                raise Unavailable(" ".join(warnings.values()))
            return Result(
                masked(addr), "not_found", None, "unknown", "No city database match", sources, warnings
            )
        if info := sources.get("ipinfo"):
            location = replace(
                location, organisation=info.organisation, asn=info.asn, continent=info.continent
            )
        if not location.city:
            location = replace(location, lat=None, lon=None, accuracy_radius=None)
        return Result(masked(addr), "ok", location, level, reason, sources, warnings)

    def analyze(self, batch: Batch) -> dict[Address, Result | Unavailable]:
        # Join by transient address, never by masked prefix (two visitors can share it).
        results = {}
        for addr, codes in batch.addresses.items():
            try:
                results[addr] = self.lookup(addr, codes)
            except Unavailable as exc:
                # Preserve successful rows without retaining the failed lookup's traceback.
                results[addr] = Unavailable(str(exc))
        return results


@contextmanager
def configured_engine(cfg: GeoSettings, rules=()):
    with ExitStack() as stack:
        primary = GeoLite(cfg)
        stack.callback(primary.close)
        secondary = DBIP(cfg)
        stack.callback(secondary.close)
        yield Engine(cfg, primary, secondary, Overrides(rules), IPinfoLite(cfg))
