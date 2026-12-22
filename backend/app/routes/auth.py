from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import accounts, usage
from app.accounts import CurrentUser
from app.db import Db
from app.gate import visitor_address
from app.models import User

router = APIRouter(prefix="/api/auth", tags=["accounts"])

# Only catches typing mistakes. Proving that an address is real needs a confirmation email.
Email = Annotated[
    str,
    Field(max_length=254, pattern=r"^[^@\s\x00-\x1f]+@[^@\s\x00-\x1f]+\.[^@\s\x00-\x1f]+$"),
    AfterValidator(str.lower),
]


class SignUp(BaseModel):
    email: Email
    password: str = Field(min_length=10, max_length=128)


class LogIn(BaseModel):
    email: Email
    password: str = Field(max_length=128)


class Account(BaseModel):
    id: int
    email: str


@router.post("/signup", status_code=201)
def sign_up(body: SignUp, request: Request, response: Response, db: Db) -> Account:
    usage.spend(db, usage.ADDRESS_SIGNUPS, visitor_address(request))
    usage.spend(db, usage.ALL_SIGNUPS)
    user = User(email=body.email, password_hash=accounts.hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "An account with this email already exists.") from exc
    return _log_in(response, db, user)


@router.post("/login")
def log_in(body: LogIn, request: Request, response: Response, db: Db) -> Account:
    usage.spend(db, usage.ADDRESS_LOGINS, visitor_address(request))
    user = db.scalar(select(User).where(User.email == body.email))
    stored = user.password_hash if user else None
    # Counted before checking, so many guesses sent at once can't slip past the limit.
    usage.spend(db, usage.LOGINS, body.email)
    if not accounts.password_matches(body.password, stored) or user is None:
        # The same answer for both, so this can't be used to look up who has an account.
        raise HTTPException(401, "Wrong email or password.")
    usage.reset(db, usage.LOGINS, body.email)
    usage.delete_old_counters(db)
    return _log_in(response, db, user)


@router.post("/logout", status_code=204)
def log_out(response: Response, db: Db, session: Annotated[str | None, Cookie()] = None) -> None:
    """Deletes the session on the server too, so a copied cookie stops working."""
    if session:
        accounts.end_session(db, session)
    response.delete_cookie(accounts.COOKIE, secure=True, httponly=True, samesite="lax")


@router.get("/me")
def me(user: CurrentUser) -> Account:
    return Account(id=user.id, email=user.email)


def _log_in(response: Response, db: Db, user: User) -> Account:
    account = Account(id=user.id, email=user.email)
    response.set_cookie(
        accounts.COOKIE,
        accounts.start_session(db, user.id),
        max_age=int(accounts.SESSION_LIFETIME.total_seconds()),
        httponly=True,  # JavaScript can't read it, so injected scripts can't steal it
        secure=True,  # HTTPS only. Browsers make an exception for localhost
        samesite="lax",  # other sites can't make the browser send it with a POST
    )
    return account
