from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network

Address = IPv4Address | IPv6Address
SHARED = ip_network("100.64.0.0/10")
SPECIAL = tuple(
    map(
        ip_network,
        (
            "0.0.0.0/8",
            "192.0.0.0/24",
            "192.88.99.0/24",
            "64:ff9b::/96",
            "64:ff9b:1::/48",
            "100::/64",
            "2001::/23",
            "2002::/16",
            "3fff::/20",
            "5f00::/16",
        ),
    )
)
DOCUMENTATION = tuple(
    map(
        ip_network,
        (
            "192.0.2.0/24",
            "198.51.100.0/24",
            "203.0.113.0/24",
            "2001:db8::/32",
            "3fff::/20",
        ),
    )
)


@dataclass(frozen=True)
class Checked:
    address: Address | None
    reason: str | None = None

    @property
    def status(self):
        if self.address is None:
            return "invalid"
        return "private" if self.reason else "ok"


def check(raw: str) -> Checked:
    value = raw.strip()
    if not value:
        return Checked(None, "empty")
    if "/" in value:
        return Checked(None, "address_only")
    if "%" in value:
        return Checked(None, "scope_id")
    try:
        addr = ip_address(value)
    except ValueError:
        return Checked(None, "remove_port" if value.count(":") == 1 or "]:" in value else "syntax")
    if isinstance(addr, IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    for flag in ("unspecified", "loopback", "multicast", "link_local", "site_local"):
        if getattr(addr, "is_" + flag, False):
            return Checked(addr, flag)
    if any(addr in net for net in DOCUMENTATION):
        return Checked(addr, "documentation")
    if addr in SHARED:
        return Checked(addr, "shared")
    # Exclude transition and special-use networks even on older Python runtimes.
    if addr.is_reserved or any(addr in net for net in SPECIAL):
        return Checked(addr, "reserved")
    if not addr.is_global:
        return Checked(addr, "private")
    return Checked(addr)


def masked(addr: Address) -> str:
    return str(ip_network((addr, 24 if addr.version == 4 else 48), strict=False))
