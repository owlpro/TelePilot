from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _csv_ints(value: str | None) -> set[int]:
    if not value:
        return set()
    return {int(part.strip()) for part in value.split(",") if part.strip()}


@dataclass(frozen=True)
class Settings:
    telegram_api_id: int
    telegram_api_hash: str
    approval_bot_token: str
    owner_user_id: int
    whitelist_user_ids: set[int]
    mode: str
    database_path: Path
    session_dir: Path
    ollama_base_url: str
    ollama_model: str
    ollama_timeout_seconds: int
    system_prompt_path: Path | None
    memory_enabled: bool
    memory_turns: int
    max_memory_chars: int
    reply_language: str
    max_reply_chars: int
    log_level: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            telegram_api_id=int(_required("TELEGRAM_API_ID")),
            telegram_api_hash=_required("TELEGRAM_API_HASH"),
            approval_bot_token=_required("APPROVAL_BOT_TOKEN"),
            owner_user_id=int(_required("OWNER_USER_ID")),
            whitelist_user_ids=_csv_ints(os.getenv("WHITELIST_USER_IDS")),
            mode=os.getenv("MODE", "draft_only").strip(),
            database_path=Path(os.getenv("DATABASE_PATH", "data/telepilot.sqlite3")),
            session_dir=Path(os.getenv("SESSION_DIR", "data/sessions")),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
            ollama_model=os.getenv("OLLAMA_MODEL", "llama3.1:8b"),
            ollama_timeout_seconds=int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "45")),
            system_prompt_path=_optional_path(os.getenv("SYSTEM_PROMPT_PATH")),
            memory_enabled=_bool(os.getenv("MEMORY_ENABLED", "true")),
            memory_turns=int(os.getenv("MEMORY_TURNS", "8")),
            max_memory_chars=int(os.getenv("MAX_MEMORY_CHARS", "2000")),
            reply_language=os.getenv("REPLY_LANGUAGE", "fa"),
            max_reply_chars=int(os.getenv("MAX_REPLY_CHARS", "500")),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        )

    @property
    def user_session_path(self) -> str:
        return str(self.session_dir / "user")

    @property
    def bot_session_path(self) -> str:
        return str(self.session_dir / "approval_bot")


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _optional_path(value: str | None) -> Path | None:
    if not value:
        return None
    return Path(value)


def _bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}
