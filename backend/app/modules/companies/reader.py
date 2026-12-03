"""Provider-neutral deterministic Reader for local and automated tests.

This development adapter extracts only explicitly labeled values. It never
calls an LLM or claims that an external provider processed the content.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ExtractedSuggestion:
    target_kind: str
    field_path: str
    proposed_value: object
    evidence: str
    confidence: float = 0.9


class ReaderProvider(Protocol):
    """Provider contract for deterministic local or future credential-backed readers."""

    provider_mode: str

    def extract(self, text: str) -> list[ExtractedSuggestion]: ...


PROFILE_LABELS = {
    "Company Name": ("context", "name"),
    "Website": ("context", "website"),
    "Industry": ("context", "industry"),
    "Description": ("context", "description"),
    "Business Description": ("context", "profile.business_description"),
    "Mission": ("context", "profile.mission"),
    "Vision": ("context", "profile.vision"),
    "Background": ("context", "profile.background"),
    "Founded Year": ("context", "profile.founded_year"),
    "Market Positioning": ("context", "profile.market_positioning"),
    "Differentiators": ("context", "profile.differentiators"),
}


def _parts(value: str) -> list[str]:
    return [part.strip() for part in value.split("|")]


def _list(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[;,]", value) if part.strip()]


def _number(value: str) -> float | None:
    if not value.strip():
        return None
    try:
        return float(value.strip())
    except ValueError:
        return None


class DeterministicFakeReaderProvider:
    provider_mode = "DETERMINISTIC_FAKE"

    def extract(self, text: str) -> list[ExtractedSuggestion]:
        """Read labeled lines; unrecognized content produces no facts/suggestions."""
        results: list[ExtractedSuggestion] = []
        for original_line in text.splitlines():
            line = original_line.strip().lstrip("-*• ")
            if not line or ":" not in line:
                continue
            label, value = line.split(":", 1)
            label = label.strip()
            value = value.strip()
            if not value:
                continue

            if label in PROFILE_LABELS:
                target, path = PROFILE_LABELS[label]
                proposed: object = value
                if path == "profile.founded_year":
                    if not re.fullmatch(r"\d{4}", value):
                        continue
                    proposed = int(value)
                elif path == "profile.differentiators":
                    proposed = _list(value)
                results.append(ExtractedSuggestion(target, path, proposed, line))
                continue

            if label in {"Product", "Service"}:
                values = _parts(value)
                results.append(ExtractedSuggestion(
                    "offering", "create",
                    {"offering_type": "PRODUCT" if label == "Product" else "SERVICE",
                     "name": values[0], "description": values[1] if len(values) > 1 else None,
                     "attributes": {}}, line,
                ))
                continue

            if label == "Audience":
                values = _parts(value)
                fields = ("name", "customer_type", "industry", "country", "state", "city", "needs", "buying_factors", "target_roles")
                row: dict[str, object] = {key: (values[i] if i < len(values) and values[i] else None)
                                          for i, key in enumerate(fields[:7])}
                row["buying_factors"] = _list(values[7]) if len(values) > 7 else []
                row["target_roles"] = _list(values[8]) if len(values) > 8 else []
                if row["name"]:
                    results.append(ExtractedSuggestion("audience", "create", row, line))
                continue

            if label == "Operating Location":
                values = _parts(value)
                if not values or not values[0]:
                    continue
                row = {"country": values[0], "state": values[1] or None if len(values) > 1 else None,
                       "city": values[2] or None if len(values) > 2 else None,
                       "notes": values[3] or None if len(values) > 3 else None,
                       "latitude": _number(values[4]) if len(values) > 4 else None,
                       "longitude": _number(values[5]) if len(values) > 5 else None}
                results.append(ExtractedSuggestion("location", "create", row, line))
                continue

            if label == "Target Market":
                values = _parts(value)
                if not values or not values[0]:
                    continue
                row = {"name": values[0], "country": values[1] or None if len(values) > 1 else None,
                       "state": values[2] or None if len(values) > 2 else None,
                       "city": values[3] or None if len(values) > 3 else None,
                       "notes": values[4] or None if len(values) > 4 else None,
                       "latitude": _number(values[5]) if len(values) > 5 else None,
                       "longitude": _number(values[6]) if len(values) > 6 else None}
                results.append(ExtractedSuggestion("market", "create", row, line))
        return results
