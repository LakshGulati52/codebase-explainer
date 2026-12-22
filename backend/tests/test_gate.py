import json
from pathlib import Path

import pytest
from pydantic import SecretStr

from app import usage
from app.config import get_settings
from app.gate import MAX_BODY_BYTES

ROOT = Path(__file__).parent.parent.parent
KEY = {"X-Site-Key": "the-key"}


@pytest.fixture
def online(monkeypatch):
    monkeypatch.setattr(get_settings(), "site_key", SecretStr("the-key"))


@pytest.mark.parametrize("headers", [{}, {"X-Site-Key": ""}, {"X-Site-Key": "wrong"}])
@pytest.mark.parametrize("path", ["/api/auth/me", "/docs", "/openapi.json", "/api/health/../auth"])
def test_requests_must_come_through_the_site(visitor, online, path, headers):
    assert visitor.get(path, headers=headers).status_code == 403


def test_odd_characters_in_the_key_are_refused(visitor, online):
    assert visitor.get("/api/auth/me", headers={b"X-Site-Key": b"\xff\xe9"}).status_code == 403


def test_site_and_health_checks_get_in(visitor, online):
    assert visitor.get("/api/health").status_code == 200
    assert visitor.get("/openapi.json", headers=KEY).status_code == 200


def test_no_key_is_needed_locally(visitor):
    assert visitor.get("/openapi.json").status_code == 200


def in_pieces():
    for _ in range(100):
        yield b"x" * 1000


@pytest.mark.parametrize("content", [b"x" * (MAX_BODY_BYTES + 1), in_pieces()])
def test_huge_bodies_are_cut_off(visitor, content):
    response = visitor.post(
        "/api/auth/login", content=content, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413


def sign_up(visitor, number: int, address: str):
    body = {"email": f"p{number}@example.com", "password": "long enough"}
    # Render adds its own neighbour's address to the end.
    headers = {**KEY, "X-Forwarded-For": f"{address}, 10.0.0.1"}
    return visitor.post("/api/auth/signup", json=body, headers=headers).status_code


@pytest.mark.parametrize(
    ("first", "neighbour", "stranger"),
    [
        ("203.0.113.5", "203.0.113.5", "203.0.113.6"),
        ("2001:db8:0:1::1", "2001:db8:0:1:ffff::2", "2001:db8:0:2::1"),
    ],
)
def test_sign_ups_are_limited_per_network(client, visitor, online, first, neighbour, stranger):
    count = usage.ADDRESS_SIGNUPS.count
    assert [sign_up(visitor, n, first) for n in range(count)] == [201] * count
    assert sign_up(visitor, 90, neighbour) == 429
    assert sign_up(visitor, 91, stranger) == 201


def test_log_ins_are_limited_per_network(client, visitor):
    codes = [
        visitor.post(
            "/api/auth/login", json={"email": f"x{n}@example.com", "password": "x"}
        ).status_code
        for n in range(usage.ADDRESS_LOGINS.count + 1)
    ]
    assert codes == [401] * usage.ADDRESS_LOGINS.count + [429]


def test_site_sends_the_header_that_we_check():
    routes = json.loads((ROOT / "frontend/vercel.json").read_text())["routes"]
    (transform,) = routes[1]["transforms"]
    assert transform["target"]["key"] == "x-site-key"
