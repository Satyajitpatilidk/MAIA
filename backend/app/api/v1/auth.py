"""Revision 13 sign-in and current-account endpoints; no signup route exists."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import CurrentUserAccount
from app.api.v1.schemas import AccountDTO, LoginRequest, TokenResponse
from app.core.security import create_access_token, hash_password, verify_password
from app.db.revision13.models import UserAccount
from app.db.session import get_db
from app.modules.identity.access import normalize_login_id

router = APIRouter(prefix="/api/v1/auth", tags=["Revision 13 authentication"])
_DUMMY_HASH = hash_password("not-a-real-account-password")


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    account = db.scalar(select(UserAccount).where(UserAccount.login_id == normalize_login_id(body.login_id)))
    stored_hash = account.password_hash if account else _DUMMY_HASH
    password_matches = verify_password(body.password, stored_hash)
    if account is None or not password_matches or account.is_active != 1:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid login ID or password")
    return TokenResponse(access_token=create_access_token(account.id, account.password_hash), user=AccountDTO.model_validate(account))


@router.get("/me", response_model=AccountDTO)
def current_account(account: CurrentUserAccount) -> AccountDTO:
    return AccountDTO.model_validate(account)
