"""
Bot settings from environment variables (or a .env file), with the same names
locally and as GitHub Actions Variables/Secrets.
"""

import os
from dataclasses import dataclass, field
from typing import List, Set

from lixplore.alerts.config import ConfigError, _bool, _env, _int, parse_sources

DEFAULT_STATE_DIR = os.path.join(".lixplore-state", "bot")
MAX_RESULTS_CAP = 100   # per source, so one chat message cannot start a huge job
LISTEN_CAP = 50         # minutes; keeps a GitHub run below its timeout


def _ids(text: str) -> Set[str]:
    return {p.strip() for p in text.replace(";", ",").replace("\n", ",").split(",") if p.strip()}


@dataclass
class BotConfig:
    token: str
    allowed: Set[str] = field(default_factory=set)   # chat or user IDs that may use the bot
    sources: List[str] = field(default_factory=lambda: ["pubmed", "europepmc", "arxiv"])
    max_results: int = 10
    page_size: int = 10
    dedupe: bool = True
    state_dir: str = DEFAULT_STATE_DIR
    listen_minutes: int = 0     # once mode: keep answering this long before exiting

    def is_allowed(self, chat_id, user_id=None) -> bool:
        return str(chat_id) in self.allowed or (user_id is not None and str(user_id) in self.allowed)


def load_config() -> BotConfig:
    token = _env("TELEGRAM_BOT_TOKEN")
    if not token:
        raise ConfigError("TELEGRAM_BOT_TOKEN is not set. Create a bot with @BotFather and "
                          "put its token in .env or a GitHub secret.")
    # Default to the chat the alert digests go to, so one setting serves both
    allowed = _ids(_env("TELEGRAM_ALLOWED_CHAT_IDS")) or _ids(_env("TELEGRAM_CHAT_ID"))
    sources = parse_sources(_env("LIXPLORE_BOT_SOURCES") or _env("LIXPLORE_SOURCES", "pubmed,europepmc,arxiv"),
                            "LIXPLORE_BOT_SOURCES")
    return BotConfig(
        token=token,
        allowed=allowed,
        sources=sources,
        max_results=max(1, min(MAX_RESULTS_CAP, _int("LIXPLORE_BOT_MAX_RESULTS", 10))),
        page_size=max(1, min(25, _int("LIXPLORE_BOT_PAGE_SIZE", 10))),
        dedupe=_bool("LIXPLORE_BOT_DEDUPE", True),
        state_dir=_env("LIXPLORE_BOT_STATE_DIR", DEFAULT_STATE_DIR),
        listen_minutes=max(0, min(LISTEN_CAP, _int("LIXPLORE_BOT_LISTEN_MINUTES", 0))),
    )
