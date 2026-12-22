"""Talks to GitHub. The only network access that depends on user input.

The user never supplies an address to fetch. We pull 'owner' and 'name' out of
their link and build our own URLs to two fixed hosts, so a link can't make the
server call an internal address (server-side request forgery).
"""

import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx2

from app.ingest import limits
from app.ingest.errors import GitHubUnavailable, IngestError, RepoNotFound

API = "https://api.github.com"
ARCHIVES = "https://codeload.github.com"

OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")
SHA = re.compile(r"[0-9a-f]{40}")

BAD_LINK = "Enter a link like https://github.com/owner/repository"


@dataclass(frozen=True)
class Snapshot:
    """A repository at one exact commit."""

    owner: str
    name: str
    commit_sha: str


def parse_repo_url(url: str) -> tuple[str, str]:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urlsplit(url)
    except ValueError:
        raise IngestError(BAD_LINK) from None

    # Comparing the whole netloc also rejects ports and 'github.com@evil.example'.
    if parts.scheme not in ("http", "https") or parts.netloc.lower() not in (
        "github.com",
        "www.github.com",
    ):
        raise IngestError(BAD_LINK)

    segments = parts.path.strip("/").split("/")
    if len(segments) > 2:
        raise IngestError(f"Link to the repository itself, not a page inside it. {BAD_LINK}")
    if len(segments) != 2:
        raise IngestError(BAD_LINK)

    owner, name = segments[0], segments[1].removesuffix(".git")
    if not OWNER.fullmatch(owner) or not NAME.fullmatch(name) or name in (".", ".."):
        raise IngestError(BAD_LINK)
    return owner, name


class GitHub:
    def __init__(self, token: str | None = None, transport: httpx2.BaseTransport | None = None):
        # A token only raises the API limit from 60 to 5,000 requests an hour.
        self._auth = {"Authorization": f"Bearer {token}"} if token else {}
        self._client = httpx2.Client(
            timeout=20,
            follow_redirects=False,
            headers={"User-Agent": "codebase-explainer"},
            transport=transport,
        )

    def __enter__(self) -> "GitHub":
        return self

    def __exit__(self, *exc: object) -> None:
        self._client.close()

    def resolve(self, owner: str, name: str) -> Snapshot:
        """Find the latest commit on the default branch."""
        repo = self._api(f"/repos/{owner}/{name}")
        if repo.get("private"):
            # Possible only if the token can see it. Never expose it to other users.
            raise RepoNotFound("Repository not found, or it is private.")
        # Use GitHub's own spelling, so 'Flask' and 'flask' share one row.
        owner, name = repo["owner"]["login"], repo["name"]
        commits = self._api(f"/repos/{owner}/{name}/commits", params={"per_page": 1})
        sha = commits[0]["sha"] if commits else ""
        if not (OWNER.fullmatch(owner) and NAME.fullmatch(name) and SHA.fullmatch(sha)):
            raise GitHubUnavailable("GitHub sent an unexpected reply. Try again later.")
        return Snapshot(owner, name, sha)

    def download(self, snapshot: Snapshot) -> bytes:
        """Fetch the archive, giving up as soon as it passes the size limit."""
        url = f"{ARCHIVES}/{snapshot.owner}/{snapshot.name}/tar.gz/{snapshot.commit_sha}"
        deadline = time.monotonic() + limits.MAX_DOWNLOAD_SECONDS
        data = bytearray()
        try:
            with self._client.stream("GET", url) as response:
                if response.status_code != 200:
                    raise GitHubUnavailable("GitHub could not provide this repository's files.")
                # Count what arrives: a Content-Length header may be missing or wrong.
                for part in response.iter_raw(64 * 1024):
                    data += part
                    if len(data) > limits.MAX_DOWNLOAD_BYTES:
                        size = limits.MAX_DOWNLOAD_BYTES // limits.MB
                        raise IngestError(f"Repository is too large (limit: {size} MB compressed).")
                    if time.monotonic() > deadline:
                        raise GitHubUnavailable("The download took too long. Try again later.")
        except httpx2.HTTPError as exc:
            raise GitHubUnavailable("Could not reach GitHub. Try again later.") from exc
        return bytes(data)

    def _api(self, path: str, params: dict[str, int] | None = None):
        try:
            response = self._client.get(API + path, params=params, headers=self._auth)
        except httpx2.HTTPError as exc:
            raise GitHubUnavailable("Could not reach GitHub. Try again later.") from exc

        status = response.status_code
        if status == 404:
            raise RepoNotFound("Repository not found, or it is private.")
        if status == 409:
            raise IngestError("This repository is empty.")
        if status in (301, 302, 307, 308):
            raise IngestError("This repository has moved. Open it on GitHub and copy its new link.")
        if status in (403, 429):
            raise GitHubUnavailable("GitHub's request limit was reached. Try again later.")
        if status != 200:
            raise GitHubUnavailable("GitHub is having problems. Try again later.")
        return response.json()
