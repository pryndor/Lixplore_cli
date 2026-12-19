"""Show an article in its own terminal window (lixplore -R) on Linux, macOS and Windows.

The article text is written to a file and the window only displays that file,
so nothing from a title or abstract is ever run as a command.
"""

import os
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import textwrap

# Linux terminals and how each runs a command: argv prefix before "bash SCRIPT TEXT"
_LINUX_TERMINALS = (
    ("xfce4-terminal", ["-x"]),
    ("gnome-terminal", ["--"]),
    ("konsole", ["-e"]),
    ("mate-terminal", ["-x"]),
    ("kitty", []),
    ("alacritty", ["-e"]),
    ("wezterm", ["start", "--"]),
    ("foot", []),
    ("x-terminal-emulator", ["-e"]),
    ("xterm", ["-e"]),
)

# Shows the text file, waits for q, then deletes the text file and itself
_SH_SCRIPT = """clear
cat "$1"
echo
echo "Press q to close this window."
while IFS= read -r -s -n 1 key; do
  case "$key" in q|Q) break;; esac
done
rm -f "$1" "$0"
"""


def format_article_for_review(article: dict, article_number: int = None) -> str:
    """Plain-text article record for the review window."""
    width = max(80, min(shutil.get_terminal_size((100, 24)).columns, 120))
    rule, thin = "=" * width, "-" * width
    head = f"ARTICLE #{article_number} - DETAILED REVIEW" if article_number else "ARTICLE DETAILED REVIEW"
    lines = [rule, head.center(width), rule, ""]

    def section(label, body):
        lines.extend([f"{label.upper()}:", thin, *body, ""])

    if article.get("title"):
        section("Title", textwrap.wrap(str(article["title"]), width) or [""])
    authors = article.get("authors")
    if authors:
        section("Authors", [f"  {i}. {a}" for i, a in enumerate(authors, 1)]
                if isinstance(authors, list) else [f"  {authors}"])
    section("Publication Info", [f"  {label}: {article[key]}" for key, label in
                                 (("journal", "Journal"), ("year", "Year"), ("source", "Source"))
                                 if article.get(key)])
    links = []
    if article.get("doi"):
        links += [f"  DOI: {article['doi']}", f"  DOI URL: https://doi.org/{article['doi']}"]
    if article.get("url"):
        links.append(f"  URL: {article['url']}")
    if links:
        section("Links", links)
    if article.get("abstract"):
        section("Abstract", textwrap.wrap(str(article["abstract"]), width - 2))
    lines += [rule, "Press 'q' to close this window...".center(width), rule]
    return "\n".join(lines)


def _temp_file(suffix: str, content: str) -> str:
    fd, path = tempfile.mkstemp(prefix="lixplore_", suffix=suffix)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\r\n" if suffix == ".bat" else "\n") as f:
        f.write(content)
    return path


def _open_window(text: str) -> bool:
    """Show text in a new terminal window. Returns False when no window could be opened."""
    system = platform.system()
    text_path = _temp_file(".txt", text)
    try:
        if system == "Windows":
            bat = _temp_file(".bat", "@echo off\nchcp 65001 >nul\ncls\n"
                                     f'type "{text_path}"\necho.\npause\n'
                                     f'del "{text_path}"\n(goto) 2>nul & del "%~f0"\n')
            subprocess.Popen(["cmd", "/c", bat], creationflags=subprocess.CREATE_NEW_CONSOLE)
            return True

        script = _temp_file(".sh", _SH_SCRIPT)
        if system == "Darwin":
            command = f"bash {shlex.quote(script)} {shlex.quote(text_path)}; exit"
            apple = command.replace("\\", "\\\\").replace('"', '\\"')
            subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script "{apple}"',
                              "-e", 'tell application "Terminal" to activate'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True

        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            for term, prefix in _LINUX_TERMINALS:
                if shutil.which(term):
                    subprocess.Popen([term, *prefix, "bash", script, text_path],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return True
        os.remove(script)
    except OSError:
        pass
    try:
        os.remove(text_path)
    except OSError:
        pass
    return False


def open_article_in_terminal(article: dict, article_number: int = None) -> None:
    """Open an article in a new terminal window, or print it when there is no window to open."""
    text = format_article_for_review(article, article_number)
    if not _open_window(text):
        try:
            print("\n" + text + "\n")
        except UnicodeEncodeError:  # console that cannot show some characters
            enc = sys.stdout.encoding or "ascii"
            print("\n" + text.encode(enc, "replace").decode(enc) + "\n")
