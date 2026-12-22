"""Authentication and role dependencies for the Revision 13 API."""

from collections.abc import Callable
from hmac import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_access_token, password_session_tag
from app.db.revision13.models import FeaturePermission, UserAccount, UserPermissionOverride
from app.db.session import get_db

from app.modules.identity.permission_risk import CONTEXT_WRITES
from app.modules.identity.operations import RULES, operation

bearer_scheme = HTTPBearer(auto_error=False)
BRAND_ACTIONS = {("brand_profiles", action) for action in ("read", "manage", "analyze", "approve")} | {
    ("brand_ideas", action) for action in ("generate", "review", "export")
}
DEFAULT_ROLE_PERMISSIONS: dict[str, frozenset[tuple[str, str]]] = {
    "USER": frozenset(
        {
            *BRAND_ACTIONS,
            ("geo", "read"), ("geo", "manage"), ("geo", "export"),
            ("notifications", "read"),
            ("reports", "read"), ("reports", "create"),
            ("files", "read"), ("files", "download"),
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


ADMIN_READS = frozenset({
    ("admin.users", "read"), ("admin.audit", "read"), ("admin.monitoring", "read"),
})
DELEGATED = frozenset({
    ("admin.security", "read"), ("admin.security", "activity"),
    ("admin.users", "issue"), ("admin.users", "create"), ("admin.users", "reset"), ("admin.users", "pdf"),
    ("admin.users", "suspend"), ("admin.users", "reactivate"),
    ("admin.users", "revoke_sessions"), ("admin.monitoring", "stop"),
})
DEFAULT_ROLE_PERMISSIONS["ADMIN"] = DEFAULT_ROLE_PERMISSIONS["USER"] | ADMIN_READS
BUSINESS = DEFAULT_ROLE_PERMISSIONS["USER"] | set(RULES) | {("opportunities", "connect"), ("opportunities", "publish")}


USER_ACTIONS = frozenset(BUSINESS | CONTEXT_WRITES)
ADMIN_ACTIONS = USER_ACTIONS | ADMIN_READS
INDIVIDUAL_ADMIN_ACTIONS = ADMIN_ACTIONS | DELEGATED


def catalog(role, individual=False):
    if role == "USER":
        return USER_ACTIONS
    if role == "ADMIN":
        return INDIVIDUAL_ADMIN_ACTIONS if individual else ADMIN_ACTIONS
    return frozenset()


def validate_policy(role, feature, action, *, individual=False):
    if (feature, action) not in catalog(role, individual):
        raise HTTPException(422, "This action cannot be assigned to that role or scope.")


ADMIN_EXPANSION = frozenset(
    pair for pair in DEFAULT_ROLE_PERMISSIONS["ADMIN"]
    if pair[0] in {"company_context", "competitors", "opportunities"} or pair == ("research", "write")
)


def delegation_enabled(action):
    cfg = get_settings()
    enabled = {s.strip() for s in cfg.ROLE_DELEGATED_ACTIONS.split(",")}
    return cfg.ROLE_ROLLOUT == "delegation" and ("*" in enabled or action in enabled)


def decision(role, pair, accounts, roles, *, stage=None):
    if role == "SUPER_ADMIN":
        return pair in catalog("ADMIN", True)
    if pair not in catalog(role, True):
        return False
    if pair in DELEGATED:
        enabled = delegation_enabled(":".join(pair)) if stage is None else stage == "delegation"
        return enabled and bool(accounts.get(pair, False))
    if pair in RULES:
        parent = (pair[0], RULES[pair][0])
        return decision(role, parent, accounts, roles, stage=stage) and accounts.get(pair, roles.get(pair, True))
    if pair in accounts:
        return accounts[pair]
    if pair in CONTEXT_WRITES:
        parent = ("company_context", "manage")
        if parent in accounts:
            # A personal restriction survives broad role grants. Specific role denials still apply.
            return accounts[parent] and roles.get(pair, True)
        return roles.get(pair, decision(role, parent, accounts, roles, stage=stage))
    if role == "ADMIN" and pair in ADMIN_EXPANSION and (stage or get_settings().ROLE_ROLLOUT) == "protected":
        return roles.get(pair, False)
    return roles.get(pair, pair in DEFAULT_ROLE_PERMISSIONS.get(role, ()))


def capabilities(db, account):
    personal = {(r.feature, r.action): r.is_enabled for r in db.scalars(
        select(UserPermissionOverride).where(UserPermissionOverride.owner_user_id == account.id))}
    roles = {(r.feature, r.action): r.is_enabled for r in db.scalars(
        select(FeaturePermission).where(FeaturePermission.principal_role == account.user_role))}
    return [f"{f}:{a}" for f, a in sorted(catalog("ADMIN", True))
            if decision(account.user_role, (f, a), personal, roles)]


def require_user_action(db, actor, action, target_role):
    if actor.user_role == "SUPER_ADMIN" and target_role in {"ADMIN", "USER"}:
        return
    if target_role == "USER" and actor.user_role == "ADMIN" and has_feature_permission(db, actor, "admin.users", action):
        return
    raise HTTPException(403, "User management permission required")


def has_feature_permission(db: Session, account: UserAccount, feature: str, action: str) -> bool:
    pair = (feature, action)
    role = account.user_role
    if role == "SUPER_ADMIN":
        return decision(role, pair, {}, {})
    if pair not in catalog(role, True):
        return False
    if pair in CONTEXT_WRITES or pair in RULES:
        return f"{feature}:{action}" in capabilities(db, account)
    override = db.scalar(select(UserPermissionOverride.is_enabled).where(
        UserPermissionOverride.owner_user_id == account.id,
        UserPermissionOverride.feature == feature, UserPermissionOverride.action == action))
    if override is not None:
        return decision(role, pair, {pair: bool(override)}, {})
    if pair in DELEGATED:
        return False
    permission = db.scalar(select(FeaturePermission.is_enabled).where(
        FeaturePermission.principal_role == role, FeaturePermission.feature == feature,
        FeaturePermission.action == action))
    return decision(role, pair, {}, {} if permission is None else {pair: permission})


def worker_allowed(db, owner, feature, *actions):
    account = db.get(UserAccount, owner, populate_existing=True)
    return bool(account and account.is_active and all(
        has_feature_permission(db, account, feature, action) for action in actions
    ))


def get_current_account(
    request: Request,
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
    endpoint = request.scope["endpoint"]
    pair = operation(endpoint.__module__.split(".")[-1], endpoint.__name__, request.path_params)
    if pair:
        require_operation(db, account, *pair)
    return account


def require_operation(db, actor, feature, action):
    if not has_feature_permission(db, actor, feature, action):
        raise HTTPException(403, f"Permission required for {feature} / {action}.")
    from app.modules.identity.operations import observe
    observe(actor.id, (feature, action))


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
