"""Running a prompt: cache, dry run, token tally and JSON parsing shared by the AI features."""

import hashlib
import json
import os
import re
import time
from typing import Any, Optional

from .providers import AIError, Completion, Provider

CACHE_DIR = os.path.join(os.path.expanduser("~"), ".lixplore_cache", "ai")
CACHE_TTL = 30 * 24 * 3600  # answers are reused for 30 days; --ai-no-cache skips it

AI_NOTE = "AI-generated: verify against the articles before use."


class Session:
    """One CLI run's AI calls: provider, options and running token totals."""

    def __init__(self, provider: Provider, dry_run: bool = False, use_cache: bool = True):
        self.provider = provider
        self.dry_run = dry_run
        self.use_cache = use_cache
        self.calls = 0
        self.cached_calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def _cache_path(self, system: str, prompt: str) -> str:
        key = json.dumps([self.provider.name, self.provider.model, system, prompt])
        return os.path.join(CACHE_DIR, hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json")

    def ask(self, system: str, prompt: str, *, max_tokens: int = 16000,
            effort: Optional[str] = None, want_json: bool = False) -> Optional[Completion]:
        """Send one prompt. Returns None in dry-run mode (after printing what would be sent)."""
        if self.dry_run:
            print(f"\n----- AI dry run: would send to {self.provider.label} -----")
            print("[system]\n" + system)
            print("[user]\n" + prompt)
            print("----- end (nothing was sent) -----")
            return None

        path = self._cache_path(system, prompt)
        if self.use_cache:
            try:
                if time.time() - os.path.getmtime(path) < CACHE_TTL:
                    with open(path, encoding="utf-8") as f:
                        data = json.load(f)
                    self.cached_calls += 1
                    return Completion(data["text"], cached=True)
            except (OSError, ValueError, KeyError):
                pass

        result = self.provider.complete(system, prompt, max_tokens=max_tokens, effort=effort,
                                        want_json=want_json)
        self.calls += 1
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"text": result.text, "provider": self.provider.label}, f)
            os.replace(tmp, path)
        except OSError:
            pass
        return result

    def ask_json(self, system: str, prompt: str, **kwargs) -> Any:
        result = self.ask(system, prompt, want_json=True, **kwargs)
        if result is None:
            return None
        return parse_json(result.text)

    def summary(self) -> str:
        if self.dry_run:
            return "AI dry run: nothing was sent."
        parts = [f"AI: {self.provider.label}"]
        if self.calls:
            parts.append(f"{self.calls} request(s), {self.input_tokens:,} input + "
                         f"{self.output_tokens:,} output tokens")
        if self.cached_calls:
            parts.append(f"{self.cached_calls} answer(s) from cache")
        return " | ".join(parts)


def parse_json(text: str) -> Any:
    """Parse a JSON answer, tolerating code fences and text around it."""
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start, end = text.find(open_c), text.rfind(close_c)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    raise AIError("The model did not return valid JSON. Try again, or use a stronger model "
                  "(--ai-model).")
