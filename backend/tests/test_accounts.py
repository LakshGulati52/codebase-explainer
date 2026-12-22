import hashlib
import json
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import accounts, usage
from app.accounts import hash_password, password_matches
from app.db import get_engine
from app.main import app
from app.models import LoginSession, User

ALICE = {"email": "alice@example.com", "password": "long enough"}


def run(statement):
    with Session(get_engine()) as db:
        result = db.execute(statement)
        rows = result.all() if statement.is_select else None
        db.commit()
        return rows


def test_password_hash_with_the_real_settings():
    stored = hash_password("pässword 🔑")
    assert stored.startswith("scrypt$16384$8$5$")
    assert password_matches("pässword 🔑", stored)
    assert not password_matches("password", stored)
    assert not password_matches("anything", None)
    assert hash_password("pässword 🔑") != stored, "each hash needs its own salt"


def test_old_hashes_work_after_the_settings_change(monkeypatch):
    monkeypatch.setattr(accounts, "N", 2)
    stored = hash_password("long enough")
    monkeypatch.setattr(accounts, "N", 4)
    assert password_matches("long enough", stored)


def test_sign_up_log_out_log_in(sign_up, visitor):
    alice = sign_up("alice@example.com")
    assert alice.get("/api/auth/me").json()["email"] == "alice@example.com"

    copied = alice.cookies["session"]
    assert alice.post("/api/auth/logout").status_code == 204
    assert "session" not in alice.cookies
    visitor.cookies.set("session", copied)
    assert visitor.get("/api/auth/me").status_code == 401, "logout must work on the server"

    login = visitor.post("/api/auth/login", json=ALICE | {"email": "Alice@Example.com"})
    assert login.status_code == 200
    assert set(login.json()) == {"id", "email"}


def test_cookie_is_protected(sign_up, visitor):
    sign_up("alice@example.com")
    cookie = visitor.post("/api/auth/login", json=ALICE).headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=lax", "path=/"))


def test_the_database_holds_no_usable_secrets(sign_up):
    token = sign_up("alice@example.com").cookies["session"]
    assert run(select(LoginSession.token_hash)) == [(hashlib.sha256(token.encode()).hexdigest(),)]
    assert "long enough" not in run(select(User.password_hash))[0][0]


def test_expired_session(sign_up):
    alice = sign_up("alice@example.com")
    run(update(LoginSession).values(expires_at=func.now()))
    assert alice.get("/api/auth/me").status_code == 401
    alice.post("/api/auth/login", json=ALICE)
    assert run(select(func.count()).select_from(LoginSession)) == [(1,)], "old one is deleted"


def test_wrong_password_and_unknown_email_look_the_same(sign_up, visitor):
    sign_up("alice@example.com")
    wrong = visitor.post("/api/auth/login", json=ALICE | {"password": "not the one"})
    unknown = visitor.post("/api/auth/login", json=ALICE | {"email": "bob@example.com"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_one_account_per_email(sign_up, visitor):
    sign_up("alice@example.com")
    again = visitor.post("/api/auth/signup", json=ALICE | {"email": "ALICE@example.com"})
    assert again.status_code == 409


@pytest.mark.parametrize(
    "change",
    [
        {"email": "alice"},
        {"email": "a b@example.com"},
        {"email": "a\x00@example.com"},
        {"email": "a" * 250 + "@example.com"},
        {"password": "too short"},
        {"password": "x" * 129},
        {"password": "\ud800" * 12},
    ],
)
def test_bad_sign_up_details(sign_up, visitor, change):
    # Built by hand, because the client can't send broken Unicode itself.

    body = json.dumps(ALICE | change)
    headers = {"Content-Type": "application/json"}
    reply = visitor.post("/api/auth/signup", content=body, headers=headers)
    assert reply.status_code == 422
    assert (ALICE | change)["password"] not in reply.text, "passwords must not be sent back"


def test_password_guessing_is_stopped(sign_up, visitor):
    sign_up("alice@example.com")
    sign_up("bob@example.com")
    wrong = ALICE | {"password": "not the one"}
    codes = [visitor.post("/api/auth/login", json=wrong).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    blocked = visitor.post("/api/auth/login", json=ALICE)
    assert blocked.status_code == 429, "even the right password has to wait"
    assert 0 < int(blocked.headers["retry-after"]) <= 900
    bob = visitor.post("/api/auth/login", json=ALICE | {"email": "bob@example.com"})
    assert bob.status_code == 200


def test_logging_in_clears_earlier_mistakes(sign_up, visitor):
    sign_up("alice@example.com")
    for _ in range(3):
        for _ in range(6):
            visitor.post("/api/auth/login", json=ALICE | {"password": "not the one"})
        assert visitor.post("/api/auth/login", json=ALICE).status_code == 200


def test_sign_ups_are_limited(sign_up, visitor, monkeypatch):
    few = usage.Limit("all-signups", 1, timedelta(days=1), "Too many.")
    monkeypatch.setattr(usage, "ALL_SIGNUPS", few)
    sign_up("alice@example.com")
    bob = visitor.post("/api/auth/signup", json=ALICE | {"email": "bob@example.com"})
    assert bob.status_code == 429


def test_another_site_cannot_log_a_visitor_in(sign_up, visitor):
    """A form on another site can only send plain types, never JSON."""

    sign_up("alice@example.com")
    for content_type in ("text/plain", "application/x-www-form-urlencoded", None):
        headers = {"Content-Type": content_type} if content_type else {}
        reply = visitor.post("/api/auth/login", content=json.dumps(ALICE), headers=headers)
        assert reply.status_code == 422, content_type


PUBLIC = {
    ("GET", "/api/health"),
    ("GET", "/api/health/ready"),
    ("POST", "/api/auth/signup"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"),
}


def test_everything_else_needs_a_login(migrated, visitor):
    """Reads the real list of routes, so a new route can't be left open by accident."""
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if (method.upper(), path) not in PUBLIC:
                url = path.replace("{repository_id}", "1").replace("{chat_id}", "1")
                body = {"url": "x", "query": "x", "question": "x"}
                sent = body if method == "post" else None
                assert visitor.request(method.upper(), url, json=sent).status_code == 401, url
                checked += 1
    assert checked >= 10
