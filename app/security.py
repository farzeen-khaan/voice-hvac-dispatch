"""Shared-secret checks and the production configuration guard.

Secrets are read from the environment on every request rather than at import, so a
rotated secret takes effect on restart and tests can set them per test.
"""

import hmac
import os

from fastapi import Header, HTTPException


def secret_matches(supplied: str | None, expected: str) -> bool:
    """Constant-time comparison, so response timing doesn't leak the secret."""
    return hmac.compare_digest((supplied or "").encode(), expected.encode())


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Protects the REST API. Open when API_KEY is unset (local development only;
    check_production_config refuses to start production without it)."""
    expected = os.getenv("API_KEY")
    if expected and not secret_matches(x_api_key, expected):
        raise HTTPException(401, "missing or invalid X-API-Key header")


def is_production() -> bool:
    return os.getenv("APP_ENV") == "production"


def check_production_config() -> None:
    """Fail at startup, not on the first real call, if production is misconfigured."""
    if not is_production():
        return
    problems = [
        f"{name} is not set" for name in ("API_KEY", "VAPI_WEBHOOK_SECRET") if not os.getenv(name)
    ]
    db_url = os.getenv("DATABASE_URL", "")
    if not db_url or db_url.startswith("sqlite"):
        problems.append("DATABASE_URL must point at Postgres (container disks are wiped on deploy)")
    if problems:
        raise RuntimeError("Refusing to start in production: " + "; ".join(problems))
