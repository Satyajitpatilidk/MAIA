"""Growth Profile: the lead-generation facts about a company.

Stored under ``CompanyContext.profile["growth"]`` so it shares the existing
ownership checks, optimistic versioning and revision history. Everything here is
entered by the owner; the Reader never writes it, because results, proof
permissions and brand voice are facts only the company can confirm.
"""
from __future__ import annotations

from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

MAX_LIST_ITEMS = 30
MAX_ITEM_LENGTH = 300

CHANNELS = ("linkedin", "website_seo", "whatsapp", "webinar", "referral", "paid_ads", "youtube",
            "facebook", "instagram", "events", "partners", "other")

_PLATFORM_HOSTS: dict[str, tuple[str, ...]] = {
    "linkedin": ("linkedin.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "facebook": ("facebook.com", "fb.com"),
    "instagram": ("instagram.com",),
    "x": ("x.com", "twitter.com"),
    "whatsapp": ("wa.me", "whatsapp.com"),
}

_TEXT_LIMITS = {"ideal_customer": 2000, "company_size": 200, "brand_voice": 1000}


def _clean_text(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    if len(value) > limit:
        raise ValueError(f"Must be {limit} characters or fewer")
    return value or None


def _clean_list(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in values:
        text = _clean_text(raw, MAX_ITEM_LENGTH)
        if text is None or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        cleaned.append(text)
    return cleaned


def _public_https_url(value: str) -> str:
    value = value.strip()
    parsed = urlsplit(value)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Use an HTTP or HTTPS URL without embedded credentials")
    return urlunsplit(("https", parsed.netloc.lower(), parsed.path or "/", parsed.query, ""))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProofItem(_Strict):
    kind: Literal["case_study", "testimonial", "customer_reference", "customer_logo", "certification", "award", "other"]
    title: str = Field(min_length=1, max_length=200)
    detail: str | None = Field(default=None, max_length=2000)
    url: str | None = Field(default=None, max_length=2000)
    # Customer permission to use this publicly. Posts must never use proof without it.
    permission_granted: bool = False

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        cleaned = _clean_text(value, 200)
        if cleaned is None:
            raise ValueError("Title is required")
        return cleaned

    @field_validator("detail")
    @classmethod
    def _detail(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None

    @field_validator("url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _public_https_url(value)


class ChannelResult(_Strict):
    channel: Literal["linkedin", "website_seo", "whatsapp", "webinar", "referral", "paid_ads", "youtube",
                     "facebook", "instagram", "events", "partners", "other"]
    leads_per_month: int | None = Field(default=None, ge=0, le=1_000_000)
    qualified_leads_per_month: int | None = Field(default=None, ge=0, le=1_000_000)
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _qualified_not_above_total(self) -> "ChannelResult":
        if (self.leads_per_month is not None and self.qualified_leads_per_month is not None
                and self.qualified_leads_per_month > self.leads_per_month):
            raise ValueError("Qualified leads cannot exceed total leads")
        return self


class CurrentResults(_Strict):
    channels: list[ChannelResult] = Field(default_factory=list, max_length=len(CHANNELS))
    demos_per_month: int | None = Field(default=None, ge=0, le=1_000_000)
    close_rate_percent: float | None = Field(default=None, ge=0, le=100)
    average_deal_value_inr: int | None = Field(default=None, ge=0, le=10_000_000_000)
    sales_cycle_days: int | None = Field(default=None, ge=0, le=3650)

    @field_validator("channels")
    @classmethod
    def _unique_channels(cls, values: list[ChannelResult]) -> list[ChannelResult]:
        names = [item.channel for item in values]
        if len(names) != len(set(names)):
            raise ValueError("Each channel may appear only once")
        return values


class SocialAccount(_Strict):
    platform: Literal["linkedin", "youtube", "facebook", "instagram", "x", "whatsapp"]
    url: str = Field(min_length=8, max_length=2000)

    @model_validator(mode="after")
    def _host_matches_platform(self) -> "SocialAccount":
        self.url = _public_https_url(self.url)
        host = (urlsplit(self.url).hostname or "").lower()
        allowed = _PLATFORM_HOSTS[self.platform]
        if not any(host == domain or host.endswith("." + domain) for domain in allowed):
            raise ValueError(f"URL must be on {' or '.join(allowed)} for {self.platform}")
        return self


class GrowthProfile(_Strict):
    # Who we sell to
    ideal_customer: str | None = Field(default=None, max_length=2000)
    target_industries: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    target_regions: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    company_size: str | None = Field(default=None, max_length=200)
    buyer_roles: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    # What we say
    customer_problems: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    why_we_win: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    brand_voice: str | None = Field(default=None, max_length=1000)
    words_to_avoid: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    # What we can show and offer
    proof: list[ProofItem] = Field(default_factory=list, max_length=50)
    offers: list[str] = Field(default_factory=list, max_length=MAX_LIST_ITEMS)
    social_accounts: list[SocialAccount] = Field(default_factory=list, max_length=20)
    # Where we are today
    current_results: CurrentResults | None = None

    @field_validator("ideal_customer", "company_size", "brand_voice")
    @classmethod
    def _text(cls, value: str | None, info: ValidationInfo) -> str | None:
        return _clean_text(value, _TEXT_LIMITS[info.field_name])

    @field_validator("target_industries", "target_regions", "buyer_roles", "customer_problems",
                     "why_we_win", "words_to_avoid", "offers")
    @classmethod
    def _lists(cls, values: list[str]) -> list[str]:
        return _clean_list(values)

    @field_validator("social_accounts")
    @classmethod
    def _unique_accounts(cls, values: list[SocialAccount]) -> list[SocialAccount]:
        keys = [(item.platform, item.url.rstrip("/").lower()) for item in values]
        if len(keys) != len(set(keys)):
            raise ValueError("Each social account may appear only once")
        return values


def normalize_growth(value: Any) -> dict[str, Any] | None:
    """Validate and normalize a submitted Growth Profile; ``None`` clears it."""
    if value is None:
        return None
    return GrowthProfile.model_validate(value).model_dump(mode="json")


def _gap(key: str, severity: str, message: str) -> dict[str, str]:
    return {"key": key, "severity": severity, "message": message}


def growth_readiness(profile: dict[str, Any] | None) -> dict[str, Any]:
    """Turn the saved Growth Profile into the decisions later steps depend on.

    Missing proof or results are reported as gaps, not failures: they tell the
    owner what to create first. Only target and message gate ``ready``.
    """
    growth = (profile or {}).get("growth") or {}

    target_missing: list[str] = []
    if not growth.get("ideal_customer"):
        target_missing.append("ideal customer")
    if not (growth.get("target_industries") or growth.get("target_regions")):
        target_missing.append("target industry or region")
    if not growth.get("buyer_roles"):
        target_missing.append("buyer roles")

    message_missing: list[str] = []
    if not growth.get("customer_problems"):
        message_missing.append("customer problems")
    if not growth.get("why_we_win"):
        message_missing.append("why customers choose us")

    proof = growth.get("proof") or []
    usable_proof = [item for item in proof if item.get("permission_granted")]
    offers = growth.get("offers") or []
    results = growth.get("current_results") or {}
    has_baseline = bool(
        results.get("channels")
        or results.get("close_rate_percent") is not None
        or results.get("sales_cycle_days") is not None
        or results.get("demos_per_month") is not None
    )
    accounts = growth.get("social_accounts") or []

    gaps: list[dict[str, str]] = []
    if not proof:
        gaps.append(_gap("proof", "high", "No customer proof yet. Create 2 case studies first; ERP buyers check references before anything else."))
    elif not usable_proof:
        gaps.append(_gap("proof_permission", "high", "You have proof items but none with customer permission. Get permission before using them in posts."))
    elif len(usable_proof) < 2:
        gaps.append(_gap("proof_count", "medium", "Only 1 proof item can be used publicly. Aim for at least 2 case studies."))
    if not offers:
        gaps.append(_gap("offers", "medium", "No lead-capture offer yet (demo, webinar, checklist). Without one, posts have nothing to convert into leads."))
    if not has_baseline:
        gaps.append(_gap("baseline", "medium", "No current results recorded. Add leads per channel, close rate and sales cycle so improvements can be measured."))
    if not accounts:
        gaps.append(_gap("social_accounts", "low", "No social accounts recorded. Add your LinkedIn page and others so they can be analysed like competitors."))
    elif not any(item.get("platform") == "linkedin" for item in accounts):
        gaps.append(_gap("linkedin", "medium", "No LinkedIn page recorded. LinkedIn is the main channel for B2B software."))

    target = {"complete": not target_missing, "missing": target_missing,
              "industries": growth.get("target_industries") or [], "regions": growth.get("target_regions") or [],
              "buyer_roles": growth.get("buyer_roles") or []}
    message = {"complete": not message_missing, "missing": message_missing,
               "problems": growth.get("customer_problems") or [], "why_we_win": growth.get("why_we_win") or []}
    assets = {"proof_total": len(proof), "proof_usable": len(usable_proof), "offers": len(offers),
              "social_accounts": len(accounts)}
    return {
        "target": target,
        "message": message,
        "assets": assets,
        "baseline": {"recorded": has_baseline},
        "gaps": gaps,
        "ready": target["complete"] and message["complete"],
    }
