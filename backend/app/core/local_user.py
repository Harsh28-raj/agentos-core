"""The one local user of desktop mode, for code that runs outside a request (CLI, background jobs, extension context).

Requests get it from `Depends(get_current_user)` (app/core/deps.py), which creates it the same way on first use.
"""
from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.desktop import LOCAL_USER_EMAIL
from app.core.security import get_password_hash
from app.db.models import User


def local_user_id(session: Session) -> str:
    """The desktop-mode local user's id, created (with an unusable random password) if it does not exist yet."""
    user = _find(session)
    if user is None:
        session.add(User(email=LOCAL_USER_EMAIL, hashed_password=get_password_hash(secrets.token_urlsafe(32))))
        try:
            session.commit()
        except IntegrityError:  # the server created it at the same moment
            session.rollback()
        user = _find(session)
    return str(user.id)


def _find(session: Session) -> User | None:
    return session.execute(select(User).where(User.email == LOCAL_USER_EMAIL)).scalars().first()
