#!/usr/bin/env python3
"""
Rich TUI for Lixplore: used when Textual is missing or too old, or with LIXPLORE_TUI=rich.

Screens: Home, Search, Results (table + preview pane), Article, Library (annotations),
Statistics, History, Settings and Help. Keys work on Linux, macOS and Windows; settings are
saved in ~/.lixplore/rich_tui.json and changed in the Settings screen.
"""

from __future__ import annotations

import json
import os
import sys
import textwrap
from dataclasses import asdict, dataclass, field, fields
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional, Set, Tuple

from lixplore.utils.rich_check import RICH_AVAILABLE as _RICH_CHECK

RICH_AVAILABLE = _RICH_CHECK

if RICH_AVAILABLE:
    from rich import box
    from rich.console import Console, Group
    from rich.live import Live
    from rich.panel import Panel
    from rich.prompt import Confirm, IntPrompt, Prompt
    from rich.table import Table
    from rich.text import Text

SETTINGS_FILE = os.path.expanduser("~/.lixplore/rich_tui.json")

SOURCES = ["pubmed", "europepmc", "arxiv", "crossref", "doaj"]
SOURCE_LABELS = {"pubmed": "PubMed", "europepmc": "Europe PMC", "arxiv": "arXiv",
                 "crossref": "Crossref", "doaj": "DOAJ"}
SOURCE_CODES = {"P": "pubmed", "E": "europepmc", "X": "arxiv", "C": "crossref", "J": "doaj"}
EXPORT_FORMATS = [("csv", "CSV"), ("xlsx", "Excel"), ("json", "JSON"), ("bibtex", "BibTeX"),
                  ("ris", "RIS"), ("enw", "EndNote tagged"), ("endnote", "EndNote XML"), ("xml", "XML")]
CITATION_STYLES = ["apa", "mla", "chicago", "ieee"]
SORTS = ["relevant", "newest", "oldest", "journal", "author"]
COLUMNS = ["authors", "year", "journal", "source", "rating"]

# ── themes ──────────────────────────────────────────────────────────────────
# accent: headings and keys · border · cursor: highlighted row · sel: selected rows
THEMES: Dict[str, Dict[str, str]] = {
    "ocean":         {"accent": "cyan", "border": "cyan", "cursor": "bold black on cyan",
                      "sel": "green", "warn": "yellow", "error": "red", "dim": "grey62", "text": "default"},
    "nord":          {"accent": "#88c0d0", "border": "#5e81ac", "cursor": "bold #2e3440 on #88c0d0",
                      "sel": "#a3be8c", "warn": "#ebcb8b", "error": "#bf616a", "dim": "#7b88a1", "text": "#d8dee9"},
    "gruvbox":       {"accent": "#fabd2f", "border": "#d79921", "cursor": "bold #282828 on #fabd2f",
                      "sel": "#b8bb26", "warn": "#fe8019", "error": "#fb4934", "dim": "#928374", "text": "#ebdbb2"},
    "dracula":       {"accent": "#bd93f9", "border": "#6272a4", "cursor": "bold #282a36 on #bd93f9",
                      "sel": "#50fa7b", "warn": "#f1fa8c", "error": "#ff5555", "dim": "#6272a4", "text": "#f8f8f2"},
    "solarized":     {"accent": "#268bd2", "border": "#2aa198", "cursor": "bold #fdf6e3 on #268bd2",
                      "sel": "#859900", "warn": "#b58900", "error": "#dc322f", "dim": "#93a1a1", "text": "default"},
    "high-contrast": {"accent": "bold bright_white", "border": "bright_white", "cursor": "bold black on bright_yellow",
                      "sel": "bold bright_green", "warn": "bold bright_yellow", "error": "bold bright_red",
                      "dim": "white", "text": "bright_white"},
    "mono":          {"accent": "bold", "border": "default", "cursor": "reverse", "sel": "bold",
                      "warn": "bold", "error": "bold", "dim": "dim", "text": "default"},
}

SYMBOLS = {
    "unicode": {"cursor": "▶", "sel": "●", "star": "★", "nostar": "☆", "up": "↑", "down": "↓",
                "dot": "·", "rule": "─", "ok": "✓", "warn": "⚠", "ellipsis": "…"},
    "ascii":   {"cursor": ">", "sel": "*", "star": "*", "nostar": ".", "up": "Up", "down": "Dn",
                "dot": "|", "rule": "-", "ok": "OK", "warn": "!", "ellipsis": "..."},
}


# ── settings ────────────────────────────────────────────────────────────────

@dataclass
class TUISettings:
    theme: str = "ocean"
    symbols: str = "auto"              # auto | unicode | ascii
    page_size: int = 0                 # 0 = fit the terminal
    preview: str = "auto"              # auto (wide terminals) | on | off
    preview_lines: int = 12            # abstract lines in the preview pane
    columns: List[str] = field(default_factory=lambda: ["authors", "year", "source", "rating"])
    sources: List[str] = field(default_factory=lambda: ["pubmed", "europepmc", "arxiv"])
    max_results: int = 20
    dedupe: bool = True
    sort: str = "relevant"
    since_days: int = 0                # 0 = any date; else only papers from the last N days
    confirm_quit: bool = False

    @classmethod
    def load(cls) -> "TUISettings":
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        s = cls()
        known = {f.name for f in fields(cls)}
        for key, value in (data if isinstance(data, dict) else {}).items():
            if key in known and type(value) is type(getattr(s, key)):
                setattr(s, key, value)
        s.validate()
        return s

    def validate(self) -> None:
        d = TUISettings()
        if self.theme not in THEMES:
            self.theme = d.theme
        if self.symbols not in ("auto", "unicode", "ascii"):
            self.symbols = d.symbols
        if self.preview not in ("auto", "on", "off"):
            self.preview = d.preview
        if self.sort not in SORTS:
            self.sort = d.sort
        self.columns = [c for c in self.columns if c in COLUMNS]
        self.sources = [s for s in self.sources if s in SOURCES] or d.sources
        self.page_size = max(0, min(100, self.page_size))
        self.preview_lines = max(0, min(60, self.preview_lines))
        self.max_results = max(1, min(500, self.max_results))
        self.since_days = max(0, min(3650, self.since_days))

    def save(self) -> None:
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)
        os.replace(tmp, SETTINGS_FILE)


# ── keyboard ────────────────────────────────────────────────────────────────

_ESC_SEQUENCES = {
    b"[A": "up", b"[B": "down", b"[C": "right", b"[D": "left",
    b"OA": "up", b"OB": "down", b"OC": "right", b"OD": "left",
    b"[H": "home", b"[F": "end", b"OH": "home", b"OF": "end",
    b"[1~": "home", b"[7~": "home", b"[4~": "end", b"[8~": "end",
    b"[5~": "pgup", b"[6~": "pgdn", b"[3~": "delete", b"[Z": "shift-tab",
}
_WINDOWS_KEYS = {"H": "up", "P": "down", "K": "left", "M": "right", "G": "home", "O": "end",
                 "I": "pgup", "Q": "pgdn", "S": "delete"}
_CONTROL = {"\r": "enter", "\n": "enter", "\x1b": "esc", "\x7f": "backspace", "\x08": "backspace",
            "\t": "tab"}


def read_key() -> str:
    """One key press as a name ('up', 'enter', 'esc', 'pgdn' ...) or the character typed.
    Without a terminal (piped input) a whole line is read and its first character used."""
    if not sys.stdin.isatty():
        line = sys.stdin.readline()
        if not line:
            raise KeyboardInterrupt  # end of input
        line = line.strip()
        return "enter" if not line else (line if line in _ESC_NAMES else line[0])
    if os.name == "nt":
        return _read_key_windows()
    return _read_key_posix()


_ESC_NAMES = set(_ESC_SEQUENCES.values()) | {"enter", "esc"}


def _read_key_windows() -> str:
    import msvcrt
    ch = msvcrt.getwch()
    if ch in ("\x00", "\xe0"):  # arrow and function keys come as two characters
        return _WINDOWS_KEYS.get(msvcrt.getwch(), "")
    if ch == "\x03":
        raise KeyboardInterrupt
    return _CONTROL.get(ch, ch)


def _read_key_posix() -> str:
    import select
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        # os.read, not sys.stdin.read: buffered reads swallow the rest of escape sequences
        ch = os.read(fd, 1)
        if ch == b"\x03":
            raise KeyboardInterrupt
        if ch == b"\x1b":
            seq = b""
            while select.select([fd], [], [], 0.04)[0]:
                seq += os.read(fd, 1)
                # CSI/SS3 sequences end with a byte in @..~ after the introducer
                if seq[:1] not in (b"[", b"O") or (len(seq) > 1 and 0x40 <= seq[-1] <= 0x7E):
                    break
            return _ESC_SEQUENCES.get(seq, "esc")
        if ch[0] >= 0xC0:  # rest of a UTF-8 character
            extra = 3 if ch[0] >= 0xF0 else 2 if ch[0] >= 0xE0 else 1
            ch += os.read(fd, extra)
        text = ch.decode("utf-8", errors="replace")
        return _CONTROL.get(text, text)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


# ── helpers ─────────────────────────────────────────────────────────────────

def _authors(article: Dict, limit: int = 2) -> str:
    names = article.get("authors") or []
    if isinstance(names, str):
        return names
    names = [str(n) for n in names if n]
    return ", ".join(names[:limit]) + (f" +{len(names) - limit}" if len(names) > limit else "")


def _link(article: Dict) -> str:
    if article.get("url"):
        return str(article["url"])
    return f"https://doi.org/{article['doi']}" if article.get("doi") else ""


def _parse_sources(text: str, default: List[str]) -> List[str]:
    text = text.strip()
    if not text:
        return list(default)
    if text.upper() in ("A", "ALL"):
        return list(SOURCES)
    if "," not in text and all(c.upper() in SOURCE_CODES for c in text):
        return list(dict.fromkeys(SOURCE_CODES[c.upper()] for c in text))
    names = [p.strip().lower() for p in text.split(",")]
    return [n for n in names if n in SOURCES] or list(default)


class EnhancedTUI:
    """The Rich TUI. Attributes current_results, cursor, page and selected_articles
    (1-based numbers) and _browse_results() are used by interactive_tui."""

    def __init__(self):
        self.settings = TUISettings.load() if RICH_AVAILABLE else TUISettings()
        self.console = Console() if RICH_AVAILABLE else None
        self.current_results: List[Dict] = []
        self.query = ""
        self.selected_articles: Set[int] = set()
        self.cursor = 0
        self.page = 0
        self.filter_text = ""
        self.status = ""
        self._manager = None
        self._live: Optional["Live"] = None
        self._apply_settings()

    # ── settings-derived state ──
    def _apply_settings(self) -> None:
        s = self.settings
        self.c = THEMES["mono"] if os.environ.get("NO_COLOR") else THEMES[s.theme]
        mode = s.symbols
        if mode == "auto":
            enc = (getattr(self.console, "encoding", "") or "").lower()
            mode = "unicode" if "utf" in enc else "ascii"
        self.sym = SYMBOLS[mode]

    @property
    def manager(self):
        if self._manager is None:
            from lixplore.utils.annotations import AnnotationManager
            self._manager = AnnotationManager()
        return self._manager

    @property
    def PAGE_SIZE(self) -> int:  # noqa: N802 (kept for interactive_tui)
        if self.settings.page_size:
            return self.settings.page_size
        return max(5, self.console.size.height - 9)

    # ── screen plumbing ──
    def _show(self, renderable) -> None:
        if self._live is not None:
            self._live.update(renderable, refresh=True)
        else:
            self.console.clear()
            self.console.print(renderable)

    def _run_screen(self, render: Callable[[], object], handle: Callable[[str], bool]) -> None:
        """Draw render() and pass keys to handle() until it returns False."""
        outer = self._live
        if outer is not None:
            outer.stop()
        try:
            with Live(console=self.console, screen=True, auto_refresh=False, transient=True) as live:
                self._live = live
                while True:
                    live.update(render(), refresh=True)
                    try:
                        key = read_key()
                    except KeyboardInterrupt:
                        break
                    if not handle(key):
                        break
        finally:
            self._live = outer
            if outer is not None:
                outer.start()

    def _prompting(self):
        """Context manager: leave the full screen while asking questions."""
        tui = self

        class _Ctx:
            def __enter__(self):
                if tui._live is not None:
                    tui._live.stop()
                tui.console.clear()

            def __exit__(self, *exc):
                if tui._live is not None:
                    tui._live.start()
                return False
        return _Ctx()

    def _header(self, title: str) -> "Text":
        c, s = self.c, self.sym
        t = Text()
        t.append(" LIXPLORE ", style=c["cursor"])
        t.append(f" {title}", style=f"bold {c['accent']}")
        bits = []
        if self.current_results:
            bits.append(f"{len(self.current_results)} results")
        if self.selected_articles:
            bits.append(f"{len(self.selected_articles)} selected")
        if self.filter_text:
            bits.append(f"filter: {self.filter_text}")
        if bits:
            t.append(f"  {s['dot']} " + f" {s['dot']} ".join(bits), style=c["dim"])
        return t

    def _footer(self, hints: List[Tuple[str, str]]) -> "Text":
        t = Text()
        for key, label in hints:
            t.append(f" {key} ", style=f"bold {self.c['accent']}")
            t.append(f"{label} ", style=self.c["dim"])
        if self.status:
            t.append(f"\n {self.status}", style=self.c["warn"])
        return t

    def _frame(self, title: str, body, hints: List[Tuple[str, str]]):
        return Group(self._header(title), body, self._footer(hints))

    def _panel(self, body, title: str = "", **kw):
        return Panel(body, title=f"[bold {self.c['accent']}]{title}[/]" if title else None,
                     border_style=self.c["border"], box=box.ROUNDED, **kw)

    def _pause(self, message: str = "Press Enter to continue") -> None:
        Prompt.ask(f"\n[{self.c['dim']}]{message}[/]", default="", show_default=False)

    # ── entry points ──
    def launch(self) -> None:
        if not RICH_AVAILABLE:
            launch_enhanced_tui(self.current_results)
            return
        self._home()
        self.console.print(f"[{self.c['dim']}]Bye. Annotations are saved.[/]")

    # ── home ──
    _MENU = [
        ("s", "Search", "Search PubMed, Europe PMC, arXiv, Crossref and DOAJ"),
        ("r", "Results", "Browse the last results: preview, annotate, export, cite"),
        ("l", "Library", "Your annotated papers, with filters"),
        ("t", "Statistics", "Trends, journals and authors of the results; annotation overview"),
        ("h", "History", "Recent searches; run one again"),
        ("c", "Settings", "Theme, columns, preview, page size, default sources ..."),
        ("?", "Help", "Keys and tips"),
        ("q", "Quit", ""),
    ]

    def _home(self) -> None:
        state = {"i": 0}

        def render():
            c, s = self.c, self.sym
            menu = Table.grid(padding=(0, 2))
            menu.add_column(width=3)
            menu.add_column()
            for i, (key, name, _) in enumerate(self._MENU):
                cur = i == state["i"]
                menu.add_row(Text(key, style=f"bold {c['accent']}"),
                             Text(f"{s['cursor'] if cur else ' '} {name}",
                                  style=c["cursor"] if cur else c["text"]))
            desc = self._MENU[state["i"]][2]
            info = Text()
            info.append("Academic literature explorer\n\n", style=f"bold {c['accent']}")
            info.append(desc + "\n\n", style=c["text"])
            st = self.settings
            info.append(f"Sources: {', '.join(SOURCE_LABELS[x] for x in st.sources)}\n", style=c["dim"])
            info.append(f"Results per source: {st.max_results} {s['dot']} sort: {st.sort} {s['dot']} "
                        f"theme: {st.theme}\n", style=c["dim"])
            if self.current_results:
                info.append(f"\nLast search: {self.query} ({len(self.current_results)} results)", style=c["sel"])
            grid = Table.grid(expand=True)
            grid.add_column(ratio=2)
            grid.add_column(ratio=3)
            grid.add_row(self._panel(menu, "Menu", padding=(1, 2)), self._panel(info, "Lixplore", padding=(1, 2)))
            return self._frame("Home", grid, [(f"{s['up']}/{s['down']}", "move"), ("Enter", "open"),
                                              ("s r l t h c ?", "jump"), ("q", "quit")])

        def handle(key):
            self.status = ""
            if key in ("down", "j", "tab"):
                state["i"] = (state["i"] + 1) % len(self._MENU)
                return True
            if key in ("up", "k", "shift-tab"):
                state["i"] = (state["i"] - 1) % len(self._MENU)
                return True
            if key in ("enter", "right"):
                choice = self._MENU[state["i"]][0]
            elif key == "esc":
                choice = "q"
            else:
                choice = key.lower() if len(key) == 1 else ""
            if choice == "q":
                return not self._confirm_quit()
            actions = {"s": self._search, "r": self._browse_results, "l": self._library,
                       "t": self._statistics, "h": self._history, "c": self._settings_screen,
                       "?": self._help}
            if choice in actions:
                state["i"] = [m[0] for m in self._MENU].index(choice)
                actions[choice]()
            return True

        self._run_screen(render, handle)

    def _confirm_quit(self) -> bool:
        if not self.settings.confirm_quit:
            return True
        with self._prompting():
            return Confirm.ask("Quit Lixplore?", default=True)

    # ── search ──
    def _search(self) -> None:
        st = self.settings
        with self._prompting():
            c = self.c
            self.console.print(self._panel(
                Text("Boolean queries work: (cancer OR tumor) AND \"gene therapy\" NOT mice\n"
                     "Sources: letters P E X C J (A = all) or names, e.g. PE or pubmed,arxiv",
                     style=c["dim"]), "Search"))
            query = Prompt.ask(f"[{c['accent']}]Query[/]").strip()
            if not query:
                return
            codes = "".join(k for k, v in SOURCE_CODES.items() if v in st.sources)
            sources = _parse_sources(Prompt.ask(f"[{c['accent']}]Sources[/]", default=codes), st.sources)
            limit = max(1, min(500, IntPrompt.ask(f"[{c['accent']}]Results per source[/]", default=st.max_results)))
            since_days = IntPrompt.ask(f"[{c['accent']}]Only the last N days (0 = any date)[/]", default=st.since_days)
            self._run_search(query, sources, limit, max(0, since_days))
        if self.current_results:
            self._browse_results()

    def _run_search(self, query: str, sources: List[str], limit: int, since_days: int = 0) -> None:
        import importlib
        from lixplore import dispatcher
        c, s = self.c, self.sym
        since = date.today() - timedelta(days=since_days) if since_days else None
        found: List[Dict] = []
        for source in sources:
            with self.console.status(f"Searching {SOURCE_LABELS[source]}{s['ellipsis']}"):
                try:
                    items = importlib.import_module(f"lixplore.sources.{source}").search(query, limit, since=since)
                except Exception as e:  # one failing source must not lose the others
                    self.console.print(f"  [{c['error']}]{s['warn']} {SOURCE_LABELS[source]}: {e}[/]")
                    continue
            self.console.print(f"  [{c['sel']}]{s['ok']}[/] {SOURCE_LABELS[source]}: {len(items)}")
            found.extend(items)
        before = len(found)
        if self.settings.dedupe and len(sources) > 1 and found:
            found = dispatcher.deduplicate_advanced(found, strategy="auto")
        if self.settings.sort != "relevant" and found:
            from lixplore.commands import sort_results
            found = sort_results(found, self.settings.sort)
        try:
            dispatcher.save_results(found, query=query, sources=sources)
            dispatcher.save_to_history(query, sources, len(found))
        except OSError:
            pass
        self.current_results, self.query = found, query
        self.selected_articles.clear()
        self.cursor = self.page = 0
        self.filter_text = ""
        dupes = f", {before - len(found)} duplicates removed" if before > len(found) else ""
        self.status = f"{len(found)} results{dupes}" if found else "Nothing found"
        if not found:
            self._pause("Nothing found. Press Enter")

    # ── results browser ──
    def _visible(self) -> List[int]:
        """Indexes of current_results shown (after the filter)."""
        if not self.filter_text:
            return list(range(len(self.current_results)))
        words = self.filter_text.lower().split()
        out = []
        for i, a in enumerate(self.current_results):
            hay = " ".join(str(a.get(k) or "") for k in ("title", "journal", "year", "source", "abstract")).lower()
            hay += " " + _authors(a, 50).lower()
            if all(w in hay for w in words):
                out.append(i)
        return out

    def _clamp_cursor(self) -> None:
        total = len(self._visible())
        self.cursor = max(0, min(self.cursor, total - 1)) if total else 0
        self.page = self.cursor // self.PAGE_SIZE

    def _show_preview(self) -> bool:
        p = self.settings.preview
        return p == "on" or (p == "auto" and self.console.size.width >= 120)

    def _rating(self, article: Dict) -> int:
        try:
            ann = self.manager.get_annotation_for_article(article)
        except Exception:
            return 0
        return int((ann or {}).get("rating") or 0)

    def _results_table(self, visible: List[int]) -> "Table":
        c, s = self.c, self.sym
        cols = self.settings.columns
        table = Table(box=box.SIMPLE_HEAD, expand=True, show_edge=False, padding=(0, 1),
                      header_style=f"bold {c['accent']}")
        table.add_column("", width=1, no_wrap=True)
        table.add_column("#", width=4, justify="right", style=c["dim"])
        table.add_column("Title", ratio=6, overflow="ellipsis", no_wrap=True)
        widths = {"authors": ("Authors", 2), "journal": ("Journal", 2)}
        for col in cols:
            if col in widths:
                table.add_column(widths[col][0], ratio=widths[col][1], no_wrap=True, overflow="ellipsis")
            elif col == "year":
                table.add_column("Year", width=4, no_wrap=True)
            elif col == "source":
                table.add_column("Source", width=10, no_wrap=True)
            elif col == "rating":
                table.add_column("", width=5, no_wrap=True)
        size = self.PAGE_SIZE
        start = self.page * size
        for pos in range(start, min(start + size, len(visible))):
            idx = visible[pos]
            a = self.current_results[idx]
            num = idx + 1
            is_cur, is_sel = pos == self.cursor, num in self.selected_articles
            cells = [s["cursor"] if is_cur else (s["sel"] if is_sel else ""), str(num),
                     str(a.get("title") or "No title")]
            for col in cols:
                if col == "authors":
                    cells.append(_authors(a))
                elif col == "journal":
                    cells.append(str(a.get("journal") or ""))
                elif col == "year":
                    cells.append(str(a.get("year") or ""))
                elif col == "source":
                    cells.append(SOURCE_LABELS.get(a.get("source", ""), str(a.get("source") or "")))
                elif col == "rating":
                    r = self._rating(a)
                    cells.append(s["star"] * r if r else "")
            style = c["cursor"] if is_cur else (c["sel"] if is_sel else c["text"])
            table.add_row(*cells, style=style)
        return table

    def _preview(self, article: Dict) -> "Panel":
        c, s = self.c, self.sym
        t = Text()
        t.append(str(article.get("title") or "No title") + "\n", style=f"bold {c['text']}")
        meta = f" {s['dot']} ".join(x for x in (str(article.get("journal") or ""), str(article.get("year") or ""),
                                                 SOURCE_LABELS.get(article.get("source", ""), "")) if x)
        t.append(_authors(article, 6) + "\n", style=c["accent"])
        if meta:
            t.append(meta + "\n", style=c["dim"])
        if article.get("doi"):
            t.append(f"DOI {article['doi']}\n", style=c["dim"])
        try:
            ann = self.manager.get_annotation_for_article(article)
        except Exception:
            ann = None
        if ann:
            bits = []
            if ann.get("rating"):
                bits.append(s["star"] * ann["rating"] + s["nostar"] * (5 - ann["rating"]))
            bits.append(ann.get("read_status", "unread"))
            if ann.get("tags"):
                bits.append("#" + " #".join(ann["tags"][:6]))
            t.append("\n" + f" {s['dot']} ".join(bits) + "\n", style=c["warn"])
        abstract = str(article.get("abstract") or "").strip()
        n = self.settings.preview_lines
        if abstract and n:
            width = max(30, self.console.size.width * 2 // 5 - 6)
            lines = textwrap.wrap(abstract, width)
            t.append("\n" + "\n".join(lines[:n]), style=c["text"])
            if len(lines) > n:
                t.append(f"\n{s['ellipsis']} Enter for the full text", style=c["dim"])
        elif not abstract:
            t.append("\nNo abstract.", style=c["dim"])
        return self._panel(t, "Preview")

    _RESULT_HINTS = [("Enter", "read"), ("space", "select"), ("a", "annotate"), ("1-5", "rate"),
                     ("o", "open"), ("e", "export"), ("c", "cite"), ("/", "filter"), ("S", "sort"),
                     ("d", "PDF links"), ("P", "preview"), ("?", "help"), ("q", "back")]

    def _browse_results(self) -> None:
        if not RICH_AVAILABLE:
            return
        if not self.current_results:
            self.status = "No results yet: search first"
            return
        self._clamp_cursor()

        def render():
            visible = self._visible()
            self._clamp_cursor()
            size = self.PAGE_SIZE
            pages = max(1, (len(visible) + size - 1) // size)
            title = f"Results {self.sym['dot']} {self.query} {self.sym['dot']} page {self.page + 1}/{pages}"
            if not visible:
                body = self._panel(Text("No result matches the filter. Press / to change it.",
                                        style=self.c["warn"]), "Results")
            elif self._show_preview():
                grid = Table.grid(expand=True)
                grid.add_column(ratio=3)
                grid.add_column(ratio=2)
                grid.add_row(self._panel(self._results_table(visible)),
                             self._preview(self.current_results[visible[self.cursor]]))
                body = grid
            else:
                body = self._panel(self._results_table(visible))
            return self._frame(title, body, self._RESULT_HINTS)

        def handle(key):
            self.status = ""
            visible = self._visible()
            total = len(visible)
            size = self.PAGE_SIZE
            cur = self.current_results[visible[self.cursor]] if visible else None
            num = visible[self.cursor] + 1 if visible else 0
            if key in ("q", "esc", "b", "left"):
                if key == "esc" and self.filter_text:
                    self.filter_text = ""
                    return True
                return False
            if key in ("down", "j"):
                self.cursor = min(total - 1, self.cursor + 1)
            elif key in ("up", "k"):
                self.cursor = max(0, self.cursor - 1)
            elif key in ("pgdn", "n"):
                self.cursor = min(total - 1, self.cursor + size)
            elif key in ("pgup", "p"):
                self.cursor = max(0, self.cursor - size)
            elif key in ("home", "g"):
                self.cursor = 0
            elif key in ("end", "G"):
                self.cursor = max(0, total - 1)
            elif cur is None:
                if key == "/":
                    self._ask_filter()
                return True
            elif key in ("enter", "v", "right"):
                self._article(num)
            elif key == " ":
                self.selected_articles ^= {num}
                self.cursor = min(total - 1, self.cursor + 1)
            elif key == "*":
                shown = {i + 1 for i in visible}
                if shown <= self.selected_articles:
                    self.selected_articles -= shown
                else:
                    self.selected_articles |= shown
            elif key == "x":
                self.selected_articles.clear()
            elif key in "12345" and len(key) == 1:
                self.manager.annotate(cur, rating=int(key))
                self.status = f"Rated #{num}: {self.sym['star'] * int(key)}"
            elif key == "a":
                self._annotate(cur, num)
            elif key == "o":
                self._open(cur)
            elif key == "e":
                self._export()
            elif key == "c":
                self._cite()
            elif key == "d":
                self._pdf_links()
            elif key == "/":
                self._ask_filter()
            elif key == "S":
                self.settings.sort = SORTS[(SORTS.index(self.settings.sort) + 1) % len(SORTS)]
                from lixplore.commands import sort_results
                self.current_results = sort_results(self.current_results, self.settings.sort) \
                    if self.settings.sort != "relevant" else self.current_results
                self.selected_articles.clear()
                self.status = f"Sorted: {self.settings.sort} (selection cleared)"
            elif key == "P":
                order = ["auto", "on", "off"]
                self.settings.preview = order[(order.index(self.settings.preview) + 1) % 3]
                self.status = f"Preview: {self.settings.preview}"
            elif key == "?":
                self._help()
            self._clamp_cursor()
            return True

        self._run_screen(render, handle)

    def _ask_filter(self) -> None:
        with self._prompting():
            self.filter_text = Prompt.ask(f"[{self.c['accent']}]Show results containing (empty = all)[/]",
                                          default=self.filter_text).strip()
        self.cursor = 0

    def _open(self, article: Dict) -> None:
        url = _link(article)
        if not url:
            self.status = "This result has no link"
            return
        import webbrowser
        try:
            opened = webbrowser.open(url)
        except Exception:
            opened = False
        self.status = f"Opened {url}" if opened else f"Could not open a browser: {url}"

    def _targets(self) -> List[Dict]:
        if self.selected_articles:
            return [self.current_results[n - 1] for n in sorted(self.selected_articles)
                    if n <= len(self.current_results)]
        return [self.current_results[i] for i in self._visible()]

    def _export(self) -> None:
        from lixplore.utils.export import export_results
        targets = self._targets()
        what = f"{len(targets)} {'selected' if self.selected_articles else 'shown'} result(s)"
        with self._prompting():
            for i, (_, label) in enumerate(EXPORT_FORMATS, 1):
                self.console.print(f"  [{self.c['accent']}]{i}[/] {label}")
            choice = Prompt.ask(f"Export {what} as (numbers, e.g. 1,4)", default="1")
            formats = []
            for part in choice.replace(" ", ",").split(","):
                if part.isdigit() and 1 <= int(part) <= len(EXPORT_FORMATS):
                    formats.append(EXPORT_FORMATS[int(part) - 1][0])
            paths = [p for p in (export_results(targets, f) for f in formats) if p]
            self.status = ("Saved: " + ", ".join(paths)) if paths else "Nothing exported"

    def _cite(self) -> None:
        from lixplore.utils.export import export_to_citations
        targets = self._targets()
        with self._prompting():
            style = Prompt.ask("Citation style", choices=CITATION_STYLES, default="apa")
            from lixplore.utils.citations import format_citations
            for line in format_citations(targets[:10], style):
                self.console.print(Text(line))
            if len(targets) > 10:
                self.console.print(f"[{self.c['dim']}]... and {len(targets) - 10} more in the file[/]")
            path = export_to_citations(targets, style)
            self.status = f"Citations saved: {path}" if path else ""
            self._pause()

    def _pdf_links(self) -> None:
        from lixplore.utils.pdf_downloader import get_pdf_links_batch
        targets = self._targets()[:30]
        with self._prompting():
            with self.console.status(f"Looking for free PDFs of {len(targets)} result(s){self.sym['ellipsis']}"):
                links = get_pdf_links_batch(targets)
            for i, a in enumerate(targets):
                if i in links:
                    self.console.print(f"[{self.c['sel']}]{self.sym['ok']}[/] {str(a.get('title') or '')[:70]}\n"
                                       f"   [link={links[i]}]{links[i]}[/link]")
            self.console.print(f"\n{len(links)} of {len(targets)} have a free PDF.")
            self._pause()

    # ── article view ──
    def _article(self, number: int) -> None:
        article = self.current_results[number - 1]
        state = {"top": 0}

        def lines() -> List["Text"]:
            c, s = self.c, self.sym
            width = max(40, self.console.size.width - 6)
            out = [Text(line, style=f"bold {c['text']}") for line in
                   textwrap.wrap(str(article.get("title") or "No title"), width)]
            out.append(Text(s["rule"] * min(width, 80), style=c["dim"]))
            for label, key in (("Authors", "authors"), ("Journal", "journal"), ("Year", "year"),
                               ("Source", "source"), ("DOI", "doi"), ("URL", "url")):
                value = article.get(key)
                if not value:
                    continue
                value = ", ".join(value) if isinstance(value, list) else str(value)
                for j, piece in enumerate(textwrap.wrap(value, width - 10) or [""]):
                    row = Text(f"{label if j == 0 else '':<9} ", style=f"bold {c['accent']}")
                    row.append(piece, style=c["text"])
                    out.append(row)
            try:
                ann = self.manager.get_annotation_for_article(article)
            except Exception:
                ann = None
            if ann:
                out.append(Text(""))
                if ann.get("rating"):
                    out.append(Text(f"Rating    {s['star'] * ann['rating']}{s['nostar'] * (5 - ann['rating'])}",
                                    style=c["warn"]))
                out.append(Text(f"Status    {ann.get('read_status', 'unread')}  {s['dot']}  "
                                f"priority {ann.get('priority', 'medium')}", style=c["warn"]))
                if ann.get("tags"):
                    out.append(Text("Tags      " + ", ".join(ann["tags"]), style=c["sel"]))
                for note in ann.get("comments", []):
                    for j, piece in enumerate(textwrap.wrap(str(note.get("text", "")), width - 12)):
                        out.append(Text(("Note      " if j == 0 else " " * 10) + piece, style=c["text"]))
            out.append(Text(""))
            abstract = str(article.get("abstract") or "").strip()
            out.append(Text("Abstract", style=f"bold {c['accent']}"))
            for para in (abstract or "No abstract available.").split("\n"):
                out += [Text(piece, style=c["text"]) for piece in textwrap.wrap(para, width) or [""]]
            return out

        def render():
            body = lines()
            height = max(5, self.console.size.height - 6)
            state["top"] = max(0, min(state["top"], len(body) - height))
            shown = Text("\n").join(body[state["top"]:state["top"] + height])
            more = f" {self.sym['dot']} {state['top'] + 1}-{min(len(body), state['top'] + height)}/{len(body)}"
            return self._frame(f"Article #{number}{more}", self._panel(shown),
                               [(f"{self.sym['up']}/{self.sym['down']}", "scroll"), ("a", "annotate"),
                                ("1-5", "rate"), ("o", "open"), ("space", "select"), ("q", "back")])

        def handle(key):
            self.status = ""
            height = max(5, self.console.size.height - 6)
            if key in ("q", "esc", "b", "left", "enter"):
                return False
            if key in ("down", "j"):
                state["top"] += 1
            elif key in ("up", "k"):
                state["top"] = max(0, state["top"] - 1)
            elif key == "pgdn":
                state["top"] += height
            elif key == "pgup":
                state["top"] = max(0, state["top"] - height)
            elif key in ("home", "g"):
                state["top"] = 0
            elif key == "a":
                self._annotate(article, number)
            elif len(key) == 1 and key in "12345":
                self.manager.annotate(article, rating=int(key))
                self.status = f"Rated {self.sym['star'] * int(key)}"
            elif key == "o":
                self._open(article)
            elif key == " ":
                self.selected_articles ^= {number}
                self.status = "Selected" if number in self.selected_articles else "Unselected"
            return True

        self._run_screen(render, handle)

    def _annotate(self, article: Dict, number: int) -> None:
        c = self.c
        with self._prompting():
            existing = self.manager.get_annotation_for_article(article) or {}
            self.console.print(self._panel(Text(str(article.get("title") or "")[:200], style=c["text"]),
                                           f"Annotate #{number}"))
            self.console.print(f"[{c['dim']}]Enter keeps the current value.[/]")
            rating = IntPrompt.ask("Rating 1-5 (0 = none)", default=int(existing.get("rating") or 0))
            tags = Prompt.ask("Add tags (comma-separated)", default="")
            note = Prompt.ask("Add a note", default="")
            status = Prompt.ask("Read status", choices=["unread", "reading", "read"],
                                default=existing.get("read_status", "unread"))
            priority = Prompt.ask("Priority", choices=["low", "medium", "high"],
                                  default=existing.get("priority", "medium"))
            self.manager.annotate(article, rating=rating if 1 <= rating <= 5 else None,
                                  tags=[t.strip() for t in tags.split(",") if t.strip()] or None,
                                  comment=note.strip() or None, read_status=status, priority=priority)
            self.status = f"Annotation saved for #{number}"

    # ── library ──
    def _library(self) -> None:
        state = {"filters": {}, "query": "", "i": 0, "items": []}

        def load():
            if state["query"]:
                state["items"] = self.manager.search_annotations(state["query"])
            else:
                state["items"] = self.manager.list_all(state["filters"] or None)

        load()

        def render():
            c, s = self.c, self.sym
            items = state["items"]
            table = Table(box=box.SIMPLE_HEAD, expand=True, show_edge=False, header_style=f"bold {c['accent']}")
            table.add_column("", width=1)
            table.add_column("Rating", width=6)
            table.add_column("Title", ratio=5, no_wrap=True, overflow="ellipsis")
            table.add_column("Status", width=8)
            table.add_column("Tags", ratio=2, no_wrap=True, overflow="ellipsis")
            size = max(5, self.console.size.height - 9)
            state["i"] = max(0, min(state["i"], len(items) - 1))
            start = (state["i"] // size) * size
            for pos in range(start, min(start + size, len(items))):
                ann = items[pos].get("annotation", {})
                info = ann.get("article_info", {})
                cur = pos == state["i"]
                table.add_row(s["cursor"] if cur else "", s["star"] * int(ann.get("rating") or 0),
                              str(info.get("title") or "No title"), ann.get("read_status", ""),
                              ", ".join(ann.get("tags", [])), style=c["cursor"] if cur else c["text"])
            desc = state["query"] and f"search: {state['query']}" or \
                ", ".join(f"{k}={v}" for k, v in state["filters"].items()) or "all"
            body = self._panel(table if items else Text("No annotated papers match.", style=c["warn"]),
                               f"Library ({len(items)}) {s['dot']} {desc}")
            return self._frame("Library", body, [("Enter", "details"), ("f", "filter"), ("/", "search"),
                                                 ("x", "clear"), ("e", "export"), ("o", "open"), ("q", "back")])

        def handle(key):
            self.status = ""
            items = state["items"]
            if key in ("q", "esc", "b", "left"):
                return False
            if key in ("down", "j"):
                state["i"] += 1
            elif key in ("up", "k"):
                state["i"] = max(0, state["i"] - 1)
            elif key in ("pgdn", "n"):
                state["i"] += 10
            elif key in ("pgup", "p"):
                state["i"] = max(0, state["i"] - 10)
            elif key == "f":
                with self._prompting():
                    self.console.print(f"[{self.c['dim']}]Keys: min_rating, max_rating, read_status, priority, tag; "
                                       "e.g. min_rating=4,tag=methods[/]")
                    raw = Prompt.ask("Filters", default="")
                state["filters"], state["query"] = {}, ""
                for part in raw.split(","):
                    if "=" in part:
                        k, v = (x.strip() for x in part.split("=", 1))
                        if k in ("min_rating", "max_rating") and v.isdigit():
                            state["filters"][k] = int(v)
                        elif k in ("read_status", "priority"):
                            state["filters"][k] = v
                        elif k == "tag":
                            state["filters"]["tags"] = [v]
                load()
            elif key == "/":
                with self._prompting():
                    state["query"] = Prompt.ask("Search titles, notes and tags", default="").strip()
                load()
            elif key == "x":
                state["filters"], state["query"] = {}, ""
                load()
            elif key == "e":
                with self._prompting():
                    fmt = Prompt.ask("Export all annotations as", choices=["markdown", "json", "csv"],
                                     default="markdown")
                    self.status = f"Saved: {self.manager.export_annotations(fmt)}"
            elif items and key in ("enter", "o"):
                info = items[state["i"]]["annotation"].get("article_info", {})
                if key == "o":
                    self._open(info)
                else:
                    self.current_results = self.current_results or []
                    self._annotation_detail(items[state["i"]]["annotation"])
            return True

        self._run_screen(render, handle)

    def _annotation_detail(self, ann: Dict) -> None:
        info = ann.get("article_info", {})
        with self._prompting():
            c, s = self.c, self.sym
            t = Text()
            t.append(str(info.get("title") or "") + "\n", style=f"bold {c['text']}")
            t.append(_authors(info, 8) + "\n", style=c["accent"])
            t.append(f" {s['dot']} ".join(str(x) for x in (info.get("journal"), info.get("year")) if x) + "\n",
                     style=c["dim"])
            if info.get("doi"):
                t.append(f"DOI {info['doi']}\n", style=c["dim"])
            if ann.get("rating"):
                t.append(f"\n{s['star'] * ann['rating']}{s['nostar'] * (5 - ann['rating'])}\n", style=c["warn"])
            t.append(f"{ann.get('read_status', 'unread')} {s['dot']} priority {ann.get('priority', 'medium')}\n",
                     style=c["warn"])
            if ann.get("tags"):
                t.append("Tags: " + ", ".join(ann["tags"]) + "\n", style=c["sel"])
            for note in ann.get("comments", []):
                t.append(f"\n{str(note.get('timestamp', ''))[:10]}  {note.get('text', '')}", style=c["text"])
            self.console.print(self._panel(t, "Annotation"))
            self._pause()

    # ── statistics ──
    def _statistics(self) -> None:
        with self._prompting():
            if self.current_results:
                from lixplore.utils.statistics import generate_statistics_report
                self.console.print(self._panel(Text(generate_statistics_report(self.current_results, top_n=10)),
                                               f"Results: {self.query}"))
            stats = self.manager.get_statistics()
            c = self.c
            t = Text()
            t.append(f"Annotated papers: {stats['total']}\n", style=f"bold {c['text']}")
            for key, label in (("by_rating", "Ratings"), ("by_status", "Status"), ("by_priority", "Priority")):
                if stats.get(key):
                    t.append(f"{label}: ", style=f"bold {c['accent']}")
                    t.append(", ".join(f"{k}: {v}" for k, v in sorted(stats[key].items(), key=str)) + "\n")
            t.append(f"Notes: {stats['total_comments']} on {stats['with_comments']} papers {self.sym['dot']} "
                     f"tags: {stats['total_tags']}\n")
            if stats.get("unique_tags"):
                t.append(", ".join(stats["unique_tags"][:30]), style=c["sel"])
            self.console.print(self._panel(t, "Library"))
            self._pause()

    # ── history ──
    def _history(self) -> None:
        from lixplore.dispatcher import HISTORY_FILE
        try:
            with open(HISTORY_FILE, encoding="utf-8") as f:
                history = json.load(f)[:20]
        except (OSError, ValueError):
            history = []
        with self._prompting():
            if not history:
                self.console.print("No searches yet.")
                self._pause()
                return
            table = Table(box=box.SIMPLE_HEAD, expand=True, header_style=f"bold {self.c['accent']}")
            for col in ("#", "Query", "Sources", "Results", "When"):
                table.add_column(col, no_wrap=col != "Query")
            for i, h in enumerate(history, 1):
                table.add_row(str(i), str(h.get("query") or ""), ", ".join(h.get("sources") or []),
                              str(h.get("result_count", "")), str(h.get("timestamp", ""))[:16].replace("T", " "))
            self.console.print(self._panel(table, "History"))
            pick = IntPrompt.ask("Run again (number, 0 = back)", default=0)
            if 1 <= pick <= len(history):
                h = history[pick - 1]
                sources = [s for s in (h.get("sources") or []) if s in SOURCES] or self.settings.sources
                self._run_search(str(h.get("query") or ""), sources, self.settings.max_results,
                                 self.settings.since_days)
        if self.current_results and history:
            self._browse_results()

    # ── settings ──
    def _setting_rows(self) -> List[Tuple[str, str, str]]:
        st = self.settings
        return [
            ("theme", "Theme", st.theme),
            ("symbols", "Symbols", st.symbols),
            ("page_size", "Rows per page", str(st.page_size or "fit terminal")),
            ("preview", "Preview pane", st.preview),
            ("preview_lines", "Abstract lines in preview", str(st.preview_lines)),
            ("columns", "Columns", ", ".join(st.columns) or "title only"),
            ("sources", "Default sources", ", ".join(SOURCE_LABELS[x] for x in st.sources)),
            ("max_results", "Results per source", str(st.max_results)),
            ("dedupe", "Remove duplicates", "yes" if st.dedupe else "no"),
            ("sort", "Sort", st.sort),
            ("since_days", "Only the last N days", str(st.since_days or "any date")),
            ("confirm_quit", "Ask before quitting", "yes" if st.confirm_quit else "no"),
        ]

    def _change_setting(self, name: str, step: int) -> None:
        st = self.settings
        cycles = {"theme": list(THEMES), "symbols": ["auto", "unicode", "ascii"],
                  "preview": ["auto", "on", "off"], "sort": SORTS}
        if name in cycles:
            options = cycles[name]
            setattr(st, name, options[(options.index(getattr(st, name)) + step) % len(options)])
        elif name in ("dedupe", "confirm_quit"):
            setattr(st, name, not getattr(st, name))
        elif name in ("page_size", "preview_lines", "max_results", "since_days"):
            with self._prompting():
                hint = {"page_size": " (0 = fit the terminal)", "since_days": " (0 = any date)"}.get(name, "")
                setattr(st, name, IntPrompt.ask(f"{name.replace('_', ' ').capitalize()}{hint}",
                                                default=getattr(st, name)))
        elif name == "columns":
            with self._prompting():
                raw = Prompt.ask(f"Columns after the title, in order ({', '.join(COLUMNS)})",
                                 default=",".join(st.columns))
                st.columns = [c.strip() for c in raw.split(",") if c.strip() in COLUMNS]
        elif name == "sources":
            with self._prompting():
                codes = "".join(k for k, v in SOURCE_CODES.items() if v in st.sources)
                st.sources = _parse_sources(Prompt.ask("Default sources (letters P E X C J, or A)",
                                                       default=codes), st.sources)
        st.validate()
        self._apply_settings()

    def _settings_screen(self) -> None:
        state = {"i": 0, "dirty": False}

        def render():
            c, s = self.c, self.sym
            table = Table(box=box.SIMPLE_HEAD, expand=True, show_edge=False, header_style=f"bold {c['accent']}")
            table.add_column("", width=1)
            table.add_column("Setting", ratio=2)
            table.add_column("Value", ratio=3)
            for i, (_, label, value) in enumerate(self._setting_rows()):
                cur = i == state["i"]
                table.add_row(s["cursor"] if cur else "", label, value, style=c["cursor"] if cur else c["text"])
            sample = Text()
            for name in ("accent", "sel", "warn", "error", "dim"):
                sample.append(f" {name} ", style=c[name])
            note = Text(f"\nSaved in {SETTINGS_FILE}" + ("  (unsaved changes)" if state["dirty"] else ""),
                        style=c["warn"] if state["dirty"] else c["dim"])
            return self._frame("Settings", Group(self._panel(table, "Settings"), sample, note),
                               [(f"{s['up']}/{s['down']}", "move"), ("Enter/→", "change"), ("←", "back one"),
                                ("w", "save"), ("r", "reset"), ("q", "back")])

        def handle(key):
            rows = self._setting_rows()
            if key in ("q", "esc"):
                if state["dirty"]:
                    with self._prompting():
                        if Confirm.ask("Save the changes?", default=True):
                            self.settings.save()
                return False
            if key in ("down", "j"):
                state["i"] = (state["i"] + 1) % len(rows)
            elif key in ("up", "k"):
                state["i"] = (state["i"] - 1) % len(rows)
            elif key in ("enter", "right", "l", " ", "left", "h"):
                self._change_setting(rows[state["i"]][0], -1 if key in ("left", "h") else 1)
                state["dirty"] = True
            elif key == "w":
                self.settings.save()
                state["dirty"] = False
                self.status = "Settings saved"
            elif key == "r":
                self.settings = TUISettings()
                self._apply_settings()
                state["dirty"] = True
            return True

        self._run_screen(render, handle)

    # ── help ──
    def _help(self) -> None:
        c, s = self.c, self.sym
        rows = [
            ("Everywhere", ""), (f"{s['up']} {s['down']} j k", "move"), ("PgUp PgDn n p", "page"),
            ("Home End g G", "first / last"), ("Enter", "open"), ("q Esc", "back"), ("?", "this help"),
            ("Results", ""), ("space", "select / unselect"), ("*", "select all shown"), ("x", "clear selection"),
            ("1-5", "rate"), ("a", "annotate: rating, tags, note, status, priority"),
            ("o", "open in the browser"), ("e", "export the selected (or shown) results: 8 formats"),
            ("c", "citations: APA, MLA, Chicago, IEEE"), ("d", "free PDF links"),
            ("/", "filter by words (Esc clears)"), ("S", "next sort order"), ("P", "preview pane auto/on/off"),
            ("Library", ""), ("f", "filter: min_rating=4,tag=x"), ("/", "search notes"),
            ("e", "export annotations"),
            ("Settings", ""), ("Enter / ←", "change a value"), ("w", "save"), ("r", "reset to defaults"),
        ]
        def keys_table(part):
            table = Table.grid(padding=(0, 2))
            table.add_column(style=f"bold {c['accent']}", no_wrap=True)
            table.add_column(style=c["text"])
            for k, v in part:
                table.add_row(Text(k, style=f"bold {c['warn']}") if not v else k, v)
            return table

        split = [r[0] for r in rows].index("Library")
        tips = Text("\nLIXPLORE_TUI=rich uses this interface even when Textual is installed.\n"
                    "NO_COLOR=1 turns colours off.\nProblems? lixplore --check-tui", style=c["dim"])
        grid = Table.grid(expand=True, padding=(0, 3))
        grid.add_column(ratio=1)
        grid.add_column(ratio=1)
        grid.add_row(keys_table(rows[:split]), Group(keys_table(rows[split:]), tips))

        def render():
            return self._frame("Help", self._panel(grid, "Keys"), [("any key", "back")])

        self._run_screen(render, lambda key: False)


# ── public API ───────────────────────────────────────────────────────────────

def launch_enhanced_tui(results=None, query: str = ""):
    """Open the Rich TUI; with results, start in the results browser."""
    if not RICH_AVAILABLE:
        if not results:
            print("The TUI needs Rich or Textual:  pipx install --force \"lixplore-cli[tui]\"  "
                  "(or pip install \"lixplore-cli[tui]\")")
            print("Run 'lixplore --check-tui' for details. Searching works without it: lixplore -P -q \"topic\"")
            return
        from lixplore.utils.interactive_tui import launch_simple_tui
        launch_simple_tui(results)
        return
    tui = EnhancedTUI()
    if results:
        tui.current_results, tui.query = list(results), query
        tui._browse_results()
    tui.launch()


if __name__ == "__main__":
    launch_enhanced_tui()
