from __future__ import annotations

import sys

from ._parser import build_parser
from ._parser import main as _main


def main() -> None:
    raise SystemExit(_main(sys.argv[1:]))


if __name__ == "__main__":
    main()

__all__ = ["build_parser", "main"]
