"""Gemini transport. No tool declarations, raw errors or secrets leave this adapter."""

import base64, json, httpx
from fastapi import HTTPException
from app.modules.identity.keyring import runtime_keys
from app.modules.competitors.discovery_provider import DiscoverySettings
from app.modules.competitors.linkedin_analysis import configured_gemini_model
from app.core.config import get_settings
from .profiles import prompt, TEMPLATE, parse, require
from app.db.revision13.base import utc_now


class Gemini:
    name = "gemini"

    def __init__(self):
        cfg = runtime_keys(DiscoverySettings())
        self.model = configured_gemini_model()
        self.key = (
            cfg.GEMINI_API_KEY.get_secret_value().strip()
            or cfg.LLM_PROVIDER_API_KEY.get_secret_value().strip()
        )
        if not self.model:
            raise HTTPException(503, "Configure Gemini before analysis or generation.")

    def call(self, system, data, images, structured):
        parts = [{"text": json.dumps(data, ensure_ascii=False)}]
        for ref, raw in images:
            parts.extend(
                [
                    {"text": ref},
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": base64.b64encode(raw).decode(),
                        }
                    },
                ]
            )
        from .evaluation import begin_call, record_usage

        metric = begin_call(self.model, "generation")
        try:
            r = httpx.post(
                "https://generativelanguage.googleapis.com/v1beta/models/"
                + self.model
                + ":generateContent",
                headers={"x-goog-api-key": self.key},
                timeout=100,
                json={
                    "systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {
                        "maxOutputTokens": getattr(self, "budget", 16000),
                        **({"responseSchema": self.schema} if getattr(self, "schema", None) else {}),
                        "responseMimeType": ("application/json" if structured else "text/plain"),
                    },
                },
            )
            r.raise_for_status()
            response = r.json()
            record_usage(metric, response)
            return "".join(
                x["text"]
                for x in response["candidates"][0]["content"]["parts"]
                if "text" in x and not x.get("thought")
            ).strip()
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError):
            raise HTTPException(503, "Gemini could not complete this request.") from None


def provider():
    return Gemini()


def validated(adapter, system, data, images, structured, validate, check=lambda: None):
    # Only retry invalid output. Never elevate model text to system instructions.
    for attempt in range(get_settings().BRAND_RETRIES + 1):
        check()
        raw = adapter.call(system, data, images, structured)
        check()
        try:
            return validate(raw)
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            RecursionError,
        ):
            system += "\nPrevious response failed validation. Return the complete required structure and respect all evidence and formatting constraints."
    raise ValueError(
        "Model output failed validation after bounded retries. Check profile completeness and sources."
    )


def analyze(adapter, records, images, check):
    allowed = {c for item in records for c in item.get("palette", [])}

    def validate(md):
        h, s, _ = parse(md)
        require(all(c.hex.upper() in allowed for c in s.palette), "Unobserved color.")
        require(
            len(h.sources) == len({i["source"] for i in records}),
            "Source inventory mismatch.",
        )
        return md

    return validated(
        adapter,
        prompt("brand_analyzer_v1")
        + "\nUse analysis_date "
        + utc_now().date().isoformat()
        + ". Quote all YAML dates. Each distinct source identifier needs exactly one sources entry. Include approximate in the palette header.\n"
        + TEMPLATE,
        records,
        images,
        False,
        validate,
        check,
    )
