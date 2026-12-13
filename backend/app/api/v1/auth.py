from fastapi import APIRouter, status
from sqlalchemy import func, or_, select

from app.api.deps import DB, CurrentUser
from app.core.config import get_settings
from app.core.errors import ConflictError, ForbiddenError, UnauthorizedError, ValidationFailed
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User
from app.models.enums import UserRole
from app.schemas.auth import (
    LoginRequest,
    PasswordChange,
    RegisterRequest,
    TokenResponse,
    UserBrief,
    UserOut,
    UserUpdate,
)
from app.schemas.common import Message
from app.services import audit

router = APIRouter(tags=["auth"])


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: DB) -> TokenResponse:
    if not get_settings().allow_registration:
        raise ForbiddenError("Registration is disabled")
    exists = db.scalar(
        select(User.id).where(or_(func.lower(User.email) == body.email.lower(), func.lower(User.username) == body.username.lower()))
    )
    if exists:
        raise ConflictError("Email or username already registered")
    first_user = db.scalar(select(func.count(User.id))) == 0
    user = User(
        email=body.email.lower(),
        username=body.username,
        display_name=body.display_name,
        password_hash=hash_password(body.password),
        role=UserRole.ADMIN if first_user else UserRole.USER,
    )
    db.add(user)
    db.flush()
    audit.record(db, "user.register", "user", user.id, user_id=user.id)
    db.commit()
    token, expires = create_access_token(user.id)
    return TokenResponse(access_token=token, expires_in=expires, user=UserOut.model_validate(user))


@router.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest, db: DB) -> TokenResponse:
    ident = body.login.strip().lower()
    user = db.scalar(select(User).where(or_(func.lower(User.email) == ident, func.lower(User.username) == ident)))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise UnauthorizedError("Incorrect login or password")
    token, expires = create_access_token(user.id)
    return TokenResponse(access_token=token, expires_in=expires, user=UserOut.model_validate(user))


@router.get("/auth/me", response_model=UserOut)
def me(user: CurrentUser) -> User:
    return user


@router.patch("/auth/me", response_model=UserOut)
def update_me(body: UserUpdate, user: CurrentUser, db: DB) -> User:
    if body.email and body.email.lower() != user.email:
        if db.scalar(select(User.id).where(func.lower(User.email) == body.email.lower())):
            raise ConflictError("Email already registered")
        user.email = body.email.lower()
    if body.display_name is not None:
        user.display_name = body.display_name or None
    db.commit()
    return user


@router.post("/auth/me/password", response_model=Message)
def change_password(body: PasswordChange, user: CurrentUser, db: DB) -> Message:
    if not verify_password(body.current_password, user.password_hash):
        raise ValidationFailed("Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    audit.record(db, "user.password_change", "user", user.id, user_id=user.id)
    db.commit()
    return Message(message="Password changed")


@router.get("/users/search", response_model=list[UserBrief])
def search_users(q: str, user: CurrentUser, db: DB) -> list[User]:
    """Find users to add to a project (exact username or email prefix match only, max 10)."""
    term = q.strip().lower()
    if len(term) < 2:
        return []
    return list(
        db.scalars(
            select(User)
            .where(or_(func.lower(User.username).startswith(term), func.lower(User.email) == term), User.is_active)
            .limit(10)
        )
    )
