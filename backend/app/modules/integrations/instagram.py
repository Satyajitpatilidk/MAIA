"""Read-only Facebook Login integration for one shared Instagram professional account."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import logging
import math
import re
import secrets
from typing import Any
from urllib.parse import urlencode, urlsplit
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.revision13.base import utc_now
from app.db.revision13.models import IntegrationConnection, SystemState, UserAccount
from app.modules.identity.credentials import (
    CredentialVaultError,
    decrypt_credential,
    encrypt_credential,
)


INTEGRATION_TYPE = "instagram_facebook_login"
SOURCE_REF = "instagram:shared-account"
_STATE_PREFIX = "meta.instagram.oauth."
_OAUTH_SCOPES = (
    "instagram_basic",
    "instagram_manage_insights",
    "pages_show_list",
    "pages_read_engagement",
)
_INSIGHT_METRICS = ("reach", "accounts_engaged", "total_interactions")
_MEDIA_FIELDS = "id,caption,media_type,permalink,timestamp,like_count,comments_count"
_SENSITIVE_HTTPX_QUERY = re.compile(
    r"(?i)(input_token|access_token|client_secret|fb_exchange_token|appsecret_proof|code|state)=([^&\s]+)"
)


class _SensitiveQueryLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name.startswith("httpx") and record.getMessage().startswith("HTTP Request:"):
            record.msg = _SENSITIVE_HTTPX_QUERY.sub(r"\1=[REDACTED]", record.getMessage())
            record.args = ()
        return True


_httpx_logger = logging.getLogger("httpx")
if not any(isinstance(item, _SensitiveQueryLogFilter) for item in _httpx_logger.filters):
    _httpx_logger.addFilter(_SensitiveQueryLogFilter())


class InstagramIntegrationError(RuntimeError):
    """An actionable integration failure with no provider response or credential data."""

    def __init__(self, message: str, *, code: str = "integration_error") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class InstagramAccount:
    instagram_user_id: str
    facebook_page_id: str
    facebook_page_name: str
    username: str
    account_type: str | None
    page_access_token: str
    token_expires_at: datetime | None


@dataclass(frozen=True)
class InstagramSnapshot:
    profile: dict[str, Any]
    media: list[dict[str, Any]]
    insights: dict[str, Any]


def _safe_number(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    return None


def _app_credentials(settings: Settings) -> tuple[str, str]:
    app_id = settings.META_APP_ID.strip()
    app_secret = settings.META_APP_SECRET.get_secret_value().strip()
    if not app_id or not app_secret:
        raise InstagramIntegrationError(
            "Set META_APP_ID and META_APP_SECRET in the backend .env file and restart the API. Then connect Instagram in Administration → Integrations.",
            code="meta_app_not_configured",
        )
    return app_id, app_secret


def _redirect_uri(settings: Settings) -> str:
    value = settings.META_OAUTH_REDIRECT_URI.strip()
    try:
        parts = urlsplit(value)
    except ValueError:
        raise InstagramIntegrationError(
            "Configure META_OAUTH_REDIRECT_URI as the exact callback URL registered in Meta.",
            code="redirect_uri_invalid",
        ) from None
    if not parts.scheme or not parts.netloc or parts.username or parts.password or parts.fragment:
        raise InstagramIntegrationError(
            "Configure META_OAUTH_REDIRECT_URI as the exact callback URL registered in Meta.",
            code="redirect_uri_not_configured",
        )
    hostname = (parts.hostname or "").casefold()
    local_http = (
        settings.ENVIRONMENT.casefold() == "development"
        and parts.scheme == "http"
        and hostname in {"localhost", "127.0.0.1", "::1"}
    )
    if parts.scheme != "https" and not local_http:
        raise InstagramIntegrationError(
            "The Meta OAuth callback must use HTTPS outside local development.",
            code="redirect_uri_invalid",
        )
    return value


def instagram_oauth_setup_error(settings: Settings) -> str | None:
    try:
        _app_credentials(settings)
        _redirect_uri(settings)
    except InstagramIntegrationError as exc:
        return str(exc)
    return None


def instagram_connection_required_message(settings: Settings) -> str:
    return instagram_oauth_setup_error(settings) or (
        "In Administration → Integrations, choose Connect Instagram with Facebook, "
        "test the connection, and set it as default."
    )


def begin_facebook_login(db: Session, settings: Settings, actor: UserAccount) -> str:
    app_id, _ = _app_credentials(settings)
    redirect_uri = _redirect_uri(settings)
    state = secrets.token_urlsafe(32)
    now_epoch = int(datetime.now(timezone.utc).timestamp())
    expires_at = now_epoch + 600
    pending = db.scalars(
        select(SystemState).where(SystemState.key.like(f"{_STATE_PREFIX}%"))
    ).all()
    for row in pending:
        try:
            row_expiry = int(row.value.rsplit("|", 1)[1])
        except (IndexError, ValueError):
            db.delete(row)
        else:
            if row_expiry < now_epoch:
                db.delete(row)
    db.add(
        SystemState(
            key=f"{_STATE_PREFIX}{state}",
            value=f"{actor.id}|{getattr(actor, 'current_session_id', '')}|{expires_at}",
            updated_at=utc_now(),
        )
    )
    db.commit()
    query = urlencode(
        {
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": ",".join(_OAUTH_SCOPES),
            "state": state,
        }
    )
    return f"https://www.facebook.com/{settings.META_GRAPH_API_VERSION}/dialog/oauth?{query}"


def consume_oauth_state(db: Session, state: str) -> UserAccount:
    if not state or len(state) > 80 or not re.fullmatch(r"[A-Za-z0-9_-]+", state):
        raise InstagramIntegrationError("The Meta authorization state is invalid or expired.", code="invalid_state")
    key = f"{_STATE_PREFIX}{state}"
    row = db.get(SystemState, key)
    if row is None:
        raise InstagramIntegrationError("The Meta authorization state is invalid or expired.", code="invalid_state")
    value = row.value
    from sqlalchemy import delete
    consumed = db.execute(delete(SystemState).where(SystemState.key == key, SystemState.value == value))
    db.commit()
    if consumed.rowcount != 1:
        raise InstagramIntegrationError("Authorization already used.", code="invalid_state")
    try:
        owner_id, session_id, expires_at = value.split("|")
        expires = int(expires_at)
        account = db.get(UserAccount, uuid.UUID(owner_id))
    except (ValueError, TypeError):
        raise InstagramIntegrationError("The Meta authorization state is invalid or expired.", code="invalid_state") from None
    if expires < int(datetime.now(timezone.utc).timestamp()):
        raise InstagramIntegrationError("The Meta authorization state is invalid or expired.", code="invalid_state")
    if account is None or not account.is_active or account.user_role != "SUPER_ADMIN":
        raise InstagramIntegrationError("A currently active Super Admin must complete the connection.", code="admin_unavailable")
    if session_id:
        from app.db.revision13.models import AccountSession
        login = db.get(AccountSession, uuid.UUID(session_id), populate_existing=True)
        if not login or login.user_id != account.id or login.revoked_at or login.expires_at <= utc_now():
            raise InstagramIntegrationError("Sign in again to connect.", code="invalid_state")
    return account


def _new_client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(
        transport=transport,
        timeout=httpx.Timeout(15.0, connect=5.0),
        follow_redirects=False,
        trust_env=False,
    )


def _response_json(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        raise InstagramIntegrationError(
            "Meta returned an unreadable response. Try again later.",
            code="meta_response_invalid",
        ) from None
    if not isinstance(payload, dict):
        raise InstagramIntegrationError(
            "Meta returned an unreadable response. Try again later.",
            code="meta_response_invalid",
        )
    if response.is_error:
        error = payload.get("error")
        error_code = error.get("code") if isinstance(error, dict) else None
        try:
            error_code = int(error_code)
        except (TypeError, ValueError):
            error_code = None
        if response.status_code == 429 or error_code in {4, 17, 32, 613, 80002, 80004, 80006}:
            raise InstagramIntegrationError("Meta rate limit reached. Wait before retrying.", code="rate_limited")
        if error_code == 190:
            raise InstagramIntegrationError(
                "Meta rejected the token. Verify authorization and reconnect if required.",
                code="token_expired",
            )
        if error_code in {10, 200}:
            raise InstagramIntegrationError(
                "Meta denied access. Reconnect and approve the requested Instagram and Page permissions.",
                code="permission_denied",
            )
        raise InstagramIntegrationError(
            f"Meta rejected the request (HTTP {response.status_code}). Check account eligibility and permissions.",
            code="meta_request_rejected",
        )
    return payload


def _oauth_get(
    settings: Settings,
    params: dict[str, str],
    *,
    client: httpx.Client,
) -> dict[str, Any]:
    url = f"https://graph.facebook.com/{settings.META_GRAPH_API_VERSION}/oauth/access_token"
    try:
        response = client.get(url, params=params)
    except httpx.RequestError:
        raise InstagramIntegrationError(
            "Could not reach Meta to complete authorization. Check network access and try again.",
            code="meta_unavailable",
        ) from None
    return _response_json(response)


def _exchange_long_lived_token(
    settings: Settings,
    short_lived_token: str,
    *,
    client: httpx.Client,
) -> tuple[str, datetime | None]:
    app_id, app_secret = _app_credentials(settings)
    payload = _oauth_get(
        settings,
        {
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short_lived_token,
        },
        client=client,
    )
    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise InstagramIntegrationError(
            "Meta did not return an access token. Review the app configuration and reconnect.",
            code="token_exchange_failed",
        )
    expires_in = payload.get("expires_in")
    expires_at = None
    if isinstance(expires_in, int) and expires_in > 0:
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    return token, expires_at


def _exchange_authorization_code(
    settings: Settings,
    code: str,
    *,
    client: httpx.Client,
) -> tuple[str, datetime | None]:
    app_id, app_secret = _app_credentials(settings)
    payload = _oauth_get(
        settings,
        {
            "client_id": app_id,
            "client_secret": app_secret,
            "redirect_uri": _redirect_uri(settings),
            "code": code,
        },
        client=client,
    )
    short_lived_token = payload.get("access_token")
    if not isinstance(short_lived_token, str) or not short_lived_token:
        raise InstagramIntegrationError(
            "Meta did not return an access token. Review the app configuration and reconnect.",
            code="token_exchange_failed",
        )
    return _exchange_long_lived_token(settings, short_lived_token, client=client)


class InstagramGraphClient:
    """Constrained read-only client for graph.facebook.com."""

    def __init__(
        self,
        settings: Settings,
        access_token: str,
        *,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._access_token = access_token
        self._client = client or _new_client(transport)
        self._owns_client = client is None

    def __enter__(self) -> InstagramGraphClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._owns_client:
            self._client.close()

    def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        url = f"https://graph.facebook.com/{self._settings.META_GRAPH_API_VERSION}/{path.lstrip('/')}"
        try:
            params = dict(params)
            app_secret = self._settings.META_APP_SECRET.get_secret_value().strip()
            if app_secret:
                params["appsecret_proof"] = hmac.new(
                    app_secret.encode("utf-8"),
                    self._access_token.encode("utf-8"),
                    hashlib.sha256,
                ).hexdigest()
            response = self._client.get(
                url,
                headers={"Authorization": "Bearer " + self._access_token},
                params=params,
            )
        except httpx.RequestError:
            raise InstagramIntegrationError(
                "Could not reach Meta Graph API. Check network access and try again.",
                code="meta_unavailable",
            ) from None
        return _response_json(response)

    def _list_professional_accounts(self) -> list[InstagramAccount]:
        accounts: list[InstagramAccount] = []
        cursor: str | None = None
        for _ in range(5):
            params = {
                "fields": "id,name,access_token,instagram_business_account{id,username}",
                "limit": "100",
            }
            if cursor:
                params["after"] = cursor
            payload = self._get("me/accounts", params)
            rows = payload.get("data")
            if not isinstance(rows, list):
                raise InstagramIntegrationError(
                    "Meta returned an invalid Page list. Reconnect the account and try again.",
                    code="meta_response_invalid",
                )
            for page in rows:
                if not isinstance(page, dict):
                    continue
                instagram = page.get("instagram_business_account")
                if not isinstance(instagram, dict):
                    continue
                instagram_id = str(instagram.get("id") or "")
                page_id = str(page.get("id") or "")
                page_token = page.get("access_token")
                if not instagram_id.isdigit() or not page_id.isdigit():
                    continue
                if not isinstance(page_token, str) or not page_token:
                    continue
                accounts.append(
                    InstagramAccount(
                        instagram_user_id=instagram_id,
                        facebook_page_id=page_id,
                        facebook_page_name=str(page.get("name") or "Facebook Page"),
                        username=str(instagram.get("username") or ""),
                        account_type=(
                            str(instagram["account_type"])
                            if instagram.get("account_type") is not None
                            else None
                        ),
                        page_access_token=page_token,
                        token_expires_at=None,
                    )
                )
            paging = payload.get("paging")
            cursors = paging.get("cursors") if isinstance(paging, dict) else None
            next_cursor = cursors.get("after") if isinstance(cursors, dict) else None
            cursor = next_cursor if isinstance(next_cursor, str) and next_cursor else None
            if not cursor:
                break
        return accounts

    def get_profile(self, instagram_user_id: str) -> dict[str, Any]:
        if not instagram_user_id.isdigit():
            raise InstagramIntegrationError("The connected Instagram account ID is invalid.", code="account_id_invalid")
        payload = self._get(
            instagram_user_id,
            {
                "fields": (
                    "id,username,name,biography,followers_count,"
                    "follows_count,media_count,website"
                )
            },
        )
        profile: dict[str, Any] = {}
        for key in ("id", "username", "name", "biography", "account_type", "website"):
            value = payload.get(key)
            if isinstance(value, str):
                profile[key] = value[:4000]
            elif key == "id" and isinstance(value, int):
                profile[key] = str(value)
        for key in ("followers_count", "follows_count", "media_count"):
            value = _safe_number(payload.get(key))
            if value is not None:
                profile[key] = value
        return profile

    def get_media(self, instagram_user_id: str, *, limit: int = 12) -> list[dict[str, Any]]:
        if not instagram_user_id.isdigit():
            raise InstagramIntegrationError("The connected Instagram account ID is invalid.", code="account_id_invalid")
        if not 1 <= limit <= 50:
            raise ValueError("Instagram media limit must be between 1 and 50")
        media: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(3):
            params = {
                "fields": _MEDIA_FIELDS,
                "limit": str(min(25, limit - len(media))),
            }
            if cursor:
                params["after"] = cursor
            payload = self._get(f"{instagram_user_id}/media", params)
            rows = payload.get("data")
            if not isinstance(rows, list):
                raise InstagramIntegrationError(
                    "Meta returned an invalid media list. Reconnect the account and try again.",
                    code="meta_response_invalid",
                )
            for item in rows:
                if not isinstance(item, dict):
                    continue
                normalized: dict[str, Any] = {}
                for key, maximum in (
                    ("id", 100),
                    ("media_type", 30),
                    ("caption", 4000),
                    ("timestamp", 80),
                ):
                    value = item.get(key)
                    if isinstance(value, str):
                        normalized[key] = value[:maximum]
                permalink = item.get("permalink")
                if isinstance(permalink, str):
                    parts = urlsplit(permalink)
                    if parts.scheme != "https" or parts.hostname not in {
                        "instagram.com",
                        "www.instagram.com",
                    }:
                        permalink = None
                if isinstance(permalink, str) and len(permalink) <= 2000:
                    normalized["permalink"] = permalink
                for key in ("like_count", "comments_count"):
                    value = _safe_number(item.get(key))
                    if value is not None:
                        normalized[key] = value
                if normalized.get("id"):
                    media.append(normalized)
            media = media[:limit]
            if len(media) >= limit:
                break
            paging = payload.get("paging")
            cursors = paging.get("cursors") if isinstance(paging, dict) else None
            next_cursor = cursors.get("after") if isinstance(cursors, dict) else None
            cursor = next_cursor if isinstance(next_cursor, str) and next_cursor else None
            if not cursor:
                break
        return media

    def get_business_discovery(
        self,
        instagram_user_id: str,
        username: str,
        *,
        limit: int = 12,
    ) -> InstagramSnapshot:
        """Read public Business Discovery fields for one eligible professional account."""
        if not instagram_user_id.isdigit():
            raise InstagramIntegrationError("The connected Instagram account ID is invalid.", code="account_id_invalid")
        target_username = username.strip().removeprefix("@").casefold()
        if not re.fullmatch(r"[a-z0-9._]{1,30}", target_username):
            raise InstagramIntegrationError("Enter a valid Instagram username without a URL.", code="username_invalid")
        if not 1 <= limit <= 50:
            raise ValueError("Instagram media limit must be between 1 and 50")

        profile_fields = "id,username,name,biography,website,followers_count,follows_count,media_count"
        fields = (
            f"business_discovery.username({target_username})"
            f"{{{profile_fields},media.limit({limit}){{{_MEDIA_FIELDS}}}}}"
        )
        payload = self._get(instagram_user_id, {"fields": fields})
        discovered = payload.get("business_discovery")
        if not isinstance(discovered, dict) or not discovered.get("username"):
            raise InstagramIntegrationError(
                "Meta did not return this Instagram profile. Check its username, professional-account status, and access permissions.",
                code="target_not_found",
            )

        profile: dict[str, Any] = {}
        for key, maximum in (("id", 100), ("username", 80), ("name", 240), ("biography", 4000), ("website", 2000)):
            value = discovered.get(key)
            if isinstance(value, str):
                profile[key] = value[:maximum]
            elif key == "id" and isinstance(value, int):
                profile[key] = str(value)
        for key in ("followers_count", "follows_count", "media_count"):
            value = _safe_number(discovered.get(key))
            if value is not None:
                profile[key] = value

        media_block = discovered.get("media")
        rows = media_block.get("data") if isinstance(media_block, dict) else []
        if not isinstance(rows, list):
            raise InstagramIntegrationError(
                "Meta returned an invalid Business Discovery media list.",
                code="meta_response_invalid",
            )
        media: list[dict[str, Any]] = []
        for item in rows[:limit]:
            if not isinstance(item, dict):
                continue
            normalized: dict[str, Any] = {}
            for key, maximum in (("id", 100), ("media_type", 30), ("caption", 4000), ("timestamp", 80)):
                value = item.get(key)
                if isinstance(value, str):
                    normalized[key] = value[:maximum]
            permalink = item.get("permalink")
            if isinstance(permalink, str):
                parts = urlsplit(permalink)
                if parts.scheme != "https" or parts.hostname not in {"instagram.com", "www.instagram.com"}:
                    permalink = None
            if isinstance(permalink, str) and len(permalink) <= 2000:
                normalized["permalink"] = permalink
            for key in ("like_count", "comments_count", "view_count"):
                value = _safe_number(item.get(key))
                if value is not None:
                    normalized[key] = value
            if normalized.get("id"):
                media.append(normalized)
        return InstagramSnapshot(profile=profile, media=media, insights={})

    def get_insights(self, instagram_user_id: str) -> dict[str, Any]:
        if not instagram_user_id.isdigit():
            raise InstagramIntegrationError("The connected Instagram account ID is invalid.", code="account_id_invalid")
        payload = self._get(
            f"{instagram_user_id}/insights",
            {
                "metric": ",".join(_INSIGHT_METRICS),
                "period": "day",
                "metric_type": "total_value",
            },
        )
        rows = payload.get("data")
        if not isinstance(rows, list):
            raise InstagramIntegrationError(
                "Meta returned invalid account insights. Reconnect and approve insight access.",
                code="meta_response_invalid",
            )
        insights: dict[str, Any] = {}
        for row in rows:
            if not isinstance(row, dict) or row.get("name") not in _INSIGHT_METRICS:
                continue
            total = row.get("total_value")
            if isinstance(total, dict) and "value" in total:
                value = _safe_number(total["value"])
                if value is not None:
                    insights[str(row["name"])] = value
                continue
            values = row.get("values")
            if isinstance(values, list) and values and isinstance(values[-1], dict):
                value = _safe_number(values[-1].get("value"))
                if value is not None:
                    insights[str(row["name"])] = value
        return insights


def _select_professional_account(
    settings: Settings,
    accounts: list[InstagramAccount],
) -> InstagramAccount:
    desired_id = settings.META_INSTAGRAM_ACCOUNT_ID.strip()
    if desired_id:
        selected = next((item for item in accounts if item.instagram_user_id == desired_id), None)
        if selected is None:
            raise InstagramIntegrationError(
                "META_INSTAGRAM_ACCOUNT_ID did not match a professional account available to this Facebook login.",
                code="account_not_found",
            )
        return selected
    if not accounts:
        raise InstagramIntegrationError(
            "No linked Instagram professional account was found. Link a Business or Creator account to a Facebook Page and approve the requested permissions.",
            code="account_not_found",
        )
    unique = {item.instagram_user_id: item for item in accounts}
    if len(unique) != 1:
        raise InstagramIntegrationError(
            "More than one linked Instagram account is available. Set META_INSTAGRAM_ACCOUNT_ID to the intended account ID in local .env, then reconnect.",
            code="multiple_accounts",
        )
    return next(iter(unique.values()))


def complete_facebook_login(
    db: Session,
    settings: Settings,
    *,
    state: str,
    code: str,
    transport: httpx.BaseTransport | None = None,
) -> IntegrationConnection:
    actor = consume_oauth_state(db, state)
    if not code or len(code) > 4096:
        raise InstagramIntegrationError("Meta authorization did not return a valid code.", code="authorization_failed")
    with _new_client(transport) as client:
        user_access_token, user_token_expiry = _exchange_authorization_code(
            settings,
            code,
            client=client,
        )
        with InstagramGraphClient(settings, user_access_token, client=client) as graph:
            accounts = graph._list_professional_accounts()
    selected = _select_professional_account(settings, accounts)
    try:
        encrypted_token = encrypt_credential(selected.page_access_token)
    except CredentialVaultError:
        raise InstagramIntegrationError(
            "Credential encryption is unavailable. Configure CREDENTIAL_ENCRYPTION_KEY and reconnect.",
            code="credential_encryption_unavailable",
        ) from None
    expiry = selected.token_expires_at
    config = {
        "instagram_user_id": selected.instagram_user_id,
        "facebook_page_id": selected.facebook_page_id,
        "facebook_page_name": selected.facebook_page_name[:160],
        "username": selected.username[:80],
        "account_type": selected.account_type,
        "expiry_origin": "page",
        "user_token_expires_at": user_token_expiry.isoformat() if user_token_expiry else None,
        "token_expires_at": expiry.isoformat() if expiry else None,
        "graph_api_version": settings.META_GRAPH_API_VERSION,
    }
    # Stage a new connection. A cancelled or failed test must leave the current default intact.
    now = utc_now()
    connection = IntegrationConnection(
        integration_type=INTEGRATION_TYPE,
        name=f"Instagram @{selected.username}"[:160],
        config=config,
        credential_ciphertext=encrypted_token,
        status="UNVERIFIED",
        is_enabled=True,
        is_default=False,
        automatic_fallback=False,
        created_by_user_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(connection)
    db.flush()
    return connection


def get_default_instagram_connection(db: Session) -> IntegrationConnection | None:
    rows = db.scalars(
        select(IntegrationConnection)
        .where(
            IntegrationConnection.integration_type == INTEGRATION_TYPE,
            IntegrationConnection.status == "VERIFIED",
            IntegrationConnection.is_enabled.is_(True),
            IntegrationConnection.is_default.is_(True),
            IntegrationConnection.credential_ciphertext.is_not(None),
        )
        .limit(2)
    ).all()
    return rows[0] if len(rows) == 1 else None


def has_static_instagram_credentials(settings: Settings) -> bool:
    return bool(
        settings.META_ACCESS_TOKEN.get_secret_value().strip()
        and settings.META_APP_SECRET.get_secret_value().strip()
        and settings.META_INSTAGRAM_ACCOUNT_ID.strip().isdigit()
    )


def page_expiry(config):
    # Older OAuth records copied the user lifetime onto the independent Page token.
    if config.get("facebook_page_id") and not config.get("expiry_origin"):
        return None
    return config.get("token_expires_at")


def fetch_instagram_snapshot(
    connection: IntegrationConnection | None,
    settings: Settings,
    *,
    media_limit: int = 12,
    transport: httpx.BaseTransport | None = None,
) -> InstagramSnapshot:
    config = (connection.config or {}) if connection is not None else {}
    instagram_user_id = str(
        config.get("instagram_user_id") or settings.META_INSTAGRAM_ACCOUNT_ID
    ).strip()
    if not instagram_user_id.isdigit():
        raise InstagramIntegrationError("The connected Instagram account configuration is invalid.", code="account_id_invalid")
    expiry_value = page_expiry(config)
    if expiry_value:
        try:
            expiry = datetime.fromisoformat(str(expiry_value))
        except ValueError:
            raise InstagramIntegrationError("The connected Instagram token expiry is invalid. Reconnect the account.", code="token_expiry_invalid") from None
        if expiry.tzinfo is None:
            raise InstagramIntegrationError("The connected Instagram token expiry is invalid. Reconnect the account.", code="token_expiry_invalid")
        if expiry <= datetime.now(timezone.utc):
            raise InstagramIntegrationError("The Meta access token has expired. Reconnect the Instagram account.", code="token_expired")
    if connection is not None:
        if not connection.credential_ciphertext:
            raise InstagramIntegrationError("The Instagram access token is not configured. Reconnect the account.", code="token_missing")
        try:
            token = decrypt_credential(connection.credential_ciphertext)
        except CredentialVaultError:
            raise InstagramIntegrationError(
                "The stored Instagram credential cannot be decrypted. Check CREDENTIAL_ENCRYPTION_KEY and reconnect.",
                code="credential_decryption_failed",
            ) from None
    else:
        token = settings.META_ACCESS_TOKEN.get_secret_value().strip()
        if not token:
            raise InstagramIntegrationError(
                "Connect an Instagram account or configure META_ACCESS_TOKEN in the backend environment.",
                code="token_missing",
            )
    with InstagramGraphClient(settings, token, transport=transport) as graph:
        profile = graph.get_profile(instagram_user_id)
        if str(profile.get("id") or "") != instagram_user_id:
            raise InstagramIntegrationError(
                "Meta returned a different Instagram account than the one connected. Reconnect the intended account.",
                code="account_mismatch",
            )
        media = graph.get_media(instagram_user_id, limit=media_limit)
        insights = graph.get_insights(instagram_user_id)
    return InstagramSnapshot(profile=profile, media=media, insights=insights)


def fetch_instagram_business_discovery(
    username: str,
    settings: Settings,
    *,
    connection: IntegrationConnection | None = None,
    transport: httpx.BaseTransport | None = None,
    media_limit: int = 12,
) -> InstagramSnapshot:
    """Read a target professional account using the connected account or server token."""
    if connection is not None:
        connection_config = connection.config or {}
        authorized_account_id = str(connection_config.get("instagram_user_id") or "")
        expiry_value = page_expiry(connection_config)
        if expiry_value:
            try:
                expiry = datetime.fromisoformat(str(expiry_value))
            except ValueError:
                raise InstagramIntegrationError(
                    "The connected Instagram token expiry is invalid. Reconnect the account.",
                    code="token_expiry_invalid",
                ) from None
            if expiry.tzinfo is None:
                raise InstagramIntegrationError(
                    "The connected Instagram token expiry is invalid. Reconnect the account.",
                    code="token_expiry_invalid",
                )
            if expiry <= datetime.now(timezone.utc):
                raise InstagramIntegrationError(
                    "The Meta access token has expired. Reconnect the Instagram account.",
                    code="token_expired",
                )
        if not connection.credential_ciphertext:
            raise InstagramIntegrationError("The Instagram access token is not configured.", code="token_missing")
        try:
            access_token = decrypt_credential(connection.credential_ciphertext)
        except CredentialVaultError:
            raise InstagramIntegrationError(
                "The stored Instagram credential cannot be decrypted. Check CREDENTIAL_ENCRYPTION_KEY and reconnect.",
                code="credential_decryption_failed",
            ) from None
    else:
        authorized_account_id = settings.META_INSTAGRAM_ACCOUNT_ID.strip()
        access_token = settings.META_ACCESS_TOKEN.get_secret_value().strip()
        if not access_token:
            raise InstagramIntegrationError(
                "Connect an Instagram account or configure META_ACCESS_TOKEN in the backend environment.",
                code="token_missing",
            )

    if not authorized_account_id.isdigit():
        raise InstagramIntegrationError(
            "Configure the authorized Instagram professional account ID before running Business Discovery.",
            code="account_id_invalid",
        )
    with InstagramGraphClient(settings, access_token, transport=transport) as graph:
        return graph.get_business_discovery(authorized_account_id, username, limit=media_limit)
