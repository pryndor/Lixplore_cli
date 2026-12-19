"""Console set-up shared by the lixplore, lixplore-alerts and lixplore-bot commands."""

import sys


def configure_stdio() -> None:
    """Print UTF-8, and never crash on a character the console cannot show.

    Windows writes redirected output (a log file of a scheduled task, a pipe)
    in the ANSI code page, where emoji and many accented names raise
    UnicodeEncodeError.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            try:
                stream.reconfigure(errors="replace")
            except (AttributeError, ValueError, OSError):
                pass  # replaced or closed stream: leave it alone
