"""Configuration and single-owner access for the hosted beta."""
import base64
import hashlib
import hmac
import os
from dataclasses import dataclass, field
from time import time
from urllib.parse import urlsplit

from starlette.responses import JSONResponse, RedirectResponse

COOKIE = "__Host-meetingmind"
SESSION_SECONDS = 8 * 60 * 60


def https_origin(name, value):
    address = urlsplit(value)
    if (address.scheme != "https" or not address.hostname or address.username or address.password or
            address.path not in ("", "/") or address.query or address.fragment or
            "*" in address.netloc or any(character.isspace() for character in address.netloc) or
            address.hostname in {"localhost", "127.0.0.1", "::1"}):
        raise RuntimeError(f"{name} must be an HTTPS origin for the deployment.")
    return value.rstrip("/")


@dataclass(frozen=True)
class Deployment:
    production: bool
    origins: set[str]
    hosts: list[str]
    frontend: str = ""
    secret: bytes = field(default=b"", repr=False)

    @classmethod
    def load(cls, run_worker):
        mode = os.getenv("MM_APP_ENV", "development")
        if mode not in {"development", "production"}:
            raise RuntimeError("MM_APP_ENV must be development or production.")
        if mode == "development":
            defaults = "http://localhost:5173,http://127.0.0.1:5173"
            origins = set(os.getenv("MM_ALLOWED_ORIGINS", defaults).split(","))
            origins.update({"http://localhost:8000", "http://127.0.0.1:8000"})
            hosts = ["127.0.0.1", "localhost", "[::1]"]
            if not run_worker:
                hosts.append("testserver")
            return cls(False, {origin.strip() for origin in origins if origin.strip()}, hosts)
        public = https_origin("MM_PUBLIC_ORIGIN", os.getenv("MM_PUBLIC_ORIGIN", ""))
        frontend = https_origin("MM_FRONTEND_ORIGIN", os.getenv("MM_FRONTEND_ORIGIN", "") or public)
        password = os.getenv("MM_WORKSPACE_PASSWORD", "")
        if len(password) < 32 or not password.isascii() or not password.isprintable():
            raise RuntimeError("Configure MM_WORKSPACE_PASSWORD with a random ASCII secret of at least 32 characters.")
        if os.getenv("MM_GENERATION_PRIVATE_DEBUG") == "1":
            raise RuntimeError("Disable private generation debug logs for production.")
        additional_hosts = [part.strip() for part in os.getenv("MM_ALLOWED_HOSTS", "").split(",") if part.strip()]
        if any("*" in host or "/" in host for host in additional_hosts):
            raise RuntimeError("MM_ALLOWED_HOSTS requires exact hostnames.")
        return cls(True, {public, frontend}, [urlsplit(public).hostname, *additional_hosts], frontend,
                   password.encode("ascii"))

    def signature(self, expires):
        return hmac.new(self.secret, f"meetingmind-session-v1:{expires}".encode(), hashlib.sha256).hexdigest()

    def signed_in(self, request):
        expiration, _, signature = request.cookies.get(COOKIE, "").partition(".")
        return (len(expiration) == 10 and expiration.isascii() and expiration.isdecimal() and
                len(signature) == 64 and signature.isascii() and int(expiration) >= int(time()) and
                hmac.compare_digest(signature, self.signature(expiration)))

    def sign_in(self, request):
        scheme, _, encoded = request.headers.get("authorization", "").partition(" ")
        try:
            credentials = base64.b64decode(encoded, validate=True) if scheme.lower() == "basic" else b""
        except ValueError:
            credentials = b""
        if not hmac.compare_digest(credentials, b"meetingmind:" + self.secret):
            return JSONResponse({"detail": "Sign in with the workspace credentials."}, status_code=401,
                                headers={"WWW-Authenticate": 'Basic realm="MeetingMind", charset="UTF-8"',
                                         "Cache-Control": "no-store"})
        expires = str(int(time()) + SESSION_SECONDS)
        response = RedirectResponse(self.frontend + "/", status_code=303, headers={"Cache-Control": "no-store"})
        response.set_cookie(COOKIE, expires + "." + self.signature(expires),
                            max_age=SESSION_SECONDS, secure=True, httponly=True, samesite="lax")
        return response
