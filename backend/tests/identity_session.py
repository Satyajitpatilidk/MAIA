"""Issue real persisted sessions for fixture accounts."""

from app.db.session import get_sessionmaker
from app.db.revision13.models import UserAccount
from app.modules.identity.sessions import start


def create_access_token(user_id, password_hash):
    with get_sessionmaker()() as db:
        account = db.get(UserAccount, user_id)
        assert account and account.password_hash == password_hash
        token = start(db, account, "login", "Test")
        db.commit()
        return token
