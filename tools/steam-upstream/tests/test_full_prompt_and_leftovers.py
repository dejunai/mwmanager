"""--full's console filter shows a held cell-conflict question before its prompt, and a leftover
<plugin>.<random>.mwdtmp from safe_write_bytes is matched to its plugin."""
import io

from conftest import m, misc, plugin


def test_a_question_is_shown_before_its_prompt():
    out = io.StringIO()
    s = m._FullConsoleFilterStream(out)
    s.write("\n[1/2] incompatible: A.esp  vs  B.esp\n    1) keep A.esp\n    2) keep B.esp\n")
    s.write("  > ")
    s.flush()                                  # input() flushes before it waits
    text = out.getvalue()
    assert "A.esp  vs  B.esp" in text and "keep B.esp" in text and text.rstrip().endswith(">")


def test_a_new_style_leftover_names_the_damaged_plugin(tmp_path):
    plugin(tmp_path / "Foo.esp", [], [misc("a")])
    good = (tmp_path / "Foo.esp").read_bytes()
    (tmp_path / "Foo.esp").write_bytes(good[:20])                  # cut off mid-write
    (tmp_path / "Foo.esp.k3j9x_2a.mwdtmp").write_bytes(good)
    lines = m.unfinished_writes(str(tmp_path))
    assert len(lines) == 1 and "the plugin is damaged and this copy reads whole" in lines[0]


def test_a_conflicts_file_that_fails_does_not_stop_the_session():
    import mwdialog_cellfix as CF

    class Broken:
        def write(self, _t):
            raise OSError(28, "No space left on device")

        def flush(self):
            raise OSError(28, "No space left on device")

    out = io.StringIO()
    tee = CF._ConflictTee(out, Broken())
    tee.write("[1/1] A vs B\n")
    tee.write("  > ")
    tee.flush()
    text = out.getvalue()
    assert "[1/1] A vs B" in text and text.count("could not be written") == 1
