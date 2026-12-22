"""In-process HTTP bridge for role acceptance. No TCP listener or persistent accounts."""
import base64
import json
import sys
from contextlib import redirect_stdout
import logging

output = sys.stdout
with redirect_stdout(sys.stderr):
    from tests.conftest import (
        app, create_engine, Revision13Base, sessionmaker, use_sessionmaker, StaticPool, TestClient,
    )
    from tests.test_revision13_identity import _account
    from app.db.revision13.models import CompanyContext
    from app.core.config import get_settings

    assert get_settings().DATABASE_URL.startswith("sqlite")
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Revision13Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    use_sessionmaker(factory)
    with factory() as db:
        for role, login in (("SUPER_ADMIN", "root"), ("ADMIN", "test2"), ("USER", "test1"), ("USER", "second")):
            user = _account(db, role, login)
            db.add(CompanyContext(owner_user_id=user.id, name=f"Workspace {login}"))
            db.commit()
    logging.disable(logging.INFO)
    with TestClient(app) as client:
        for line in sys.stdin:
            req = json.loads(line)
            if req.get("expire_second"):
                from app.db.revision13.models import AccountSession, UserAccount
                from app.db.revision13.base import utc_now
                from sqlalchemy import select, update
                with factory() as db:
                    db.execute(update(AccountSession).where(AccountSession.user_id == select(
                        UserAccount.id).where(UserAccount.login_id == "second").scalar_subquery()
                    ).values(expires_at=utc_now()))
                    db.commit()
                print(json.dumps({"id": req["id"]}), file=output, flush=True)
                continue
            assert req["url"].startswith("/api/v1/")
            res = client.request(req["method"], req["url"], content=req.get("body"),
                                 headers=req["headers"], follow_redirects=False)
            print(json.dumps(dict(id=req["id"], status=res.status_code,
                                  mime=res.headers.get("content-type", "application/json"),
                                  body=base64.b64encode(res.content).decode())), file=output, flush=True)
