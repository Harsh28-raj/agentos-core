"""FastAPI dependencies shared by the routers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core import config, desktop
from app.core.security import decode_token
from app.db.models import User
from app.db.postgres import AsyncSessionLocal

if TYPE_CHECKING:
    from app.extensions.loader import LoadedExtension


@dataclass(frozen=True)
class CurrentUser:
    id: str  # str(users.id) - this is the only user_id ever passed to agents and tools
    email: str


async def get_db():
    if not AsyncSessionLocal:
        raise HTTPException(status_code=503, detail="Database connection not configured")
    async with AsyncSessionLocal() as session:
        yield session


def _unauthorized(detail: str = "Invalid or expired token") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail,
                         headers={"WWW-Authenticate": "Bearer"})


async def get_current_user(
    authorization: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> CurrentUser:
    """Resolves the caller from the bearer token. Client-supplied user ids are never trusted."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _unauthorized("Missing bearer token")
    if config.DESKTOP:
        return await _desktop_user(authorization.split(" ", 1)[1].strip(), db)
    try:
        payload = decode_token(authorization.split(" ", 1)[1].strip())
    except jwt.PyJWTError:
        raise _unauthorized() from None
    email = payload.get("sub")
    if not email:
        raise _unauthorized()
    user = (await db.execute(select(User).where(User.email == email))).scalars().first()
    if user is None:
        raise _unauthorized("User no longer exists")
    return CurrentUser(id=str(user.id), email=user.email)


async def _desktop_user(token: str, db: AsyncSession) -> CurrentUser:
    """Desktop mode: the local token (OS keychain) identifies the one local user. JWTs are not accepted."""
    if not desktop.token_matches(token):
        raise _unauthorized("Invalid local token")
    return await _local_user(db)


async def _local_user(db: AsyncSession) -> CurrentUser:
    """The one desktop user, created on first use."""
    user = (await db.execute(select(User).where(User.email == desktop.LOCAL_USER_EMAIL))).scalars().first()
    if user is None:
        import secrets

        from app.core.security import get_password_hash
        user = User(email=desktop.LOCAL_USER_EMAIL, hashed_password=get_password_hash(secrets.token_urlsafe(32)))
        db.add(user)
        await db.commit()
        await db.refresh(user)
    return CurrentUser(id=str(user.id), email=user.email)


@dataclass(frozen=True, slots=True)
class ExtensionCaller:
    """A running extension calling the core host API, acting for the local desktop user (D-48)."""

    extension: LoadedExtension
    user: CurrentUser


async def get_extension_caller(request: Request, db: AsyncSession = Depends(get_db)) -> ExtensionCaller:
    """The only identity path besides `get_current_user` (D-48, desktop only): `X-Extension-Token` → the extension
    the core issued it to → the local user. Permissions are checked per endpoint with `require()`."""
    from app.extensions.host_api import TOKEN_HEADER

    tokens = getattr(request.app.state, "host_tokens", None)
    ext = tokens.resolve(request.headers.get(TOKEN_HEADER)) if tokens is not None else None
    if ext is None:
        raise _unauthorized("Invalid extension token")
    return ExtensionCaller(ext, await _local_user(db))
