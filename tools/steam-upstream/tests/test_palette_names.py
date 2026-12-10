"""negative_color and positive_color read flat grey (0.5) in game though Morrowind.ini sets them (traced 2026-12-08:
the owned-book Take turned grey, not red). The suite uses health_color and header_color, which load with the same
default colours."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUA = os.path.join(ROOT, "lua tools", "MWSE", "mods")


def test_no_suite_lua_asks_the_palette_for_negative_or_positive_color():
    bad = []
    for root, _dirs, files in os.walk(LUA):
        for fn in files:
            if fn.endswith(".lua"):
                path = os.path.join(root, fn)
                with open(path, encoding="utf-8") as f:
                    for n, line in enumerate(f, 1):
                        if re.search(r"getPalette\(\s*[\"'](negative|positive)_color|palette\.(negative|positive)Color",
                                     line):
                            bad.append(f"{os.path.relpath(path, LUA)}:{n}")
    assert not bad, bad
