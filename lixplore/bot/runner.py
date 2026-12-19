"""
Lixplore Telegram bot: answer slash commands with search results, exports and more.

    lixplore-bot run       answer messages until stopped (on your computer)
    lixplore-bot once      answer waiting messages, then exit (GitHub Actions, cron)
    lixplore-bot setup     check the token, register the command menu, say hello
    lixplore-bot check     show the settings
    lixplore-bot service   print how to start the bot automatically
"""

import argparse
import os
import sys
import time
from typing import Dict, Optional

from lixplore.alerts.config import ConfigError, load_dotenv

from . import handlers
from .config import BotConfig, load_config
from .state import Store
from .telegram import Telegram, TelegramError

POLL_SECONDS = 50


def _use_data_paths() -> None:
    """LIXPLORE_ANNOTATIONS_FILE / LIXPLORE_HISTORY_FILE move the bot's annotations and history,
    so a GitHub run can keep them in its state branch. Locally they stay shared with the CLI."""
    ann = os.environ.get("LIXPLORE_ANNOTATIONS_FILE", "").strip()
    if ann:
        import lixplore.utils.annotations as annotations
        os.makedirs(os.path.dirname(os.path.abspath(ann)), exist_ok=True)
        annotations.ANNOTATIONS_FILE = ann
    hist = os.environ.get("LIXPLORE_HISTORY_FILE", "").strip()
    if hist:
        import lixplore.dispatcher as dispatcher
        os.makedirs(os.path.dirname(os.path.abspath(hist)), exist_ok=True)
        dispatcher.HISTORY_FILE = hist


class Bot:
    def __init__(self, cfg: BotConfig, api: Optional[Telegram] = None):
        self.cfg = cfg
        self.api = api or Telegram(cfg.token)
        self.store = Store(cfg.state_dir)
        self.offset: Optional[int] = None

    def handle_update(self, update: Dict) -> None:
        message = update.get("message") or {}
        text = message.get("text")
        if not text or "chat" not in message:
            return
        chat_id = message["chat"]["id"]
        user_id = (message.get("from") or {}).get("id")
        if not self.cfg.allowed:
            # Not set up yet: tell the owner their ID, answer nothing else
            if handlers.split_command(text)[0] in ("start", "myid"):
                self.api.send_message(
                    chat_id, f"Chat ID: <code>{chat_id}</code>\n\nPut it in TELEGRAM_ALLOWED_CHAT_IDS "
                    "(or TELEGRAM_CHAT_ID) and restart the bot. Until then it answers nobody.")
            print(f"[bot] ignored a message from chat {chat_id}: no allowed chats configured")
            return
        if not self.cfg.is_allowed(chat_id, user_id):
            print(f"[bot] ignored a message from chat {chat_id} (not in TELEGRAM_ALLOWED_CHAT_IDS)")
            return
        print(f"[bot] chat {chat_id}: {text[:80]!r}")
        handlers.dispatch(handlers.Context(self.api, self.cfg, self.store, message), text)

    def poll(self, timeout: int) -> int:
        """Fetch and answer one batch. Returns how many updates there were."""
        updates = self.api.get_updates(self.offset, timeout=timeout)
        for update in updates:
            self.offset = update["update_id"] + 1
            # Confirm before answering, so a message that crashes the bot or outlasts
            # a GitHub run is not answered again and again (at most once)
            try:
                self.api.get_updates(self.offset, timeout=0, limit=1)
            except TelegramError:
                pass
            try:
                self.handle_update(update)
            except TelegramError as e:
                print(f"[bot] could not reply: {e}")
        return len(updates)

    def confirm(self) -> None:
        if self.offset is not None:
            try:
                self.api.get_updates(self.offset, timeout=0, limit=1)
            except TelegramError:
                pass


def _explain(e: TelegramError) -> str:
    text = str(e)
    if e.code == 401:
        return "Telegram rejected the token (401). Check TELEGRAM_BOT_TOKEN."
    if e.code == 409 and "webhook" in text.lower():
        return "A webhook is set for this bot. Run `lixplore --bot setup` once to remove it."
    if e.code == 409:
        return ("Another copy of this bot is polling (409): stop the other one; "
                "run it on your computer or on GitHub Actions, not both at once.")
    return text


def cmd_run(bot: Bot) -> int:
    me = bot.api.get_me()
    print(f"Lixplore bot @{me.get('username')} is answering {len(bot.cfg.allowed)} allowed chat(s). "
          "Press Ctrl+C to stop.")
    delay = 5
    while True:
        try:
            bot.poll(POLL_SECONDS)
            delay = 5
        except KeyboardInterrupt:
            bot.confirm()
            print("\nStopped.")
            return 0
        except TelegramError as e:
            print(f"[bot] {_explain(e)}")
            if e.code == 401:
                return 1
            time.sleep(delay)
            delay = min(delay * 2, 60)


def cmd_once(bot: Bot) -> int:
    """Answer what is waiting; with LIXPLORE_BOT_LISTEN_MINUTES, keep answering that long."""
    deadline = time.time() + bot.cfg.listen_minutes * 60
    answered = 0
    try:
        while True:
            remaining = int(deadline - time.time())
            timeout = max(0, min(POLL_SECONDS, remaining))
            n = bot.poll(timeout)
            answered += n
            if n == 0 and remaining <= 0:
                break
    except TelegramError as e:
        print(f"[bot] {_explain(e)}")
        return 1
    finally:
        bot.confirm()
    print(f"[bot] answered {answered} message(s)")
    return 0


def cmd_setup(cfg: BotConfig) -> int:
    api = Telegram(cfg.token)
    try:
        me = api.get_me()
        api.delete_webhook()
        api.set_commands(handlers.menu())
    except TelegramError as e:
        print(_explain(e))
        return 1
    print(f"✅ Bot @{me.get('username')} found; command menu registered ({len(handlers.menu())} commands).")
    if not cfg.allowed:
        print(f"\nNo allowed chat yet. Open https://t.me/{me.get('username')}, send /myid, put the number")
        print("in TELEGRAM_ALLOWED_CHAT_IDS (or TELEGRAM_CHAT_ID), and run setup again.")
        print("Start it now with `lixplore --bot run` to answer /myid.")
        return 0
    failed = 0
    for chat in sorted(cfg.allowed):
        try:
            api.send_message(chat, "✅ Lixplore bot is set up. Send /help for the commands, "
                                   "or try <code>/search aspirin stroke</code>.")
            print(f"Sent a hello to chat {chat}")
        except TelegramError as e:
            failed += 1
            print(f"Could not message chat {chat}: {e} (open the bot and press Start first)")
    return 1 if failed == len(cfg.allowed) else 0


def cmd_check(cfg: BotConfig) -> int:
    from lixplore.ai.config import mask
    print("=" * 60)
    print("Lixplore bot")
    print("=" * 60)
    print(f"Token:           {mask(cfg.token)}")
    print(f"Allowed chats:   {', '.join(sorted(cfg.allowed)) or 'none (the bot answers nobody)'}")
    print(f"Sources:         {', '.join(cfg.sources)}")
    print(f"Results/source:  {cfg.max_results} (page size {cfg.page_size})")
    print(f"Deduplicate:     {'yes' if cfg.dedupe else 'no'}")
    print(f"State folder:    {os.path.abspath(cfg.state_dir)}")
    if cfg.listen_minutes:
        print(f"Listen (once):   {cfg.listen_minutes} min")
    print("=" * 60)
    try:
        me = Telegram(cfg.token).get_me()
        print(f"✅ Token works: @{me.get('username')}")
    except TelegramError as e:
        print(f"❌ {_explain(e)}")
        return 1
    return 0


def cmd_service() -> int:
    folder = os.getcwd()
    python = sys.executable
    print(f"Run the bot from {folder} whenever you log in.\n")
    if os.name == "nt":
        action = f'cmd /c cd /d \\"{folder}\\" && \\"{python}\\" -m lixplore.bot run >> bot.log 2>&1'
        print("Windows: run this once in Command Prompt:\n")
        print(f'  schtasks /Create /TN "Lixplore Bot" /TR "{action}" /SC ONLOGON')
        print('\nRemove later with:  schtasks /Delete /TN "Lixplore Bot"')
        return 0
    print("Linux (systemd): save this as ~/.config/systemd/user/lixplore-bot.service\n")
    print("  [Unit]\n  Description=Lixplore Telegram bot\n  After=network-online.target\n")
    print(f"  [Service]\n  WorkingDirectory={folder}\n  ExecStart={python} -m lixplore.bot run")
    print("  Restart=on-failure\n  RestartSec=30\n")
    print("  [Install]\n  WantedBy=default.target\n")
    print("then: systemctl --user enable --now lixplore-bot")
    print("      loginctl enable-linger $USER   # keep it running after you log out\n")
    print("macOS or any cron: run `crontab -e` and add\n")
    print(f'  @reboot cd "{folder}" && "{python}" -m lixplore.bot run >> bot.log 2>&1')
    print("\nThe computer must be on. To run without it, use GitHub Actions (see the bot guide).")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="lixplore-bot",
        description="Telegram bot: search, export, annotate and use AI on papers from a chat. "
                    "Configured through environment variables or a .env file.")
    parser.add_argument("mode", nargs="?", default="run", choices=["run", "once", "setup", "check", "service"])
    parser.add_argument("--env-file", default=".env", help="Load variables from this file (default: .env)")
    args = parser.parse_args(argv)
    from lixplore.utils.console import configure_stdio
    configure_stdio()

    if args.mode == "service":
        return cmd_service()
    load_dotenv(args.env_file)
    try:
        cfg = load_config()
    except ConfigError as e:
        print(f"Configuration error: {e}")
        return 2
    if args.mode == "check":
        return cmd_check(cfg)
    if args.mode == "setup":
        return cmd_setup(cfg)
    _use_data_paths()
    bot = Bot(cfg)
    return cmd_once(bot) if args.mode == "once" else cmd_run(bot)


if __name__ == "__main__":
    sys.exit(main())
