"""--clean keeps a record that copies its master's version when a plugin that is not one of its masters loads
between them with another version (Base.esm 1 -> Change.esp 99 -> Restore.esp 1: Restore undoes Change)."""
import argparse

from conftest import m, misc, plugin, records_of


def _run(tmp_path, middle_value):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Base.esm", [], [misc("token", 1)])
    size = (df / "Base.esm").stat().st_size
    plugin(df / "Change.esp", [("Base.esm", size)], [misc("token", middle_value)])
    plugin(df / "Restore.esp", [("Base.esm", size)], [misc("token", 1)])
    plugins = [(n, str(df / n)) for n in ("Base.esm", "Change.esp", "Restore.esp")]
    args = argparse.Namespace(dry_run=False, yes=True, fix_log=str(tmp_path / "log.txt"))
    m.run_clean(args, plugins, {"restore.esp"})
    return [t for _o, t, _f, _b in records_of(df / "Restore.esp")]


def test_a_copy_that_undoes_an_intervening_plugin_is_kept(tmp_path):
    assert _run(tmp_path, 99) == ["TES3", "MISC"]


def test_a_plain_duplicate_of_the_master_is_still_removed(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Base.esm", [], [misc("token", 1)])
    plugin(df / "Restore.esp", [("Base.esm", (df / "Base.esm").stat().st_size)], [misc("token", 1)])
    args = argparse.Namespace(dry_run=False, yes=True, fix_log=str(tmp_path / "log.txt"))
    m.run_clean(args, [("Base.esm", str(df / "Base.esm")), ("Restore.esp", str(df / "Restore.esp"))], None)
    assert [t for _o, t, _f, _b in records_of(df / "Restore.esp")] == ["TES3"]
