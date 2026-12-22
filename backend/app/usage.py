"""Usage limits, counted in Postgres so that they survive restarts."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import case, delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import UsageCounter


@dataclass(frozen=True)
class Limit:
    name: str
    count: int
    window: timedelta
    message: str


DAY = timedelta(days=1)

QUESTIONS = Limit("question", 30, DAY, "You've used today's questions.")
REPOSITORIES = Limit("repository", 10, DAY, "You've added today's maximum number of repositories.")
LOGINS = Limit("login", 10, timedelta(minutes=15), "Too many login attempts for this account.")

# Anyone can make many accounts, so the shared Gemini allowance needs limits of its own.
ALL_QUESTIONS = Limit("all-questions", 500, DAY, "The site has used today's questions.")
# For people without an account: a university or office may share one address.
ADDRESS_SIGNUPS = Limit("address-signup", 10, DAY, "Too many new accounts from your network.")
ADDRESS_LOGINS = Limit(
    "address-login", 50, timedelta(minutes=15), "Too many login attempts from your network."
)
ALL_SIGNUPS = Limit("all-signups", 100, DAY, "Too many new accounts today.")


def spend(db: Session, limit: Limit, who: object = "") -> None:
    """Count one use, or refuse with HTTP 429."""
    if seconds := take(db, limit, who):
        raise HTTPException(
            429, f"{limit.message} Try again in {_wait(seconds)}.", {"Retry-After": str(seconds)}
        )


def take(db: Session, limit: Limit, who: object = "", amount: int = 1) -> int:
    """Count some uses. Returns 0, or the seconds to wait if that is over the limit.

    Commits, so a later error can't undo it. It is a single statement, so two requests
    at the same moment can't both take the last place. The window starts at the first use.
    """
    over = UsageCounter.window_start <= func.now() - limit.window
    count, start = db.execute(
        insert(UsageCounter)
        .values(key=_key(limit, who), window_start=func.now(), count=amount)
        .on_conflict_do_update(
            index_elements=[UsageCounter.key],
            set_={
                "count": case((over, amount), else_=UsageCounter.count + amount),
                "window_start": case((over, func.now()), else_=UsageCounter.window_start),
            },
        )
        .returning(UsageCounter.count, UsageCounter.window_start)
    ).one()
    db.commit()
    if count <= limit.count:
        return 0
    return max(1, int((start + limit.window - datetime.now(UTC)).total_seconds()))


def reset(db: Session, limit: Limit, who: object) -> None:
    db.execute(delete(UsageCounter).where(UsageCounter.key == _key(limit, who)))
    db.commit()


def delete_old_counters(db: Session) -> None:
    db.execute(delete(UsageCounter).where(UsageCounter.window_start < func.now() - 2 * DAY))
    db.commit()


def _key(limit: Limit, who: object) -> str:
    return f"{limit.name}:{who}"


def _wait(seconds: int) -> str:
    minutes = -(-seconds // 60)
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes > 1 else ''}"
    hours = -(-minutes // 60)
    return f"{hours} hour{'s' if hours > 1 else ''}"
