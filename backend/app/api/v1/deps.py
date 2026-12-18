"""Authentication and role dependencies for the Revision 13 API."""

from collections.abc import Callable
from hmac import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_access_token, password_session_tag
from app.db.revision13.models import FeaturePermission, UserAccount, UserPermissionOverride
from app.db.session import get_db

bearer_scheme = HTTPBearer(auto_error=False)
BRAND_ACTIONS = {("brand_profiles", action) for action in ("read", "manage", "analyze", "approve")} | {
    ("brand_ideas", action) for action in ("generate", "review", "export")
}
DEFAULT_ROLE_PERMISSIONS: dict[str, frozenset[tuple[str, str]]] = {
    "ADMIN": frozenset(
        {
            *BRAND_ACTIONS,
            ("geo", "read"), ("geo", "manage"), ("geo", "export"),
            ("admin.users", "read"),
            ("admin.monitoring", "read"),
            ("admin.audit", "read"),
            ("notifications", "read"),
            ("chat", "read"),
            ("chat", "create"),
            ("chat", "send"),
            ("chat", "cancel"),
            ("chat", "retry"),
            ("research", "read"),
            ("research", "create"),
            ("research", "start"),
            ("research", "pause"),
            ("research", "resume"),
            ("research", "stop"),
            ("research", "retry"),
            ("research", "approve"),
            ("research", "review"),
        }
    ),
    "USER": frozenset(
        {
            *BRAND_ACTIONS,
            ("geo", "read"), ("geo", "manage"), ("geo", "export"),
            ("notifications", "read"),
            ("company_context", "read"),
            ("company_context", "create"),
            ("company_context", "switch"),
            ("company_context", "manage"),
            ("company_context", "review"),
            ("company_context", "restore"),
            ("competitors", "read"),
            ("competitors", "create"),
            ("competitors", "manage"),
            ("competitors", "discover"),
            ("competitors", "review"),
            ("opportunities", "read"),
            ("opportunities", "manage"),
            ("opportunities", "discover"),
            ("opportunities", "review"),
            ("opportunities", "campaigns"),
            ("opportunities", "draft"),
            ("opportunities", "approve"),
            ("opportunities", "analytics"),
            ("opportunities", "export"),
            ("chat", "read"),
            ("chat", "create"),
            ("chat", "send"),
            ("chat", "cancel"),
            ("chat", "retry"),
            ("research", "read"),
            ("research", "create"),
            ("research", "start"),
            ("research", "pause"),
            ("research", "resume"),
            ("research", "stop"),
            ("research", "retry"),
            ("research", "approve"),
            ("research", "review"),
            ("research", "write"),
        }
    ),
}


def has_feature_permission(db: Session, account: UserAccount, feature: str, action: str) -> bool:
    if account.user_role == "SUPER_ADMIN":
        return True
    override = db.scalar(
        select(UserPermissionOverride).where(
            UserPermissionOverride.owner_user_id == account.id,
            UserPermissionOverride.feature == feature,
            UserPermissionOverride.action == action,
        )
    )
    if override is not None:
        return override.is_enabled
    permission = db.scalar(
        select(FeaturePermission).where(
            FeaturePermission.principal_role == account.user_role,
            FeaturePermission.feature == feature,
            FeaturePermission.action == action,
        )
    )
    if permission is not None:
        return permission.is_enabled
    return (feature, action) in DEFAULT_ROLE_PERMISSIONS.get(account.user_role, frozenset())


def get_current_account(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> UserAccount:
    if credentials is None or credentials.scheme.casefold() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    session = decode_access_token(credentials.credentials)
    if session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session is invalid or expired")
    account_id, session_tag, sid = session
    account = db.scalar(select(UserAccount).where(UserAccount.id == account_id))
    if account is None or account.is_active != 1:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session is invalid or account is inactive")
    expected_tag = password_session_tag(account.password_hash, get_settings().JWT_SECRET_KEY)
    if not compare_digest(session_tag, expected_tag):
        raise HTTPException(status_code=401, detail="Session is invalid or expired")
    from app.modules.identity.sessions import check_session
    check_session(db, account, sid)
    account.current_session_id = sid
    return account


def require_roles(*roles: str) -> Callable:
    def dependency(account: UserAccount = Depends(get_current_account)) -> UserAccount:
        if account.user_role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Role permission required")
        return account

    return dependency


def require_feature(feature: str, action: str) -> Callable:
    """Require a Super Admin or the account's effective role/individual grant."""
    def dependency(
        account: UserAccount = Depends(get_current_account),
        db: Session = Depends(get_db),
    ) -> UserAccount:
        if not has_feature_permission(db, account, feature, action):
            raise HTTPException(status_code=403, detail="Feature permission required")
        return account

    return dependency


CurrentUserAccount = Annotated[UserAccount, Depends(get_current_account)]
