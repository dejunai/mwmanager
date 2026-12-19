"""The scriptfix rule for conditions the Construction Set compiled wrong (AFFiliates_MG's AF_PettySoulsCount)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import mwdialog_scriptfix as SF  # noqa: E402


def cond(expr, op=b"\x06\x01"):
    return op + b"\x02" + bytes([len(expr)]) + expr


SHIPPED = b"\x05\x01s\x03\x00\x02 1" + cond(b" s\x01\x00 s\x02\x00 + s\x03\x00 >= 3 +") + b"\x10\n\x00found gems"
FIXED = b"\x05\x01s\x03\x00\x02 1" + cond(b" s\x01\x00 s\x02\x00 + s\x03\x00 + >= 3") + b"\x10\n\x00found gems"


def test_a_left_side_left_with_two_values_is_found_and_the_correct_one_is_not():
    spans = SF.miscompiled_spans(SHIPPED)
    assert len(spans) == 1 and SHIPPED[spans[0][0]:spans[0][1]] == b" s\x01\x00 s\x02\x00 + s\x03\x00 >= 3 +"
    assert SF.miscompiled_spans(FIXED) == []


def test_function_calls_strings_and_plain_conditions_are_never_judged():
    assert SF.miscompiled_spans(cond(b" X\xea\x10 o\x07mudcrab > 0")) == []
    assert SF.miscompiled_spans(cond(b" G\tMA_Global == 1", b"\x08\x01")) == []
    assert SF.miscompiled_spans(cond(b" s\x01\x00 1 + 2 ==")) != []          # right side empty: found
    assert SF.miscompiled_spans(cond(b" s\x03\x00 == 1 -")) == []             # `== - 1`: a negation
    assert SF.miscompiled_spans(cond(b" f\x02\x00 f\x03\x00 < 30 -")) != []   # `a - b < 30` compiled wrong


def test_the_gate_takes_only_a_recompile_that_changes_nothing_but_the_broken_condition():
    spans = SF.miscompiled_spans(SHIPPED)
    assert SF.only_spans_differ(SHIPPED, FIXED, spans)
    assert not SF.only_spans_differ(SHIPPED, FIXED.replace(b"gems", b"gemz"), spans)     # stale source elsewhere
    assert not SF.only_spans_differ(SHIPPED, FIXED + b"\x00", spans)


def _spans_pair(old_expr, new_expr):
    old, new = cond(old_expr), cond(new_expr)
    return old, new, SF.miscompiled_spans(old)


def test_the_gate_rejects_a_different_digit_different_locals_or_a_reversed_subtraction():
    # same length and the same bytes sorted, but a different expression
    old, new, spans = _spans_pair(b" s\x01\x00 12 + s\x03\x00 >= 3 +", b" s\x01\x00 21 + s\x03\x00 + >= 3")
    assert spans and not SF.only_spans_differ(old, new, spans)                    # 12 became 21
    old, new, spans = _spans_pair(b" s\x01\x00 s\x02\x00 + s\x03\x00 >= 3 +", b" s\x02\x00 s\x01\x00 + s\x03\x00 + >= 3")
    assert spans and not SF.only_spans_differ(old, new, spans)                    # locals 1 and 2 swapped
    old, new, spans = _spans_pair(b" f\x02\x00 f\x03\x00 < 30 -", b" f\x03\x00 f\x02\x00 - < 30")
    assert spans and not SF.only_spans_differ(old, new, spans)                    # b - a instead of a - b


def test_the_gate_takes_the_same_operands_and_operators_moved_and_rejects_what_does_not_tokenize():
    old, new, spans = _spans_pair(b" f\x02\x00 f\x03\x00 < 30 -", b" f\x02\x00 f\x03\x00 - < 30")
    assert spans and SF.only_spans_differ(old, new, spans)
    # a comparison turned into another one, or an operator dropped for another, is not a reordering
    old, new, spans = _spans_pair(b" s\x01\x00 s\x02\x00 + s\x03\x00 >= 3 +", b" s\x01\x00 s\x02\x00 + s\x03\x00 + <= 3")
    assert not SF.only_spans_differ(old, new, spans)
    old, new, spans = _spans_pair(b" s\x01\x00 s\x02\x00 + s\x03\x00 >= 3 +", b" s\x01\x00 s\x02\x00 * s\x03\x00 + >= 3")
    assert not SF.only_spans_differ(old, new, spans)
    # something that is not locals, globals, numbers and operators (a string) is never accepted
    assert SF.only_spans_differ(SHIPPED, FIXED, SF.miscompiled_spans(SHIPPED))        # the real fix still passes
    assert not SF.only_spans_differ(b"xx o\x07abc yy", b"xx o\x07acb yy", [(3, 11)])
