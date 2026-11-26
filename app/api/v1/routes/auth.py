from datetime import UTC, datetime
from math import floor
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import AccessTokenDep, AuthServiceDep
from app.core.config import get_settings
from app.core.exceptions import PermissionDeniedError
from app.db.schemas import SessionTokens, AccessToken

REFRESH_COOKIE = "refresh_token"


def require_trusted_origin(request: Request) -> None:
    trusted_origin = str(get_settings().trusted_frontend_origin).removesuffix("/")
    if request.headers.getlist("origin") != [trusted_origin]:
        raise PermissionDeniedError("Untrusted Origin")


router = APIRouter(
    prefix="/auth", tags=["auth"], dependencies=[Depends(require_trusted_origin)]
)


def refresh_cookie_path() -> str:
    return f"{get_settings().api_v1_prefix}{router.prefix}"


def set_token_response(response: Response, tokens: SessionTokens) -> AccessToken:
    remaining = (tokens.expires_at - datetime.now(UTC)).total_seconds()
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token.get_secret_value(),
        max_age=max(0, floor(remaining)),
        path=refresh_cookie_path(),
        secure=True,
        httponly=True,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return tokens.access


@router.post("/login")
async def login(
    response: Response,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    service: AuthServiceDep,
) -> AccessToken:
    return set_token_response(
        response, await service.login(form.username, form.password)
    )


@router.post("/refresh")
async def refresh(
    request: Request, response: Response, service: AuthServiceDep
) -> AccessToken:
    return set_token_response(
        response, await service.refresh(request.cookies.get(REFRESH_COOKIE))
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request, response: Response, service: AuthServiceDep, access_token: AccessTokenDep
) -> None:
    await service.logout(access_token, request.cookies.get(REFRESH_COOKIE))
    response.delete_cookie(
        REFRESH_COOKIE,
        path=refresh_cookie_path(),
        secure=True,
        httponly=True,
        samesite="lax",
    )
