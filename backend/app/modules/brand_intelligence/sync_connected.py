"""One scheduled refresh of explicitly connected, authorised accounts."""
from sqlalchemy import select
from app.db.session import get_sessionmaker
from app.db.revision13.models import PostRecord, UserAccount
from app.api.v1.publications import sync


def main():
    factory = get_sessionmaker()
    with factory() as db:
        jobs = [(r.company_context_id, r.owner_user_id, r.key) for r in db.scalars(
            select(PostRecord).filter_by(kind="connection")) if r.data.get("active")]
    errors = 0
    for company, owner, key in jobs:
        with factory() as db:
            try:
                user = db.get(UserAccount, owner)
                if not user or not user.is_active:
                    continue
                sync(company, key, "sync", user, db)
            except Exception:
                db.rollback()
                errors += 1
    print("Read-only account refreshes attempted", len(jobs), "failed", errors)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
