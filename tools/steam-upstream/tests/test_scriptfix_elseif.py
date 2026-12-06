"""A scriptfix chain that opens with elseif becomes if (mwdialog_scriptfix.elseif_open). The Construction Set
and MWRecompile compile an unmatched elseif as a statement that still uses the elseif opcode, so the first
branch never runs. Bytecode below is synthetic (captured from MWRecompile on a tiny plugin), not game data."""
import mwdialog_scriptfix as SF

OPEN = (
    "Begin ArranLike\r\n"
    "; which line\r\n"
    'player->StopSound "Foo"\r\n'
    "elseif ( MCA_VoState == 1 )\r\n"
    'player->PlaySound3D "Foo"\r\n'
    "elseif ( MCA_VoState == 2 )\r\n"
    'player->PlaySound3D "Bar"\r\n'
    "endif\r\n"
    "set MCA_VoState to 0\r\n"
    "StopScript ArranLike\r\n"
    "End\r\n"
)

# Compiled form of OPEN (the unmatched elseif kept opcode 0x08) and of the same script after elseif_open
# (that opcode is 0x06, if). Identical but for byte 16. From MWRecompile on a tiny plugin, no game data.
SCDT_OPEN = bytes.fromhex(
    "0c 01 06 70 6c 61 79 65 72 51 11 04 46 6f 6f 00 "
    "08 01 01 13 20 47 0b 4d 43 41 5f 56 6f 53 74 61 74 65 20 3d 3d 20 31 "
    "0c 01 06 70 6c 61 79 65 72 2c 11 04 46 6f 6f 00 "
    "08 01 01 13 20 47 0b 4d 43 41 5f 56 6f 53 74 61 74 65 20 3d 3d 20 32 "
    "0c 01 06 70 6c 61 79 65 72 2c 11 04 42 61 72 00 "
    "09 01 05 01 47 0b 4d 43 41 5f 56 6f 53 74 61 74 65 02 20 30 "
    "1c 10 09 41 72 72 61 6e 4c 69 6b 65 01 01"
)
SCDT_FIXED = bytes(0x06 if i == 16 else b for i, b in enumerate(SCDT_OPEN))


def test_elseif_that_opens_a_chain_becomes_if_later_elseifs_stay():
    new, n = SF.elseif_open(OPEN)
    assert n == 1
    assert new.split("\r\n")[3] == "if ( MCA_VoState == 1 )"
    assert new.split("\r\n")[5] == "elseif ( MCA_VoState == 2 )"
    assert new.startswith("Begin ArranLike\r\n")


def test_a_normal_if_elseif_chain_is_left_alone():
    src = OPEN.replace("elseif ( MCA_VoState == 1 )", "if ( MCA_VoState == 1 )", 1)
    assert SF.elseif_open(src) == (src, 0)


def test_an_elseif_after_an_endif_that_closed_a_conditional_is_left_alone():
    """The endif breaks the conditional: the elseif after it is reported only (detected, never rewritten)."""
    src = (
        "Begin A\n"
        "if ( x == 1 )\nset x to 2\nendif\n"
        "elseif ( x == 2 ) ; next\nset x to 3\nendif\n"
        "End\n"
    )
    assert SF.elseif_open(src) == (src, 0)
    new, fixed, left = SF.elseif_scan(src)
    assert new == src and fixed == [] and left == [(5, "after_endif")]
    # a stray endif before it breaks the conditional as well
    stray = "Begin A\nendif\nelseif ( x == 2 )\nset x to 3\nendif\nEnd\n"
    assert SF.elseif_scan(stray) == (stray, [], [(3, "after_endif")])


def test_an_opening_elseif_is_fixed_and_a_dangling_one_in_the_same_script_is_not():
    src = (
        "Begin A\n"
        "elseif ( x == 1 )\nset x to 2\nendif\n"
        "elseif ( x == 2 )\nset x to 3\nendif\n"
        "End\n"
    )
    new, fixed, left = SF.elseif_scan(src)
    assert fixed == [(2, "opens")] and left == [(5, "after_endif")]
    lines = new.split("\n")
    assert lines[1] == "if ( x == 1 )" and lines[4] == "elseif ( x == 2 )"


def test_an_elseif_after_a_closed_conditional_in_another_block_still_opens():
    """The closed flag belongs to one block body: a while body's first conditional opens even after one outside it."""
    src = (
        "Begin A\n"
        "if ( a == 0 )\nset a to 1\nendif\n"
        "while ( a == 1 )\n"
        "\telseif ( a == 1 )\n\tset a to 2\n\tendif\n"
        "endwhile\n"
        "End\n"
    )
    new, fixed, left = SF.elseif_scan(src)
    assert fixed == [(6, "opens")] and left == [] and "\tif ( a == 1 )" in new
    # but one that follows a closed conditional inside that body is left
    again = src.replace("\tendif\nendwhile", "\tendif\n\telseif ( a == 2 )\n\tendif\nendwhile")
    assert SF.elseif_scan(again)[1:] == ([(6, "opens")], [(9, "after_endif")])


def test_an_opening_elseif_chain_that_is_never_closed_is_left_whole():
    dangling = "Begin A\nelseif ( x == 1 )\nset x to 2\nEnd\n"
    assert SF.elseif_open(dangling) == (dangling, 0)
    assert SF.elseif_scan(dangling) == (dangling, [], [(2, "unclosed")])


def test_two_open_chains_and_elseif_inside_a_while():
    src = (
        "Begin A\n"
        "elseif ( a == 1 )\nset a to 2\nendif\n"
        "while ( a == 2 )\n"
        "\tElseIf ( a == 3 )\n\tset a to 4\n\tendif\n"
        "endwhile\n"
        "End\n"
    )
    new, n = SF.elseif_open(src)
    assert n == 2
    assert "if ( a == 1 )" in new and "\tif ( a == 3 )" in new
    assert "elseif ( a == 1 )" not in new and "ElseIf" not in new


def test_the_fixed_bytecode_differs_from_the_shipped_only_in_the_opening_opcode():
    """The shipped form of a chain that opens with elseif is the compiled 'if' form with that one opcode left
    as elseif (0x08) instead of if (0x06). elseif_open is the source change that produces the if form."""
    assert len(SCDT_OPEN) == 128 and SCDT_OPEN[16] == 0x08 and SCDT_FIXED[16] == 0x06
    assert SCDT_OPEN[:16] == SCDT_FIXED[:16] and SCDT_OPEN[17:] == SCDT_FIXED[17:]
    new, n = SF.elseif_open(OPEN)
    assert n == 1 and new != OPEN
    already = OPEN.replace("elseif ( MCA_VoState == 1 )", "if ( MCA_VoState == 1 )", 1)
    assert SF.elseif_open(already) == (already, 0)
    # a stale first condition (already 'if' in the source, shipped opcode still elseif) is not rewritten
    assert already.encode("ascii").count(b"if ( MCA_VoState == 1 )") == 1