"""Signup and login routes."""

from fastapi import APIRouter, HTTPException, status

from app.core.dependencies import DbSession
from app.schemas.auth import AuthResponse, LoginRequest, SignupRequest
from app.services.auth_service import DuplicateEmailError, login, signup

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def create_account(request: SignupRequest, db: DbSession) -> AuthResponse:
    try:
        return signup(db, request)
    except DuplicateEmailError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from None


@router.post("/login", response_model=AuthResponse)
def authenticate(request: LoginRequest, db: DbSession) -> AuthResponse:
    response = login(db, request)
    if response is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return response
