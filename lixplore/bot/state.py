"""
What the bot remembers between messages and between runs: each chat's last
search (for /more, /abstract, /export ...) and the searches added with /subscribe.

Everything lives in one folder (LIXPLORE_BOT_STATE_DIR) so a GitHub run can
restore and save it as a branch, like the alerts history.
"""

import json
import os
import re
from typing import Dict, List, Optional


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)  # an interrupted save cannot leave a half-written file


def _read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


class Store:
    def __init__(self, folder: str):
        self.folder = folder

    # ------------------------------------------------------------ chat sessions

    def _session_path(self, chat_id) -> str:
        safe = re.sub(r"[^0-9A-Za-z_-]", "_", str(chat_id))
        return os.path.join(self.folder, "sessions", f"{safe}.json")

    def session(self, chat_id) -> Dict:
        return _read_json(self._session_path(chat_id), {})

    def save_session(self, chat_id, data: Dict) -> None:
        _write_json(self._session_path(chat_id), data)

    # ------------------------------------------------------------ subscriptions

    @property
    def subscriptions_path(self) -> str:
        return os.path.join(self.folder, "subscriptions.json")

    def subscriptions(self) -> List[Dict]:
        data = _read_json(self.subscriptions_path, [])
        return data if isinstance(data, list) else []

    def add_subscription(self, name: str, query: str, sources: List[str]) -> bool:
        """Returns False when it replaced a subscription of the same name."""
        subs = [s for s in self.subscriptions() if s.get("name", "").lower() != name.lower()]
        replaced = len(subs) != len(self.subscriptions())
        subs.append({"name": name, "query": query, "sources": sources})
        _write_json(self.subscriptions_path, subs)
        return not replaced

    def remove_subscription(self, name: str) -> Optional[Dict]:
        subs = self.subscriptions()
        keep = [s for s in subs if s.get("name", "").lower() != name.lower()]
        if len(keep) == len(subs):
            return None
        _write_json(self.subscriptions_path, keep)
        return next(s for s in subs if s.get("name", "").lower() == name.lower())


def subscriptions_file() -> str:
    """Where alerts look for searches added from the bot."""
    from .config import DEFAULT_STATE_DIR
    folder = os.environ.get("LIXPLORE_BOT_STATE_DIR", "").strip() or DEFAULT_STATE_DIR
    return os.path.join(folder, "subscriptions.json")
