class IngestError(Exception):
    """A failure whose message is written for the user and safe to show them."""

    status_code = 422


class RepoNotFound(IngestError):
    status_code = 404


class ServerBusy(IngestError):
    status_code = 429


class GitHubUnavailable(IngestError):
    status_code = 502
