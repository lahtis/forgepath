"""
Central metadata for coding_agent.

This module is the single source of truth for the application's
version, name, author, license, and other identifying information.
"""

from __future__ import annotations

from typing import Any


__all__ = [
    "__version__",
    "__version_info__",
    "__release_date__",
    "__status__",
    "APP_ID",
    "APP_NAME",
    "APP_SLUG",
    "APP_TAGLINE",
    "APP_SUMMARY",
    "AUTHOR_NAME",
    "AUTHOR_EMAIL",
    "COPYRIGHT",
    "COPYRIGHT_YEAR",
    "LICENSE_NAME",
    "LICENSE_SPDX",
    "LICENSE_URL",
    "HOMEPAGE_URL",
    "REPOSITORY_URL",
    "ISSUES_URL",
    "CHANGELOG_URL",
    "DESCRIPTION",
    "version_string",
    "short_version",
    "about_data",
]


__version__ = "0.1.0"
__version_info__ = tuple(int(p) for p in __version__.split(".") if p.isdigit())
__release_date__ = "2026-11-15"
__status__ = "alpha"

APP_ID = "io.codeberg.lahtis.Coding-agent"
APP_NAME = "Siftcode"
APP_SLUG = "siftcode"
APP_TAGLINE = "Local Git Coding Agent"
APP_SUMMARY = "Local Git Coding Agent (OLLAMA + OpenAI-compatible APIs)"

AUTHOR_NAME = "Tuomas Lähteenmäki"
AUTHOR_EMAIL = "lahtis@gmail.com"
COPYRIGHT = "© 2026 Tuomas Lähteenmäki"
COPYRIGHT_YEAR = 2026

LICENSE_NAME = "GNU General Public License v3.0 or later"
LICENSE_SPDX = "GPL-3.0-or-later"
LICENSE_URL = "https://www.gnu.org/licenses/gpl-3.0.html"

HOMEPAGE_URL = "https://codeberg.org/lahtis/Coding_agent"
REPOSITORY_URL = "https://codeberg.org/lahtis/Coding_agent"
ISSUES_URL = "https://codeberg.org/lahtis/siftcode/Coding_agent"
CHANGELOG_URL = "https://codeberg.org/lahtis/Coding_agent/src/branch/main/CHANGELOG.md"

DESCRIPTION = ( )


def version_string() -> str:
    """Return a human-readable version string, e.g. 'Coding agent 0.3.0 (beta)'."""
    return f"{APP_NAME} {__version__} ({__status__})"


def short_version() -> str:
    """Return just the version number, e.g. '0.3.0'."""
    return __version__


def about_data() -> dict[str, Any]:
    """
    Return a dictionary of metadata suitable for Gtk.AboutDialog.

    The 'license_type' value is a Gtk.License enum name; 'gpl-3-0-later'
    matches LICENSE_SPDX = 'GPL-3.0-or-later'. Using 'gpl-3-0' here would
    incorrectly claim GPL-3.0-only, which is stricter than the project's
    actual license.
    """
    return {
        "application_name": APP_NAME,
        "application_icon": APP_ID,
        "version": __version__,
        "developer_name": AUTHOR_NAME,
        "license_type": "gpl-3-0-later",
        "comments": DESCRIPTION,
        "website": HOMEPAGE_URL,
        "issue_url": ISSUES_URL,
        "copyright": COPYRIGHT,
    }

