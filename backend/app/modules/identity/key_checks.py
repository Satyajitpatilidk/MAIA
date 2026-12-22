"""Fixed provider destinations and allow-listed results. Never expose remote bodies."""
import json
import re
import time

import httpx

from app.core.config import get_settings
from app.modules.integrations.instagram import InstagramGraphClient, InstagramIntegrationError

READS = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", "models"),
    "openai": ("https://api.openai.com/v1/models", "data"),
    "anthropic": ("https://api.anthropic.com/v1/models?limit=1", "data"),
    "firecrawl": ("https://api.firecrawl.dev/v2/team/credit-usage", "success"),
    "ipinfo": ("https://api.ipinfo.io/lite/8.8.8.8", "country_code"),
}


def diagnostics(client, settings, token):
    app = settings.META_APP_ID.strip()
    secret = settings.META_APP_SECRET.get_secret_value().strip()
    if not app or not secret:
        return {}
    try:
        response = client.get(
            f"https://graph.facebook.com/{settings.META_GRAPH_API_VERSION}/debug_token",
            headers={"Authorization": f"Bearer {app}|{secret}"}, params={"input_token": token},
        )
        data = response.json().get("data")
        if not response.is_success or not isinstance(data, dict):
            return {}
        if data.get("app_id") and str(data["app_id"]) != app:
            return {"status": "app_mismatch"}
        result = {}
        if data.get("is_valid") is False:
            result["status"] = "invalid"
        detail = data.get("error")
        if isinstance(detail, dict):
            for field, name in (("code", "code"), ("subcode", "error_subcode"), ("error_subcode", "error_subcode")):
                if type(detail.get(field)) is int:
                    result[name] = detail[field]
        if data.get("type") in ("USER", "PAGE", "SYSTEM_USER"):
            result["type"] = data["type"]
        for field in ("expires_at", "data_access_expires_at"):
            value = data.get(field)
            if type(value) is int and 0 < value < 253402300800:
                result[field] = value
                if value <= time.time():
                    result["status"] = "expired" if field == "expires_at" else "data_access_expired"
        scopes = data.get("scopes")
        if isinstance(scopes, list):
            result["scopes"] = [s for s in scopes if isinstance(s, str) and re.fullmatch("[a-z_]{1,70}", s)][:40]
        return result
    except (AttributeError, ValueError, httpx.HTTPError):
        return {}


def meta_check(client, token, account, target):
    settings = get_settings()
    if not account.isdigit():
        return {"status": "missing_configuration"}
    usage = []
    errors = []

    def capture(response):
        if response.is_error:
            response.read()
            try:
                detail = response.json().get("error", {})
                errors.append({k: detail[k] for k in ("code", "error_subcode") if type(detail.get(k)) is int})
            except (AttributeError, ValueError):
                pass
        try:
            value = json.loads(response.headers.get("x-app-usage", "{}")).get("call_count")
            if type(value) is int and 0 <= value <= 100:
                usage.append(value)
        except (ValueError, AttributeError):
            pass
    client.event_hooks["response"].append(capture)
    result = diagnostics(client, settings, token)
    if "status" in result:
        return result
    checks = {}
    graph = InstagramGraphClient(settings, token, client=client)
    calls = {
        "profile": lambda: graph.get_profile(account),
        "media": lambda: graph.get_media(account, limit=1),
        "insights": lambda: graph.get_insights(account),
    }
    if target:
        calls["discovery"] = lambda: graph.get_business_discovery(account, target, limit=1)
    for name, read in calls.items():
        try:
            response = read()
            if name == "profile" and str(response.get("id")) != account:
                return {**result, "status": "account_mismatch"}
            checks[name] = "ok"
        except InstagramIntegrationError as exc:
            status = "invalid" if exc.code == "token_expired" else exc.code
            result.setdefault("status", status)
            checks[name] = status
            if name == "profile" or status in ("invalid", "rate_limited", "meta_unavailable"):
                break
    if errors and result.get("status"):
        result.update(errors[-1])
    if usage:
        result["usage"] = max(usage)
    result["checks"] = checks
    result.setdefault("status", "healthy")
    return result


def probe(provider, token, account="", target=""):
    if not token:
        return {"status": "missing"}
    try:
        with httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client:
            if provider == "instagram":
                return meta_check(client, token, account, target)
            if provider == "exa":
                response = client.post("https://api.exa.ai/search", headers={"x-api-key": token},
                                       json={"query": "example.com", "numResults": 1})
                expected = "results"
            else:
                url, expected = READS[provider]
                headers = {"Authorization": "Bearer " + token}
                if provider == "gemini":
                    headers = {"x-goog-api-key": token}
                if provider == "anthropic":
                    headers = {"x-api-key": token, "anthropic-version": "2023-06-01"}
                response = client.get(url, headers=headers)
            if response.is_success:
                body = response.json()
                if isinstance(body, dict) and body.get(expected) is not None and body[expected] is not False:
                    result = {"status": "healthy"}
                    if provider == "firecrawl" and type(body.get("remainingCredits")) is int:
                        result["remaining"] = body["remainingCredits"]
                    return result
            if response.status_code == 429:
                wait = response.headers.get("retry-after", "")
                seconds = int(wait) if wait.isdecimal() and len(wait) <= 7 else 600
                return {"status": "rate_limited", "retry_seconds": max(60, seconds)}
            return {"status": {401: "invalid", 402: "quota_exhausted", 403: "permission_denied",
                               429: "rate_limited"}.get(response.status_code, "unavailable")}
    except (httpx.HTTPError, ValueError, UnicodeError):
        return {"status": "unavailable"}
