"""GTK4 application bootstrap (opt-in).

This module must not import GTK at module import time unless the GTK extra is
installed and the UI is explicitly launched.
"""


def main() -> int:
    raise SystemExit(
        "GTK4 UI is not implemented yet. Install/enable the opt-in GTK4 UI when available."
    )
