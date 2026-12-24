"""Each browser gets a private demo. Visitors are also counted by internet connection for the daily limits."""
import hashlib
import ipaddress
import secrets

from fastapi import HTTPException, Request, Response

from .config import settings

COOKIE = "demo"


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def known(request: Request) -> str | None:
    mark = request.cookies.get(COOKIE) or ""
    return _hash(mark) if len(mark) >= 32 else None


def required(request: Request) -> str:
    demo = known(request)
    if demo is None:
        raise HTTPException(404, "This demo has ended. Reload the page to start a new one.")
    return demo


def new(response: Response) -> str:
    """A private mark for this browser. Only its hash is stored."""
    mark = secrets.token_urlsafe(32)
    response.set_cookie(COOKIE, mark, max_age=24 * 3600, httponly=True, samesite="strict", secure=bool(settings.vercel), path="/api")
    return _hash(mark)


def network(request: Request) -> str:
    """Stands for the visitor's internet connection. The address itself is never stored."""
    address = request.client.host if request.client else ""
    if settings.vercel:
        address = request.headers.get("x-vercel-forwarded-for", "").split(",")[0].strip()  # Vercel fills this in itself
    try:
        ip = ipaddress.ip_address(address)
        if ip.version == 6:  # one home usually has a whole /64 block
            address = str(ipaddress.ip_network(f"{ip}/64", strict=False))
    except ValueError:
        pass
    return _hash(f"{settings.turso_auth_token}|{address}")
