"""No mwsuite Lua module reads a dialogue info's text or result.

On a real tes3dialogueInfo, info.text loads the line from its plugin into the engine's shared buffer and raises
infoGetText for every other mod. Done from an infoFilter handler (which runs for every candidate of every lookup),
mwpluginpatches' AFFresh patch replaced the result the game was about to run, so every greeting and Choice answer
ran "Journal AF_BraggingRights 10" instead of its own script (2026-11-29). Infos are recognised by id; the result
a handler may look at is the event's own e.command (infoResponse), never one read from an info.

Every .lua file under mwsuite that touches a dialogue event is scanned (comments stripped). A read of .text,
.result, .command or .script on anything named like an info, info:loadOriginalText or info:getText fails the test
unless it is listed in ALLOWED with a justification.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")

DIALOGUE_EVENTS = re.compile(
    r"\b(infoFilter|infoResponse|postInfoResponse|infoGetText|infoLinkResolve|dialogueFiltered|"
    r"dialogueEnvironmentCreated)\b")
# anything whose last name part contains "info" (info, e.info, chosen.info, listInfo...), then a text/result field
READS = re.compile(
    r"\b[\w.]*?[iI]nfo\w*\s*(?:\.\s*(?:text|result|command|script)\b|"
    r"\[\s*[\"'](?:text|result|command|script)[\"']\s*\]|:\s*(?:loadOriginalText|getText)\s*\()")
ANY_LOAD = re.compile(r"\bloadOriginalText\b")

# relative path (forward slashes) -> {exact matched text: justification}
ALLOWED = {
    "mwpluginpatches/patches/textFixes.lua": {
        "loadOriginalText": "the infoGetText event's own loader, called from its handler only for an info whose id "
                            "is on the typo list: the text the engine is fetching for that info at that moment",
    },
}


def strip_comments(src):
    src = re.sub(r"--\[(=*)\[.*?\]\1\]", lambda m: "\n" * m.group(0).count("\n"), src, flags=re.S)
    return re.sub(r"--[^\n]*", "", src)


def dialogue_modules():
    for base, _dirs, files in os.walk(SUITE):
        for name in files:
            if name.endswith(".lua"):
                path = os.path.join(base, name)
                with open(path, encoding="utf-8") as f:
                    code = strip_comments(f.read())
                if DIALOGUE_EVENTS.search(code):
                    yield os.path.relpath(path, SUITE).replace("\\", "/"), code


def test_scan_finds_the_dialogue_modules():
    found = {rel for rel, _ in dialogue_modules()}
    for rel in ("mwpluginpatches/patches/affreshShippingLog.lua", "mwpluginpatches/patches/killMertaFix.lua",
                "mwpluginpatches/patches/coastGuardContraband.lua", "mwdialogtrace/main.lua",
                "mwteleportguard/main.lua", "mwinfoloop/main.lua"):
        assert rel in found, rel


def test_no_dialogue_module_reads_an_infos_text_or_result():
    bad = []
    for rel, code in dialogue_modules():
        allowed = ALLOWED.get(rel, {})
        for lineno, line in enumerate(code.splitlines(), 1):
            for m in list(READS.finditer(line)) + list(ANY_LOAD.finditer(line)):
                if m.group(0) not in allowed:
                    bad.append("%s:%d: %s" % (rel, lineno, line.strip()))
    assert not bad, "dialogue info text/result read (recognise infos by id; use e.command):\n" + "\n".join(bad)


def test_allowed_entries_have_a_justification_and_still_exist():
    for rel, entries in ALLOWED.items():
        with open(os.path.join(SUITE, *rel.split("/")), encoding="utf-8") as f:
            code = strip_comments(f.read())
        for text, why in entries.items():
            assert len(why.strip()) >= 20, (rel, text)
            assert text in code, "stale ALLOWED entry: %s %s" % (rel, text)


def test_the_pattern_catches_the_old_affresh_reads():
    old = ('local text = tostring(info.text or "")\n'
           'return tostring(info.result or info.command or info.script or "")\n'
           'local t = e.info.text\nlocal r = e.info:loadOriginalText()\nlocal s = info["result"]\n')
    hits = [m.group(0) for m in READS.finditer(old)]
    assert len(hits) == 7, hits
    for ok in ("e.text = string.format(", "local cmd = e.command", "tostring(e.info.id)", "msgElem.text"):
        assert not READS.search(ok), ok
