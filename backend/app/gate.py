"""Checks every request before FastAPI reads it.

The website's server (Vercel) passes API requests on to this one and adds a secret
SITE_KEY. Requests without it are refused, so nobody can go around the website and
invent the visitor address that some usage limits depend on. Health checks stay open,
because the host calls them directly.

Bodies are cut off at MAX_BODY_BYTES. Otherwise FastAPI would load one of any size into
memory, even for someone who isn't logged in.
"""

import hmac
import ipaddress

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings

MAX_BODY_BYTES = 64 * 1024
OPEN_PATHS = ("/api/health", "/api/health/ready")


class Gate:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["path"] not in OPEN_PATHS and not _came_through_site(Headers(scope=scope)):
            await JSONResponse({"detail": "Please use the website."}, 403)(scope, receive, send)
            return

        size = 0

        async def limited_receive() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY_BYTES:
                raise HTTPException(413, "That request is too large.")
            return message

        await self.app(scope, limited_receive, send)


def _came_through_site(headers: Headers) -> bool:
    key = get_settings().site_key
    if key is None:
        return True  # on your own computer there is no website server in between
    sent = headers.get("x-site-key", "")
    return hmac.compare_digest(sent.encode(), key.get_secret_value().encode())


def visitor_address(request: Request) -> str:
    """Who to count when there is no account yet.

    Vercel replaces X-Forwarded-For with the visitor's address, and later servers add
    theirs to the end. The first one can be trusted only because of the site key.
    """
    address = request.client.host if request.client else ""
    if get_settings().site_key is not None:
        address = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return "unknown"
    if ip.version == 6:
        # One home connection has a whole /64 block, so its addresses count as one.
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)
