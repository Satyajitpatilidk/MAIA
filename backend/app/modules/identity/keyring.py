"""Application-wide selections. Read once per use, never mutate cached Settings."""
from sqlalchemy import inspect, select
from pydantic import SecretStr

from app.db.revision13.models import CredentialSelection, IntegrationConnection
from app.db.session import session_scope
from app.modules.identity.credentials import decrypt_credential

FIELDS = {
    "gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
    "exa": "EXA_API_KEY", "firecrawl": "FIRECRAWL_API_KEY", "ipinfo": "ipinfo_token",
}
META = "instagram"


def ready(db):
    # During rolling upgrades, existing installations retain their original settings.
    return inspect(db.connection()).has_table(CredentialSelection.__table__.name)


def selections(db):
    if not ready(db):
        return {}
    return {row.provider: row for row in db.scalars(select(CredentialSelection))}


def runtime_keys(config, db=None):
    if db is None:
        # A separate session closing on a shared SQLite connection can roll back
        # a concurrent worker's uncommitted task claim. Use the worker lock.
        with session_scope() as session:
            return runtime_keys(config, session)
    rows = selections(db)
    changes = {}
    for key, field in FIELDS.items():
        if not hasattr(config, field) or key not in rows:
            continue
        item = rows[key].selection
        if item["source"] == "managed":
            changes[field] = SecretStr(decrypt_credential(item["cipher"]))
        elif item["source"] == "disabled":
            changes[field] = None if key == "ipinfo" else SecretStr("")
            if key == "ipinfo":
                changes["ipinfo_enabled"] = False
            if key == "gemini":
                changes["LLM_PROVIDER_API_KEY"] = SecretStr("")
    return config.model_copy(update=changes) if changes else config


def instagram_source(db, settings):
    """Resolve the selected account and its token together, including explicit disable."""
    from app.modules.integrations.instagram import get_default_instagram_connection
    row = db.get(CredentialSelection, META) if ready(db) else None
    item = row.selection if row else {"source": "automatic"}
    source = item["source"]
    if source == "automatic":
        default = get_default_instagram_connection(db)
        return default, settings, "facebook_login" if default else "environment"
    if source == "environment":
        return None, settings, source
    if source == "disabled":
        return None, settings.model_copy(update={"META_ACCESS_TOKEN": SecretStr("")}), source
    return IntegrationConnection(
        config=item["config"], credential_ciphertext=item["cipher"],
    ), settings, source
