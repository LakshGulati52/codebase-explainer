import httpx2
import pytest

from app.ingest import limits
from app.ingest.errors import GitHubUnavailable, IngestError, RepoNotFound
from app.ingest.github import GitHub, Snapshot, parse_repo_url
from tests.helpers import SHA


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/pallets/flask",
        "http://github.com/pallets/flask/",
        "https://www.github.com/pallets/flask.git",
        "github.com/pallets/flask",
        "  https://GitHub.com/pallets/flask?tab=readme-ov-file#install ",
    ],
)
def test_accepts_repository_links(url):
    assert parse_repo_url(url) == ("pallets", "flask")


@pytest.mark.parametrize(
    "url",
    [
        "",
        "flask",
        "https://github.com/pallets",
        "https://github.com/pallets/flask/tree/main/src",
        "https://gitlab.com/pallets/flask",
        # Attempts to make the server call somewhere else
        "http://localhost/pallets/flask",
        "http://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
        "https://github.com@evil.example/a/b",
        "https://github.com:8080/a/b",
        "https://github.com.evil.example/a/b",
        "https://github.com/../..",
        "https://github.com/a/..",
        "https://github.com/a/b%2Fc",
        "https://github.com/a/b\r\nHost: evil",
        "https://[bad/a/b",
    ],
)
def test_rejects_everything_else(url):
    with pytest.raises(IngestError):
        parse_repo_url(url)


def github(handler, token=None) -> GitHub:
    return GitHub(token, transport=httpx2.MockTransport(handler))


def test_resolve_uses_githubs_spelling_and_pins_a_commit():
    def handler(request):
        if request.url.path.endswith("/commits"):
            return httpx2.Response(200, json=[{"sha": SHA}])
        return httpx2.Response(
            200, json={"name": "Flask", "owner": {"login": "Pallets"}, "private": False}
        )

    assert github(handler).resolve("pallets", "flask") == Snapshot("Pallets", "Flask", SHA)


def test_private_repository_is_hidden_even_if_the_token_can_see_it():
    body = {"name": "b", "owner": {"login": "a"}, "private": True}
    with pytest.raises(RepoNotFound):
        github(lambda _: httpx2.Response(200, json=body), token="t").resolve("a", "b")


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (404, RepoNotFound),
        (409, IngestError),
        (301, IngestError),
        (403, GitHubUnavailable),
        (429, GitHubUnavailable),
        (500, GitHubUnavailable),
    ],
)
def test_github_errors_become_clear_messages(status, error):
    with pytest.raises(error):
        github(lambda _: httpx2.Response(status, json={})).resolve("a", "b")


def test_token_goes_to_the_api_only():
    seen = {}

    def handler(request):
        seen[request.url.host] = request.headers.get("authorization")
        return httpx2.Response(404)

    client = github(handler, token="secret")
    with pytest.raises(RepoNotFound):
        client.resolve("a", "b")
    with pytest.raises(GitHubUnavailable):
        client.download(Snapshot("a", "b", SHA))
    assert seen == {"api.github.com": "Bearer secret", "codeload.github.com": None}


def test_download_does_not_follow_redirects():
    calls = []

    def handler(request):
        calls.append(request.url.host)
        return httpx2.Response(302, headers={"Location": "http://localhost/secret"})

    with pytest.raises(GitHubUnavailable):
        github(handler).download(Snapshot("a", "b", SHA))
    assert calls == ["codeload.github.com"]


def test_download_stops_early_when_too_large(monkeypatch):
    monkeypatch.setattr(limits, "MAX_DOWNLOAD_BYTES", limits.MB)
    sent = 0

    def body():
        nonlocal sent
        for _ in range(1000):
            sent += 64 * 1024
            yield b"x" * 64 * 1024

    with pytest.raises(IngestError, match="too large"):
        github(lambda _: httpx2.Response(200, content=body())).download(Snapshot("a", "b", SHA))
    assert sent < 2 * limits.MB
