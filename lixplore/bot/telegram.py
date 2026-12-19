"""
Minimal Telegram Bot API client (https://core.telegram.org/bots/api).

Only what the bot needs: long polling, text and file replies, the command menu.
Errors never include the request URL, because it holds the bot token.
"""

import os
import time
from typing import Dict, List, Optional

import requests

API = "https://api.telegram.org/bot{token}/{method}"
MESSAGE_LIMIT = 4096        # characters per message
FILE_LIMIT = 50 * 1024 * 1024  # bots may upload files up to 50 MB


class TelegramError(Exception):
    def __init__(self, message: str, code: int = 0, retry_after: float = 0):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


class Telegram:
    def __init__(self, token: str, session: Optional[requests.Session] = None):
        if not token:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not set")
        self.token = token
        self.http = session or requests.Session()

    def call(self, method: str, files=None, http_timeout: float = 30, **params):
        """Call a Bot API method and return its 'result'. Retries once on a rate limit."""
        data = {k: v for k, v in params.items() if v is not None}
        for attempt in range(2):
            try:
                resp = self.http.post(API.format(token=self.token, method=method),
                                      data=data, files=files, timeout=http_timeout)
            except requests.RequestException as e:
                # str(e) may contain the URL and so the token
                raise TelegramError(f"{method}: network error ({type(e).__name__})") from None
            try:
                body = resp.json()
            except ValueError:
                raise TelegramError(f"{method}: HTTP {resp.status_code}", resp.status_code) from None
            if body.get("ok"):
                return body.get("result")
            retry = float((body.get("parameters") or {}).get("retry_after") or 0)
            if resp.status_code == 429 and retry and attempt == 0:
                time.sleep(min(retry, 30))
                continue
            raise TelegramError(f"{method}: {body.get('description') or resp.status_code}",
                                body.get("error_code") or resp.status_code, retry)
        raise TelegramError(f"{method}: rate limited", 429)

    # ---------------------------------------------------------------- reading

    def get_me(self) -> Dict:
        return self.call("getMe")

    def get_updates(self, offset: Optional[int] = None, timeout: int = 0,
                    limit: Optional[int] = None) -> List[Dict]:
        """Long poll for new messages. Asking with offset=N confirms every update below N."""
        return self.call("getUpdates", http_timeout=timeout + 15, offset=offset, timeout=timeout,
                         limit=limit, allowed_updates='["message"]') or []

    # ---------------------------------------------------------------- writing

    def send_message(self, chat_id, text: str, html: bool = True, reply_to: Optional[int] = None,
                     thread_id: Optional[int] = None) -> None:
        params = {"chat_id": chat_id, "text": text, "disable_web_page_preview": "true",
                  "message_thread_id": thread_id}
        if html:
            params["parse_mode"] = "HTML"
        if reply_to:
            params["reply_to_message_id"] = reply_to
            params["allow_sending_without_reply"] = "true"
        try:
            self.call("sendMessage", **params)
        except TelegramError as e:
            # A formatting slip must not lose the answer: send it again as plain text
            if html and "parse" in str(e).lower():
                import html as html_lib
                import re
                plain = html_lib.unescape(re.sub(r"<[^>]+>", "", text))
                params.pop("parse_mode")
                params["text"] = plain[:MESSAGE_LIMIT]
                self.call("sendMessage", **params)
            else:
                raise

    def send_document(self, chat_id, path: str, caption: str = "",
                      thread_id: Optional[int] = None) -> None:
        size = os.path.getsize(path)
        if size > FILE_LIMIT:
            raise TelegramError(f"{os.path.basename(path)} is {size // (1024 * 1024)} MB; "
                                "Telegram bots can send at most 50 MB")
        with open(path, "rb") as f:
            self.call("sendDocument", http_timeout=120, chat_id=chat_id, caption=caption[:1024] or None,
                      parse_mode="HTML" if caption else None, message_thread_id=thread_id,
                      files={"document": (os.path.basename(path), f)})

    def send_typing(self, chat_id, thread_id: Optional[int] = None) -> None:
        try:
            self.call("sendChatAction", chat_id=chat_id, action="typing", message_thread_id=thread_id)
        except TelegramError:
            pass  # only a courtesy

    def set_commands(self, commands: List[tuple]) -> None:
        import json
        self.call("setMyCommands", commands=json.dumps(
            [{"command": c, "description": d[:256]} for c, d in commands]))

    def delete_webhook(self) -> None:
        """getUpdates does not work while a webhook is set."""
        self.call("deleteWebhook")
