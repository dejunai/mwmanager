"""The plugins these tools generate are declared once (mwdialog_ourplugins) and are never input to a function:
not auto-merge's candidates, not a --redundant candidate, kept partner, dependent or user, not a merge-plan input,
and the sort puts the whole tail where TAIL_ORDER says. A stale AutoMerge counts as generated."""
import ast
import os
import types

import pytest

from conftest import _load, m, misc, plugin, rec, sub, z
from test_near_order import _game, BASE as NEAR_BASE
from test_redundant import BASE, MW, find, game
import mwdialog_ourplugins as OUR

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "tests", "__pycache__", "node_modules"}
STALE = OUR.AUTO_MERGE_NAME


def _py_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in files:
            if fn.endswith(".py") and fn != "mwdialog_ourplugins.py":
                yield os.path.join(base, fn)


def _docstring_nodes(tree):
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant):
                out.add(id(first.value))
    return out


def test_no_generated_plugin_name_is_spelled_out_outside_the_module():
    """Add a plugin to mwdialog_ourplugins.GENERATED_PLUGINS and use the constant: a name in a string anywhere else
    is a second list that drifts (docstrings and comments are not code and are left alone)."""
    wanted = [x.lower() for x in OUR.GENERATED_PLUGINS] + [OUR.MERGE_PLAN_PREFIX.lower()]
    found = []
    for path in _py_files():
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), path)
        docs = _docstring_nodes(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                low = node.value.lower()
                hit = next((w for w in wanted if w in low), None)
                if hit:
                    found.append(f"{os.path.relpath(path, ROOT)}:{node.lineno}: {hit}")
    assert not found, "generated plugin names spelled out (use mwdialog_ourplugins):\n" + "\n".join(found)


def test_the_module_imports_nothing():
    with open(os.path.join(ROOT, "mwdialog_ourplugins.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    assert not [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]


def test_one_list_every_module_reads():
    assert m.OUR_PATCHES == OUR.PATCH_PLUGINS and set(OUR.PATCH_PLUGINS) | set(OUR.MERGE_OUTPUTS) == set(OUR.GENERATED_PLUGINS)
    assert m.AUTO_MERGE_NAME == OUR.AUTO_MERGE_NAME in OUR.GENERATED_PLUGINS and OUR.AUTO_MERGE_NAME not in m.OUR_PATCHES
    assert m.MULTI_PATCH_NAME == OUR.TAIL_ORDER[-1]
    assert m.PATCH_NAME in OUR.EARLY_PATCHES and not set(OUR.EARLY_PATCHES) & set(OUR.TAIL_ORDER)
    assert set(OUR.TAIL_ORDER) | set(OUR.EARLY_PATCHES) <= set(OUR.GENERATED_PLUGINS)
    assert OUR.tail_after(m.CELL_WINNER_PATCH) == (m.PLACE_PATCH_NAME, OUR.SCRIPTFIX_NAME, m.MULTI_PATCH_NAME)
    assert m.is_our_patch(OUR.SCRIPTFIX_NAME.upper()) and not m.is_our_patch(STALE)


def test_is_generated_plugin():
    for name in OUR.GENERATED_PLUGINS:
        assert OUR.is_generated_plugin(name.upper())
    assert OUR.is_generated_plugin(OUR.merge_plan_name(3, "Armor"))
    assert OUR.is_generated_plugin("My Merge.esp", merge_record={"my merge.esp": ["A.esp"]})
    assert OUR.is_generated_plugin("Whatever.esp", header_author=b"mwdialog_check\0\0\0")
    assert OUR.is_generated_plugin("Whatever.esp", header_author="MWDIALOG_CHECK 2")
    assert not OUR.is_generated_plugin("Whatever.esp", header_author="someone else", merge_record={"x.esp": []})
    assert not OUR.is_generated_plugin("") and not OUR.is_generated_plugin(None)


def test_sort_puts_the_whole_tail_in_tail_order(tmp_path):
    esp = ["Morrowind.esm"]
    layout = [("A.esp", esp)] + [(n, esp) for n in reversed(OUR.TAIL_ORDER)] + [("B.esp", esp)]
    plugins = _game(tmp_path, NEAR_BASE + layout)
    args = types.SimpleNamespace(data_dir=str(tmp_path / "Morrowind" / "Data Files"), no_mlox_rules=True,
                                 no_content_order=True, ini=None)
    rule_sets, _files = m.sort_rule_sources(args, plugins, quiet=True)
    order = m.compute_order(plugins, rule_sets, [n for n, _p in plugins])[0]
    assert order[-len(OUR.TAIL_ORDER):] == list(OUR.TAIL_ORDER)
    assert set(order[:3]) == {"Morrowind.esm", "A.esp", "B.esp"}


# --- --auto-merge never takes a generated plugin as input -------------------------------------------------------

def merge_setup(tmp_path, generated):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Morrowind.esm", [], [misc("base")])
    mor = os.path.getsize(df / "Morrowind.esm")
    names = ["Morrowind.esm"]
    for n in ("A.esp", "B.esp") + tuple(generated):
        plugin(df / n, [("Morrowind.esm", mor)], [misc(n[:1].lower() + str(len(names)) + "_thing")])
        names.append(n)
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(names)))
    m.write_load_order(str(tmp_path), names)
    return df, m.parse_check_argv(
        [str(df), "--auto-merge", "--yes", "--no-follow-up", "--no-vortex", "--no-archive-lookup", "--no-master-guard",
         "--fix-log", str(tmp_path / "fixes.log"), "--merge-name", "Other Merge.esp"], m.check_parser())


def test_auto_merge_ignores_the_patches_and_a_stale_automerge(tmp_path, capsys):
    stale = [STALE, m.PLACE_PATCH_NAME, OUR.SCRIPTFIX_NAME, m.MULTI_PATCH_NAME]
    df, args = merge_setup(tmp_path, stale)
    plugins, bsas, dirs = m.resolve(args, m.Report())
    assert m.run_auto_merge(args, plugins, bsas, dirs) == 0
    io = capsys.readouterr()
    assert m.read_merge_record(str(tmp_path)) == {"Other Merge.esp": ["A.esp", "B.esp"]}
    assert "Reading 3 plugins" in io.err                                   # the Morrowind.esm and the two mods
    assert [l.strip() for l in io.out.splitlines() if l.startswith("    + ")] == ["+ A.esp", "+ B.esp"]
    assert "5 plugin(s)" not in io.out and "4 plugin(s) left" not in io.out
    for name in stale:
        assert f"{name}: " not in io.err                                   # never read, never named as unreadable
        assert "loads between" not in io.out
    after = m.read_load_order(args)
    assert sorted(n for n in after if n in stale) == sorted(stale)
    assert after.index("Other Merge.esp") < min(after.index(n) for n in stale)


def test_auto_merge_loads_after_the_mods_whatever_patches_follow(tmp_path, capsys):
    """The merge sits after the last mod: the whole tail (not only the placeholder patch and the Multipatch) is
    left out when the plugin it loads after is picked."""
    df, args = merge_setup(tmp_path, [OUR.SCRIPTFIX_NAME])
    plugins, bsas, dirs = m.resolve(args, m.Report())
    assert m.run_auto_merge(args, plugins, bsas, dirs) == 0
    assert "the merge loads after B.esp" in capsys.readouterr().out


# --- --redundant: a generated plugin is never a candidate, a kept partner, a dependent or a user ---------------------

@pytest.mark.parametrize("name", [OUR.MULTI_PATCH_NAME, OUR.AUTO_MERGE_NAME, OUR.CELL_WINNER_PATCH, OUR.SCRIPTFIX_NAME])
def test_redundant_never_flags_or_keeps_a_generated_plugin(tmp_path, name):
    spec = [BASE, ("Mod.esp", [misc("x", 5)], MW, ""), (name, [misc("a", 1), misc("x", 5)], MW, "")]
    df, _p = game(tmp_path, spec)
    r = find(df, [s[0] for s in spec])
    assert r["exact"] == [] and r["variant"] == []                  # not itself, and not Mod through it as the winner
    assert name.lower() not in {e["plugin"] for k in ("exact", "orphan") for e in r[k]}


def test_redundant_dependents_do_not_count_generated_plugins(tmp_path):
    """The Multipatch lists the plugin as a master: it is rebuilt, so that can't keep the plugin on."""
    spec = [BASE, ("Mod.esp", [misc("x", 5)], MW, ""), ("Itm.esp", [misc("a", 1), misc("x", 5)], MW, ""),
            (STALE, [misc("zz", 2)], MW + [("Itm.esp", 0)], "")]
    df, _p = game(tmp_path, spec)
    r = find(df, [s[0] for s in spec])
    assert [e["plugin"] for e in r["exact"]] == ["itm.esp"]
    assert STALE.lower() not in {x for v in r["dependents"].values() for x in v}


def scpt(name, text):
    return rec("SCPT", sub("SCHD", name.encode().ljust(32, b"\0") + b"\0" * 20) + sub("SCTX", text.encode()))


def test_redundant_orphan_ignores_a_generated_plugin_as_a_user(tmp_path):
    anchor = ("Mod.esp", [misc("x", 5)], MW, "")
    spec = [BASE, anchor, ("Orph.esp", [scpt("lonelyscript", "Begin lonelyscript\nEnd lonelyscript\n")], MW, ""),
            (OUR.SCRIPTFIX_NAME, [scpt("other", "Begin other\nStartScript lonelyscript\nEnd other\n")], MW, "")]
    df, _p = game(tmp_path, spec)
    r = find(df, [s[0] for s in spec])
    assert "orph.esp" in [e["plugin"] for e in r["orphan"]]
    spec[3] = ("User.esp",) + spec[3][1:]                       # the same script from a plugin that is not ours: a user
    tmp2 = tmp_path / "other"
    tmp2.mkdir()
    df2, _p = game(tmp2, spec)
    assert "orph.esp" not in [e["plugin"] for e in find(df2, [s[0] for s in spec])["orphan"]]


def test_redundant_recorded_merge_in_no_candidates_is_never_a_partner(tmp_path):
    spec = [BASE, ("Small.esp", [misc("a", 7), misc("n1", 2)], MW, ""),
            ("My Merge.esp", [misc("a", 7), misc("n1", 2), misc("b", 9)], MW, "")]
    df, _p = game(tmp_path, spec)
    names = [s[0] for s in spec]
    assert [e["plugin"] for e in find(df, names)["exact"]] == ["small.esp"]
    assert find(df, names, no_candidates={"my merge.esp"})["exact"] == []


# --- merge plan ------------------------------------------------------------------------------------------------------

def test_merge_plan_never_reads_or_offers_a_generated_plugin(tmp_path):
    mp = _load("mwdialog_mergeplan")
    (tmp_path / "Data Files").mkdir()
    order = [("Morrowind.esm", str(tmp_path / "Morrowind.esm"))]
    plugin(order[0][1], [], [misc("shared")])
    for n in ("A.esp", "B.esp", STALE, OUR.merge_plan_name(1, "Old"), OUR.PLACE_PATCH_NAME):
        path = str(tmp_path / n)
        plugin(path, [("Morrowind.esm", 0)], [misc(n[:2].lower() + str(len(order)))])
        order.append((n, path))
    p = mp.recommend(order, str(tmp_path / "Data Files"), str(tmp_path))
    assert [g["inputs"] for g in p["groups"]] == [["A.esp", "B.esp"]]
    for n in (STALE, OUR.merge_plan_name(1, "Old"), OUR.PLACE_PATCH_NAME):
        assert p["left_out"][n] == "made by mwdialog_check"