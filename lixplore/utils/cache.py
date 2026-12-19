"""File cache in ~/.lixplore_cache/, pruned of old entries at each start."""

import os
import time

CACHE_DIR = os.path.expanduser("~/.lixplore_cache")


def cleanup_cache(days=7):
    """Delete top-level cache files older than `days` (subfolders such as ai/ keep their own rules)."""
    cutoff = time.time() - days * 86400
    try:
        entries = list(os.scandir(CACHE_DIR))
    except OSError:  # no cache yet
        return
    for entry in entries:
        try:
            if entry.is_file() and entry.stat().st_mtime < cutoff:
                os.remove(entry.path)
        except OSError:  # in use (Windows) or already gone: try again next start
            pass
