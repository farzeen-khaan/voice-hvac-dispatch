"""Deployment wiring that would otherwise only break on the hosting platform."""

import tomllib
from pathlib import Path

from app.db import is_transaction_pooler, normalize_database_url

ROOT = Path(__file__).resolve().parent.parent


def _requirements() -> list[str]:
    lines = (ROOT / "requirements.txt").read_text().splitlines()
    return [ln.split("#")[0].strip() for ln in lines if ln.split("#")[0].strip()]


def test_requirements_txt_mirrors_pyproject_dependencies():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert _requirements() == project["dependencies"]


def test_hosting_urls_are_normalised_for_psycopg3():
    url = "postgresql://u:p@ep-cool-1234-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"
    assert normalize_database_url(url).startswith("postgresql+psycopg://")
    assert normalize_database_url("postgres://u:p@h/d").startswith("postgresql+psycopg://")


def test_pooled_neon_endpoints_are_detected():
    assert is_transaction_pooler(
        "postgresql+psycopg://u:p@ep-x-1-pooler.us-east-2.aws.neon.tech/db"
    )
    assert not is_transaction_pooler("postgresql+psycopg://u:p@ep-x-1.us-east-2.aws.neon.tech/db")
    # a password containing "-pooler" must not count
    assert not is_transaction_pooler("postgresql+psycopg://u:x-pooler@db.example.com/db")
