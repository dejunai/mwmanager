"""Single source of truth for the package version. Credit: dej (dejunai)."""

__version__ = "0.100.5-beta"

# the test suite (python -X utf8 -m pytest tests -q) on the code this version was cut from; update with each bump
TESTED = "2026-12-20: Python 3.15 3478 passed, 44 skipped; Python 3.9 3515 passed, 7 skipped"


def version_label(tool=None):
    """'Morrowind Conflict Tools 0.100.5-beta', optionally with the tool name in parentheses."""
    base = f"Morrowind Conflict Tools {__version__}"
    return f"{base} ({tool})" if tool else base
