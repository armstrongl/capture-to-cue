"""Settings from environment variables."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    bot_token: str
    owner_chat_id: int
    data_dir: Path


def load() -> Config:
    """Read settings from the environment. Stop with a clear message if one is missing."""
    missing = [k for k in ("TELEGRAM_BOT_TOKEN", "OWNER_CHAT_ID") if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}. See .env.example.")
    return Config(
        bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
        owner_chat_id=int(os.environ["OWNER_CHAT_ID"]),
        data_dir=Path(os.environ.get("DATA_DIR", "~/cue-data")).expanduser(),
    )
