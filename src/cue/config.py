"""Settings from environment variables."""

import os
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Config:
    bot_token: str
    owner_chat_id: int
    data_dir: Path
    anthropic_api_key: str | None
    daily_token_cap: int
    tz: ZoneInfo
    morning_time: time


def load() -> Config:
    """Read settings from the environment. Stop with a clear message if one is missing."""
    missing = [k for k in ("TELEGRAM_BOT_TOKEN", "OWNER_CHAT_ID") if not os.environ.get(k)]
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}. See .env.example.")
    tz = ZoneInfo(os.environ.get("TZ_NAME", "America/Chicago"))
    hh, mm = os.environ.get("MORNING_TIME", "08:30").split(":")
    return Config(
        bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
        owner_chat_id=int(os.environ["OWNER_CHAT_ID"]),
        data_dir=Path(os.environ.get("DATA_DIR", "~/cue-data")).expanduser(),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
        daily_token_cap=int(os.environ.get("DAILY_TOKEN_CAP", "50000")),
        tz=tz,
        morning_time=time(int(hh), int(mm), tzinfo=tz),
    )
