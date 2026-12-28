"""Access control: requests from public addresses need the key as the first part of the path."""

import ipaddress
import logging
import secrets

from starlette.responses import PlainTextResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger("driveway.access")

# A proxy adds these. The connection then has the proxy's address, which says nothing about the visitor's.
_PROXY_HEADERS = {b"forwarded", b"via", b"x-forwarded-for", b"x-real-ip"}


def is_private_request(scope: Scope) -> bool:
    """Whether the request comes directly from a private address. False if that is not certain."""
    if any(name in _PROXY_HEADERS for name, _ in scope["headers"]):
        return False
    try:
        address = ipaddress.ip_address(scope["client"][0])
    except (TypeError, ValueError):
        return False
    address = getattr(address, "ipv4_mapped", None) or address
    return address.is_private


class PublicKeyMiddleware:
    """Serve everything under /<key>/ to anyone, and without the key only to private addresses.

    An empty key means that public addresses have no access.
    """

    def __init__(self, app: ASGIApp, key: str) -> None:
        self.app = app
        self.key = key

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            first, slash, _ = scope["path"].removeprefix("/").partition("/")
            if self.key and secrets.compare_digest(first.encode(), self.key.encode()):
                if not slash:
                    # The links on the pages are relative, so the home page needs the slash.
                    await RedirectResponse(f"/{self.key}/")(scope, receive, send)
                    return
                scope = {**scope, "root_path": f"/{self.key}"}
            elif not is_private_request(scope):
                # Without the path, because that can hold a key with a typing error.
                logger.warning("Refused a request without the right key from %s", (scope["client"] or ["unknown"])[0])
                await PlainTextResponse("Not Found", status_code=404)(scope, receive, send)
                return
        await self.app(scope, receive, send)
