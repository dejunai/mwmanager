"""Suite Lua metadata authors must be MW Conflict Tools Team.

Covers MWSE *-metadata.toml [package] authors, MCM bylines for the suite mods,
header Author / By / Credit lines under lua tools/, and the mwcompanionsneak
and mweffectinspector credit authors. Credits for third-party mods are left
as those authors wrote them.
"""
from __future__ import annotations

import re
from pathlib import Path

try:
    import tomllib
except ImportError:
    tomllib = None

ROOT = Path(__file__).resolve().parents[1]
LUA_TOOLS = ROOT / "lua tools"
TEAM = "MW Conflict Tools Team"
# Header / byline leftovers that are our metadata, not a ticket note or a third-party credit.
BAD_HEADER = re.compile(
    r"(?im)"
    r"(?:^|\s)(?:--\s*)?(?:Author|Credit):(?!\s*MW Conflict Tools Team)\s*\S"
    r"|By dej\b"
    r"|By dejunai\b"
    r"|is by dejunai\b"
    r"|Credits:\s*by dejunai\b"
    r"|\(credit:\s*dej\b"
)
AUTHORS_LINE = re.compile(r'(?m)^authors\s*=\s*(.+)$')
CREDIT_ENTRY = re.compile(
    r'\{ mod = "([^"]+)", author = "([^"]+)"'
)


def _package_authors(text: str):
    if tomllib is not None:
        data = tomllib.loads(text)
        pkg = data.get("package") or {}
        return pkg.get("authors")
    m = re.search(r"(?ms)^\[package\](.*?)(?=^\[|\Z)", text)
    if not m:
        return None
    am = AUTHORS_LINE.search(m.group(1))
    if not am:
        return None
    inner = am.group(1).strip()
    if inner.startswith("[") and inner.endswith("]"):
        items = re.findall(r'"([^"]*)"', inner)
        return items
    if inner.startswith('"') and inner.endswith('"'):
        return inner[1:-1]
    return inner


def test_every_suite_metadata_toml_authors_is_the_team():
    files = sorted(LUA_TOOLS.glob("*-metadata.toml"))
    assert files, "expected metadata.toml files under lua tools/"
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert not text.startswith("\ufeff"), path
        authors = _package_authors(text)
        assert authors == [TEAM], "%s authors=%r" % (path.name, authors)


def test_suite_lua_author_headers_and_bylines_are_the_team():
    leftovers = []
    for path in sorted(LUA_TOOLS.rglob("*.lua")):
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT).as_posix()
        for i, line in enumerate(text.splitlines(), 1):
            if BAD_HEADER.search(line):
                leftovers.append("%s:%d:%s" % (rel, i, line.strip()))
            m = CREDIT_ENTRY.search(line)
            if m and m.group(1) in ("mwcompanionsneak", "mweffectinspector"):
                if m.group(2) != TEAM:
                    leftovers.append("%s:%d:%s" % (rel, i, line.strip()))
            if re.search(r'(?m)^authors\s*=', line) and TEAM not in line:
                leftovers.append("%s:%d:%s" % (rel, i, line.strip()))
    assert leftovers == []


def test_credits_pages_still_name_original_mod_authors():
    criminal = (LUA_TOOLS / "MWSE" / "mods" / "mwsuite" / "mwcriminal" / "mcm.lua").read_text(encoding="utf-8")
    console = (LUA_TOOLS / "MWSE" / "mods" / "mwsuite" / "mwconsole" / "mcm.lua").read_text(encoding="utf-8")
    companions = (LUA_TOOLS / "MWSE" / "mods" / "mwsuite" / "mwcompanions" / "mcm.lua").read_text(encoding="utf-8")
    assert 'mod = "mwcompanionsneak", author = "%s"' % TEAM in criminal
    assert 'mod = "mweffectinspector", author = "%s"' % TEAM in console
    assert 'author = "abot"' in companions
    assert 'author = "Merlord"' in criminal
    assert "is by %s." % TEAM in criminal
    assert "is by %s." % TEAM in console
    assert "is by %s." % TEAM in companions
