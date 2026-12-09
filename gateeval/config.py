"""Configuration loaded by python-dotenv; environment overrides local .env."""

import os
from pathlib import Path

from dotenv import load_dotenv


def load_env(path: Path = Path(".env")) -> None:
    load_dotenv(dotenv_path=path, override=False, encoding="utf-8-sig")


def require_openai_key() -> None:
    load_env()
    if not os.environ.get("OPENAI_API_KEY"):
        raise ValueError("Set a fresh OPENAI_API_KEY in local .env before running the agent or LLM judges.")


def database_path() -> Path:
    return Path(os.environ.get("GATEEVAL_DB", "artifacts/gateeval.sqlite3"))
