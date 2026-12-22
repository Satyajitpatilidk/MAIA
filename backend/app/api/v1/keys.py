"""Super Admin credential management. No endpoint returns secret material."""
from __future__ import annotations

import hashlib
import hmac
import time
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount
from app.core.config import get_settings
from app.db.revision13.models import AuditEvent, CredentialSelection as Key, IntegrationConnection
from app.db.session import get_db
from app.modules.competitors.discovery_provider import DiscoverySettings
from app.modules.geo_locator.config import GeoSettings
from app.modules.identity.credentials import CredentialVaultError, decrypt_credential, encrypt_credential
from app.modules.identity.key_checks import probe
from app.modules.identity.keyring import FIELDS, META, ready, selections
from app.modules.identity.sessions import check_session
from app.modules.integrations.instagram import (
    INTEGRATION_TYPE, InstagramIntegrationError, get_default_instagram_connection,
    _exchange_long_lived_token,
)

router = APIRouter(prefix="/api/v1/admin/keys", tags=["Credential management"])
FEATURES = {
    META: "Instagram research, account insights and Business Discovery",
    "gemini": "Chat, brand analysis, recommendations and research",
    "openai": "LinkedIn analysis",
    "anthropic": "LinkedIn analysis",
    "exa": "Search, discovery and Reddit previews",
    "firecrawl": "Website extraction",
    "ipinfo": "Geo Locator IPinfo Lite",
}


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["test", "prepare", "activate", "disable", "cancel", "rollback", "renew", "monitor", "stop"]
    revision: int = Field(ge=0)
    source: Literal["environment", "managed", "facebook_login"] = "managed"
    secret: SecretStr | None = None
    account: str = Field("", pattern=r"^[0-9]{0,32}$")
    target: str = Field("", pattern=r"^[a-zA-Z0-9._]{0,30}$")
    connection_id: UUID | None = None


def authorize(db, actor, sensitive=False):
    if actor.user_role != "SUPER_ADMIN":
        raise HTTPException(403, "Super Admin role required")
    if sensitive:
        check_session(db, actor, actor.current_session_id, recent=True)


def environment():
    discovery, geo, settings = DiscoverySettings(), GeoSettings(), get_settings()
    values = {}
    for key, field in FIELDS.items():
        value = getattr(geo if key == "ipinfo" else discovery, field)
        values[key] = value.get_secret_value().strip() if value else ""
    fallback = not values["gemini"] and bool(discovery.LLM_PROVIDER_API_KEY.get_secret_value().strip())
    provider = discovery.DEFAULT_LLM_PROVIDER or discovery.LLM_PROVIDER
    if provider and not provider.strip().lower().startswith("gemini"):
        fallback = False
    if fallback:
        values["gemini"] = discovery.LLM_PROVIDER_API_KEY.get_secret_value().strip()
    values[META] = settings.META_ACCESS_TOKEN.get_secret_value().strip()
    return values, {
        "exa": discovery.DISCOVERY_PROVIDER == "exa",
        "firecrawl": discovery.WEBSITE_FETCH_PROVIDER != "safe_http",
        "ipinfo": geo.ipinfo_enabled,
    }, fallback, geo


def facebook(row):
    return {"source": "facebook_login", "config": row.config, "cipher": row.credential_ciphertext,
            "connection_id": str(row.id)}


def effective(db, key, row):
    if row and row.selection["source"] != "automatic":
        return row.selection
    if key == META:
        default = get_default_instagram_connection(db)
        if default:
            return facebook(default)
    return {"source": "environment"}


def resolve(key, item, env):
    account = ""
    source = item["source"]
    if key == META:
        account = (get_settings().META_INSTAGRAM_ACCOUNT_ID.strip() if source == "environment"
                   else str(item.get("config", {}).get("instagram_user_id", "")))
    if source == "disabled":
        return "", "", ""
    token = env[key] if source == "environment" else decrypt_credential(item["cipher"])
    if not token:
        return "", account, ""
    digest = hmac.new(get_settings().JWT_SECRET_KEY.encode(),
                      f"{key}|{source}|{account}|{token}".encode(), hashlib.sha256).hexdigest()
    return token, account, digest


def inspect_item(key, item, env):
    try:
        _, account, digest = resolve(key, item, env)
    except CredentialVaultError:
        return {"source": item["source"], "status": "vault_error"}
    status = "disabled" if item["source"] == "disabled" else "unverified" if digest else "missing"
    return {"source": item["source"], "account": account, "identifier": digest[:10], "status": status}


def live(slot, now):
    return slot and slot["until"] > now


@router.get("")
def inventory(actor: CurrentUserAccount, db: Session = Depends(get_db)):
    authorize(db, actor)
    now = int(time.time())
    available = ready(db)
    rows = selections(db) if available else {}
    env, flags, fallback, geo = environment()
    entries = []
    for key, feature in FEATURES.items():
        row = rows.get(key)
        active = effective(db, key, row)
        data = inspect_item(key, active, env)
        data.update(key=key, feature=feature, revision=row.revision if row else 0,
                    environment=bool(env[key]), enabled=flags.get(key),
                    variable="META_ACCESS_TOKEN" if key == META else "GEO_IPINFO_TOKEN" if key == "ipinfo"
                    else "LLM_PROVIDER_API_KEY" if key == "gemini" and fallback else FIELDS[key])
        if row:
            if row.health and data.get("identifier") and row.health.get("digest") and row.health["digest"][:10] != data["identifier"]:
                data["status"] = "changed_since_test"
            if row.health and data.get("identifier") and row.health["digest"][:10] == data["identifier"]:
                data.update({k: v for k, v in row.health.items() if k != "digest"})
                if data["checked"] < now - 86400 and data["status"] == "healthy":
                    data["status"] = "stale"
                if data.get("expires_at", now + 1) <= now:
                    data["status"] = "expired"
                if data.get("data_access_expires_at", now + 1) <= now:
                    data["status"] = "data_access_expired"
            data["monitoring"] = bool(row.next_check)
            data["rollback"] = bool(live(row.previous, now))
            if live(row.candidate, now) and row.candidate["owner"] == str(actor.id):
                data["candidate"] = {**inspect_item(key, row.candidate["item"], env),
                                     "until": row.candidate["until"]}
        entries.append(data)
    accounts = db.scalars(select(IntegrationConnection).where(
        IntegrationConnection.integration_type == INTEGRATION_TYPE,
        IntegrationConnection.is_enabled.is_(True),
        IntegrationConnection.credential_ciphertext.is_not(None),
    ).order_by(IntegrationConnection.updated_at.desc())).all()
    history = db.scalars(select(AuditEvent).where(AuditEvent.entity_type == "credential_selection")
                         .order_by(AuditEvent.id.desc()).limit(25)).all()
    return {"ready": available, "entries": entries,
            "accounts": [{"id": r.id, "account": r.config.get("instagram_user_id"),
                          "name": r.name, "created": r.created_at} for r in accounts],
            "datasets": [{"name": name, "updated": path.stat().st_mtime if path and path.is_file() else None}
                         for name, path in (("GeoLite", geo.geolite_path), ("DB-IP", geo.dbip_path))],
            "history": [{"time": event.created_at, "actor": event.actor_user_id, "action": event.action,
                         **event.details} for event in history]}


def prepare(db, key, body):
    if body.source == "environment":
        return {"source": "environment"}
    if body.source == "facebook_login":
        connection = db.get(IntegrationConnection, body.connection_id) if body.connection_id else None
        if (key != META or not connection or connection.integration_type != INTEGRATION_TYPE
                or not connection.is_enabled or not connection.credential_ciphertext):
            raise HTTPException(422, "Select an enabled Facebook connection.")
        return facebook(connection)
    value = body.secret.get_secret_value().strip() if body.secret else ""
    if not 8 <= len(value) <= 8192 or not value.isascii() or not value.isprintable() or " " in value:
        raise HTTPException(422, "Provide a single credential without spaces or control characters.")
    if key == META and not body.account:
        raise HTTPException(422, "Enter the numeric Instagram account ID.")
    return {"source": "managed", "cipher": encrypt_credential(value),
            "config": {"instagram_user_id": body.account} if key == META else {}}


def check(key, item, env, target="", previous=None):
    token, account, digest = resolve(key, item, env)
    if previous and previous.get("digest") == digest and previous.get("retry_at", 0) > time.time():
        return previous
    if key == META and item["source"] == "environment" and not get_settings().META_APP_SECRET.get_secret_value().strip():
        return {"status": "missing_configuration", "checked":int(time.time()), "digest":digest}
    result = probe(key, token, account, target)
    if result["status"] == "rate_limited":
        result["retry_at"] = int(time.time()) + result.pop("retry_seconds", 600)
    now = int(time.time())
    last = previous.get("last_success") if previous and previous.get("digest") == digest else None
    return {**result, "checked": now, "digest": digest,
            "last_success": now if result["status"] == "healthy" else last}


def conflict():
    raise HTTPException(409, "Selection changed or the test expired. Refresh and test again.")


@router.post("/{key}")
def change(key: str, body: Action, actor: CurrentUserAccount, db: Session = Depends(get_db)):
    authorize(db, actor, body.action != "test")
    if key not in FEATURES:
        raise HTTPException(404, "Unknown provider")
    if not ready(db):
        raise HTTPException(409, "Apply r13_0021 to enable changes.")
    row = db.get(Key, key)
    if (row.revision if row else 0) != body.revision:
        conflict()
    original = effective(db, key, row)
    env = environment()[0]
    now = int(time.time())
    action = body.action
    health = row.health if row else None
    selection = row.selection if row else {"source": "automatic"}
    prior = row.previous if row and live(row.previous, now) else None
    pending = row.candidate if row and live(row.candidate, now) else None
    outcome = "saved"
    item = original
    schedule = row.next_check if row else 0
    try:
        if action == "monitor":
            if key == "exa" or not resolve(key, item, env)[0]:
                raise HTTPException(422, "Monitoring unavailable for this selection.")
            schedule = now
        elif action == "stop":
            schedule = 0
        elif action == "test":
            if original["source"] == "disabled":
                raise HTTPException(409, "This integration is disabled.")
            health = check(key, original, env, body.target, health)
            outcome = health["status"]
        elif action == "cancel":
            pending = None
        elif action == "disable":
            if original["source"] == "disabled":
                conflict()
            schedule = 0
            selection = item = {"source": "disabled"}
            pending = health = None
            prior = {"item": original, "until": now + 86400}
        elif action in ("prepare", "renew", "rollback"):
            if action == "rollback":
                if not prior:
                    conflict()
                item = prior["item"]
            elif action == "renew":
                if (key != META or not health or health.get("type") != "USER"
                        or health["status"] != "healthy" or health.get("expires_at", 0) <= now
                        or health["expires_at"] > now + 7200):
                    raise HTTPException(409, "Reconnect through Facebook Login to renew access.")
                token, account, digest = resolve(key, original, env)
                if health["digest"] != digest:
                    conflict()
                with httpx.Client(timeout=10, trust_env=False) as client:
                    renewed, _ = _exchange_long_lived_token(get_settings(), token, client=client)
                item = {"source": "managed", "cipher": encrypt_credential(renewed),
                        "config": {"instagram_user_id": account}}
            else:
                item = prepare(db, key, body)
            result = check(key, item, env, body.target)
            outcome = result["status"]
            if outcome == "healthy":
                pending = {"item": item, "until": now + 600, "owner": str(actor.id), "health": result}
                outcome = "tested"
        elif action == "activate":
            if not pending or pending["owner"] != str(actor.id):
                conflict()
            item = pending["item"]
            if any(pending["health"].get(field, now + 1) <= now for field in ("expires_at", "data_access_expires_at")):
                conflict()
            if item["source"] == "facebook_login":
                connection = db.get(IntegrationConnection, UUID(item["connection_id"]))
                if not connection or not connection.is_enabled or facebook(connection) != item:
                    conflict()
            if resolve(key, item, env)[2] != pending["health"]["digest"]:
                conflict()
            prior = ({"item": original, "until": now + 86400}
                     if original["source"] != "disabled" else None)
            selection, health, pending = item, pending["health"], None
            outcome = "activated"
    except CredentialVaultError:
        raise HTTPException(503, "Check the server credential encryption key.") from None
    except InstagramIntegrationError as exc:
        raise HTTPException(422, str(exc)) from None

    values = dict(selection=selection, health=health, revision=body.revision + 1, candidate=pending,
                  previous=prior, next_check=schedule)
    check_session(db, actor, actor.current_session_id, recent=action != "test")
    if row:
        saved = db.execute(update(Key).where(Key.provider == key, Key.revision == body.revision).values(**values))
        if saved.rowcount != 1:
            conflict()
    else:
        db.add(Key(provider=key, **values))
    db.add(AuditEvent(actor_user_id=actor.id, entity_type="credential_selection", action="credential." + action,
                      details={"provider": key, "source": item["source"], "revision": body.revision + 1,
                               "outcome": outcome}))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        conflict()
    return {"outcome": outcome}
