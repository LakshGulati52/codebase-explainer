"""Passwords and login sessions."""

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import Db
from app.models import LoginSession, User

COOKIE = "session"
SESSION_LIFETIME = timedelta(days=30)

# scrypt is slow and uses memory on purpose, so guessing billions of passwords from a
# stolen database is expensive. N=2^14, r=8, p=5 is one of OWASP's recommended settings.
N, R, P = 2**14, 8, 5
# Each hash needs 16 MB. Without a cap, a burst of logins could use up the server's memory.
_hashing = BoundedSemaphore(4)


def hash_password(password: str) -> str:
    """The settings are stored too, so they can be raised later without breaking old hashes."""
    salt = secrets.token_bytes(16)
    return f"scrypt${N}${R}${P}${_encode(salt)}${_encode(_scrypt(password, salt, N, R, P))}"


def password_matches(password: str, stored: str | None) -> bool:
    """With no stored hash, do the same work anyway, so the time taken doesn't show
    whether an account exists."""
    if stored is None:
        _scrypt(password, b"0" * 16, N, R, P)
        return False
    _, n, r, p, salt, expected = stored.split("$")
    actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    # compare_digest takes the same time wherever the first difference is.
    return hmac.compare_digest(actual, base64.b64decode(expected))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _hashing:
        return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=2**26, dklen=32)


def _encode(data: bytes) -> str:
    return base64.b64encode(data).decode()


def start_session(db: Session, user_id: int) -> str:
    """Return a new random token for the cookie. Only its hash is stored."""
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= func.now()))
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=_token_hash(token),
            user_id=user_id,
            expires_at=datetime.now(UTC) + SESSION_LIFETIME,
        )
    )
    db.commit()
    return token


def end_session(db: Session, token: str) -> None:
    db.execute(delete(LoginSession).where(LoginSession.token_hash == _token_hash(token)))
    db.commit()


def _token_hash(token: str) -> str:
    # A fast hash is fine here: the token is 256 random bits, so it can't be guessed.
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(db: Db, session: Annotated[str | None, Cookie()] = None) -> User:
    user = session and db.scalar(
        select(User)
        .join(LoginSession)
        .where(
            LoginSession.token_hash == _token_hash(session),
            LoginSession.expires_at > func.now(),
        )
    )
    if not user:
        raise HTTPException(401, "Please log in.")
    return user


# A route that takes this parameter can only be used while logged in.
CurrentUser = Annotated[User, Depends(current_user)]
