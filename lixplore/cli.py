#!/usr/bin/env python3

import argparse
from . import __version__, commands
from lixplore.utils.cache import cleanup_cache
from lixplore.utils.console import configure_stdio


def main():
    configure_stdio()

    # run cleanup first
    cleanup_cache(days=7)

    parser = argparse.ArgumentParser(
        description="Lixplore Literature CLI Tool",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands.add_commands(parser)
    args = parser.parse_args()

    if hasattr(args, "func"):
        args.func(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()

