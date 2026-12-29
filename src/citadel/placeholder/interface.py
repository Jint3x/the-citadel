"""Command line in front of the placeholder's core."""

import sys

from citadel.placeholder.core import reply


def main() -> int:
    """Greet the name given on the command line."""
    try:
        print(reply(" ".join(sys.argv[1:])))
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0
