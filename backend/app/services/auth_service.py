"""Signup, login, password checks, and fan account creation."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import AuthResponse, LoginRequest, SignupRequest, UserResponse


class DuplicateEmailError(Exception):
    pass


def signup(db: Session, request: SignupRequest) -> AuthResponse:
    email = str(request.email)
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise DuplicateEmailError

    user = User(
        email=email,
        name=request.name,
        password_hash=hash_password(request.password),
        role="fan",
    )
    db.add(user)
    try:
        db.flush()
        response = _auth_response(user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        original = str(exc.orig)
        constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint_name == "ix_users_email" or "UNIQUE constraint failed: users.email" in original:
            raise DuplicateEmailError from exc
        raise
    return response


def login(db: Session, request: LoginRequest) -> AuthResponse | None:
    user = db.scalar(select(User).where(User.email == str(request.email)))
    if user is None or not verify_password(request.password, user.password_hash):
        return None
    return _auth_response(user)


def _auth_response(user: User) -> AuthResponse:
    return AuthResponse(
        access_token=create_access_token(str(user.id)),
        user=UserResponse.model_validate(user),
    )
