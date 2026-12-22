"""Worker-safe, opt-in provider checks with short database leases."""
import asyncio
import logging
import random
import time
from contextlib import asynccontextmanager, suppress

from sqlalchemy import select, update

from app.api.v1.keys import Key, check, effective, environment
from app.db.revision13.models import Notification, UserAccount
from app.db.session import get_sessionmaker
from app.modules.identity.credentials import CredentialVaultError
from app.modules.identity.keyring import ready

log = logging.getLogger(__name__)


def warning(health, now):
    if health["status"] != "healthy":
        return health["status"].replace("_", " ")
    expiry = min((health[k] for k in ("expires_at", "data_access_expires_at") if health.get(k)), default=0)
    if expiry:
        for days in (1, 3, 7, 14):
            if expiry <= now + days * 86400:
                return f"access expires within {days} day" + ("s" if days > 1 else "")
    return ""


def run_checks():
    factory = get_sessionmaker()
    now = int(time.time())
    with factory() as db:
        if not ready(db):
            return
        keys = list(db.scalars(select(Key.provider)))
    for key in keys:
        with factory() as db:
            row = db.get(Key, key)
            if not row:
                continue
            rev = row.revision
            changes = {name: None for name in ("candidate", "previous")
                       if (entry := getattr(row, name)) and entry["until"] <= now}
            due = 0 < row.next_check <= now and key != "exa"
            if due:
                changes["next_check"] = now + 900
            if not changes:
                continue
            acquired = db.execute(update(Key).where(
                Key.provider == key, Key.revision == rev, Key.next_check == row.next_check
            ).values(**changes))
            if acquired.rowcount != 1:
                continue
            item, old = effective(db, key, row), row.health or {}
            db.commit()
        if not due:
            continue
        try:
            result = check(key, item, environment()[0], previous=old)
        except CredentialVaultError:
            result = {"status": "vault_error", "digest": "", "checked": now}
        alert = warning(result, now)
        result["warning"] = alert
        delay = 21600 if result["status"] == "healthy" else 3600
        schedule = max(now + delay, result.get("retry_at", 0)) + random.randint(0, 120)
        with factory() as db:
            saved = db.execute(update(Key).where(
                Key.provider == key, Key.revision == rev, Key.next_check == now + 900
            ).values(health=result, next_check=schedule))
            if saved.rowcount != 1:
                continue
            if alert and (alert != old.get("warning") or old.get("digest") != result["digest"]):
                for owner in db.scalars(select(UserAccount.id).where(
                    UserAccount.user_role == "SUPER_ADMIN", UserAccount.is_active == 1
                )):
                    db.add(Notification(owner_user_id=owner, category="credentials",
                                        title=f"{key.title()} ? {alert}",
                                        body="Review API keys in Administration."))
            db.commit()


@asynccontextmanager
async def monitoring():
    async def loop():
        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.to_thread(run_checks)
            except Exception:
                # Driver errors may contain parameters. Keep operational logs value-free.
                log.warning("Credential monitoring did not complete. Retrying on the next cycle.")
    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
