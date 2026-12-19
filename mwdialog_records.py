"""mwdialog_records.py - working on single records: ids and digests, splitting and cleaning CELL records,
renumbering references, leveled-list and object merging, and what a plugin defines and refers to.
"""
from collections import Counter, defaultdict
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_text as MT  # noqa: E402
import mwdialog_tes3 as _T  # noqa: E402
from mwdialog_tes3 import (  # noqa: E402
    ENAM_TAGS, MW_ERRORS, cstr, digest, first_sub, iter_records,
    iter_subs, pack_sub, plugin_masters, read_plugin_bytes, record_id)
print = MT.printer()  # noqa: A001


def rewrite_cell_refs(body, off, drops, moves, remaps=None, rename=None, renames=None, field_renames=None):
    """Rebuild a CELL body: remove reference blocks whose FRMR is in `drops`, move blocks whose FRMR
    is in `moves` (FRMR -> True for temporary, False for persistent), point blocks whose FRMR is in `remaps`
    at another reference (old FRMR -> new FRMR), with `rename` (NAME bytes) rename the cell, and with `renames`
    ((FRMR, old id lower) -> NAME bytes) the objects of references, and with `field_renames`
    ((FRMR, subrecord, old id lower) -> new bytes) their owner/key/trap/soul fields. A block runs from its MVRF
    or FRMR to the next one. NAM0 (count of temporary references) is kept in step. Returns (new body, changes)."""
    head, persistent, temporary, nam0 = [], [], [], None
    block, in_temp = None, False

    def flush():
        if block is not None:
            (temporary if in_temp else persistent).append(block)

    for n, d in iter_subs(body, off):
        starts_mvrf_frmr = block and block[0][0] == "MVRF" and not any(x[0] == "FRMR" for x in block)
        if n == "MVRF" or (n == "FRMR" and not starts_mvrf_frmr):
            flush()
            block = [[n, d]]
        elif n == "NAM0":
            flush()
            block, in_temp, nam0 = None, True, d
        elif block is not None:
            block.append([n, d])
        else:
            head.append([n, d])
    flush()

    def frmr(b):
        for n, d in b:
            if n == "FRMR" and len(d) >= 4:
                return struct.unpack_from("<I", d)[0]
        return None

    changes, temp_delta = 0, 0
    remaps = remaps or {}
    if rename is not None:
        for item in head:
            if item[0] == "NAME" and item[1] != rename:
                item[1] = rename
                changes += 1
    new_p, new_t = [], []
    for group, is_temp in ((persistent, False), (temporary, True)):
        for b in group:
            v = frmr(b)
            if v in drops:
                changes += 1
                temp_delta -= 1 if is_temp else 0
                continue
            if renames:
                at = next((i for i, (n, _d) in enumerate(b) if n == "NAME"), None)
                new = renames.get((v, cstr(b[at][1]).lower())) if at is not None else None
                if new:
                    b = b[:at] + [["NAME", new]] + b[at + 1:]
                    changes += 1
            if field_renames:
                for i, (n, d) in enumerate(b):
                    new = field_renames.get((v, n, cstr(d).lower()))
                    if new:
                        b[i] = [n, new]
                        changes += 1
            if v in remaps:
                b = [["FRMR", struct.pack("<I", remaps[v])] if n == "FRMR" else [n, d] for n, d in b]
                changes += 1
            dest = moves.get(v, is_temp)
            if dest != is_temp:
                changes += 1
                temp_delta += 1 if dest else -1
            (new_t if dest else new_p).append(b)
    if not changes:
        return body, 0
    out = head + [x for b in new_p for x in b]
    if new_t or nam0 is not None:
        count = (struct.unpack_from("<I", nam0)[0] if nam0 and len(nam0) >= 4 else 0) + temp_delta
        out.append(["NAM0", struct.pack("<I", max(0, count))])
        out += [x for b in new_t for x in b]
    return b"".join(pack_sub(n, d) for n, d in out), changes


# ---------------------------------------------------------------------------------------------------------
# CELL references laid out so MGE XE's distant land generator rejects them (mwdialog_check --fix)
# ---------------------------------------------------------------------------------------------------------
_REF_BREAK = {"FRMR", "MVRF", "NAM0"}


def late_scales(data):
    """(new bytes, n): each XSCL after its reference's DATA/DELE moved before it (the game reads it either way;
    MGE XE's distant land generator rejects the reference)."""
    out, n = [], 0
    for off, tag, _flags, body in iter_records(data):
        raw = data[off:off + 16 + len(body)]
        if tag == "CELL" and b"XSCL" in body:
            subs = [[s_, d] for s_, d in iter_subs(body, off)]
            moved, i = 0, 0
            while i < len(subs):
                if subs[i][0] != "FRMR":
                    i += 1
                    continue
                end = i + 1
                while end < len(subs) and subs[end][0] not in _REF_BREAK:
                    end += 1
                term = next((j for j in range(i + 1, end) if subs[j][0] in ("DATA", "DELE")), None)
                late = [x for x in subs[term + 1:end] if x[0] == "XSCL"] if term is not None else []
                if late:
                    subs[term:end] = late + [subs[term]] + [x for x in subs[term + 1:end] if x[0] != "XSCL"]
                    moved += len(late)
                i = end
            if moved:
                nb = b"".join(pack_sub(s_, d) for s_, d in subs)
                raw = raw[:4] + struct.pack("<I", len(nb)) + raw[8:16] + nb
                n += moved
        out.append(raw)
    return (b"".join(out), n) if n else (data, 0)


def _exterior_cells(data):
    for off, tag, _flags, body in iter_records(data):
        if tag != "CELL":
            continue
        head, persistent, _nam0, temporary = split_cell(body, off)
        cd = next((d for s_, d in head if s_ == "DATA" and len(d) >= 12), None)
        if cd is None or struct.unpack_from("<I", cd)[0] & 1:
            continue
        yield off, struct.unpack_from("<ii", cd, 4), head, persistent + temporary


def misplaced_duplicates(data):
    """The plugin's own references placed in two exterior cells, identical in both, one of them the cell their
    position is in: ([{"cell": (x, y) of the wrong copy, "off": its CELL record, "frmr": the FRMR value, "name":
    the object id, "head": [[sub, data]] of that CELL's header}], n copies that differ, left for review)."""
    import math
    seen, dup = set(), set()
    for _off, _cell, _head, blocks in _exterior_cells(data):
        for blk in blocks:
            fr = next((d for s_, d in blk if s_ == "FRMR" and len(d) >= 4), None)
            if fr is not None and not struct.unpack_from("<I", fr)[0] >> 24:
                v = struct.unpack_from("<I", fr)[0]
                (dup if v in seen else seen).add(v)
    if not dup:
        return [], 0
    copies = {v: [] for v in dup}
    for off, cell, head, blocks in _exterior_cells(data):
        for blk in blocks:
            fr = next((d for s_, d in blk if s_ == "FRMR" and len(d) >= 4), None)
            v = struct.unpack_from("<I", fr)[0] if fr else None
            if v not in copies:
                continue
            pos = next((d for s_, d in blk if s_ == "DATA" and len(d) >= 24), None)
            home = None
            if pos is not None:
                x, y = struct.unpack_from("<ff", pos)
                if math.isfinite(x) and math.isfinite(y):
                    home = (math.floor(x / 8192), math.floor(y / 8192))
            name = cstr(next((d for s_, d in blk if s_ == "NAME"), b""))
            copies[v].append((off, cell, home, b"".join(pack_sub(s_, d) for s_, d in blk), name, head))
    found, left = [], 0
    for v, cs in copies.items():
        right = [c for c in cs if c[1] == c[2]]
        if len(right) == 1 and len({c[3] for c in cs}) == 1:
            found += [{"cell": c[1], "off": c[0], "frmr": v, "name": c[4], "head": c[5]}
                      for c in cs if c[1] != right[0][1]]
        else:
            left += len(cs) - 1
    return found, left


def drop_cell_refs(data, found):
    """data without the reference copies misplaced_duplicates() found."""
    drops = defaultdict(set)
    for f in found:
        drops[f["off"]].add(f["frmr"])
    out = []
    for off, tag, _flags, body in iter_records(data):
        raw = data[off:off + 16 + len(body)]
        if off in drops:
            nb, _changes = rewrite_cell_refs(body, off, drops[off], {})
            raw = raw[:4] + struct.pack("<I", len(nb)) + raw[8:16] + nb
        out.append(raw)
    return b"".join(out)


def deleted_refs_cell(head, refs):
    """A CELL record (exterior: its NAME and DATA from `head`) that marks references of a master deleted:
    refs [(FRMR value as the patch numbers its masters, object id)]."""
    body = b"".join(pack_sub(s_, d) for s_, d in head if s_ in ("NAME", "DATA"))
    for v, name in refs:
        body += (pack_sub("FRMR", struct.pack("<I", v)) + pack_sub("NAME", name.encode(_T.ENC, MW_ERRORS) + b"\0")
                 + pack_sub("DELE", b"\0\0\0\0"))
    return b"CELL" + struct.pack("<III", len(body), 0, 0) + body


def extract_record(path, tag, oid):
    """Raw bytes of the last record of this type with this NAME in a plugin (None if absent)."""
    found = None
    data = read_plugin_bytes(path)
    for off, t, _flags, body in iter_records(data):
        if t == tag:
            nm = first_sub(body, b"NAME")
            if nm is not None and cstr(nm).lower() == oid:
                found = data[off:off + 16 + len(body)]
    return found


def record_refs(tag, body):
    """The script, enchantment and inventory item names a record uses."""
    refs = {}
    for n, d in iter_subs(body):
        if n == "SCRI":
            refs["SCRI"] = cstr(d)
        elif n == "ENAM" and tag in ENAM_TAGS:
            refs["ENAM"] = cstr(d)
        elif n == "NPCO" and len(d) >= 36:
            refs.setdefault("NPCO", []).append(cstr(d[4:36]))
    return refs


# The other fields that name a record, for the dangling-reference check (World._check_dangling_refs; script,
# enchantment, inventory and leveled lists have their own checks): (record type, subrecord) ->
# (label, the record types it must name or None for any object, action). Actions: "clear" removes the subrecord,
# "drop" removes that one entry (a spell, a region sound, an AI package), "report" only reports it (the record
# can't do without it, or removing it changes nothing the engine does).
_ACTORS = ("NPC_", "CREA")
DANGLING_FIELDS = {
    ("NPC_", "NPCS"): ("spell", ("SPEL",), "drop"),
    ("CREA", "NPCS"): ("spell", ("SPEL",), "drop"),
    ("RACE", "NPCS"): ("spell", ("SPEL",), "drop"),
    ("BSGN", "NPCS"): ("spell", ("SPEL",), "drop"),
    ("NPC_", "ANAM"): ("faction", ("FACT",), "clear"),
    ("NPC_", "BNAM"): ("head", ("BODY",), "clear"),
    ("NPC_", "KNAM"): ("hair", ("BODY",), "clear"),
    ("CREA", "CNAM"): ("sound creature", ("CREA",), "clear"),
    ("REGN", "SNAM"): ("sound", ("SOUN",), "drop"),
    ("REGN", "BNAM"): ("sleep creature list", ("LEVC",), "clear"),
    ("DOOR", "SNAM"): ("open sound", ("SOUN",), "clear"),
    ("DOOR", "ANAM"): ("close sound", ("SOUN",), "clear"),
    ("LIGH", "SNAM"): ("sound", ("SOUN",), "clear"),
    ("NPC_", "AI_A"): ("AI activate target", None, "drop"),
    ("CREA", "AI_A"): ("AI activate target", None, "drop"),
    ("NPC_", "AI_E"): ("AI escort target", _ACTORS, "drop"),
    ("CREA", "AI_E"): ("AI escort target", _ACTORS, "drop"),
    ("NPC_", "AI_F"): ("AI follow target", _ACTORS, "drop"),
    ("CREA", "AI_F"): ("AI follow target", _ACTORS, "drop"),
    ("NPC_", "CNAM"): ("class", ("CLAS",), "report"),
    ("NPC_", "RNAM"): ("race", ("RACE",), "report"),
    ("BODY", "FNAM"): ("race", ("RACE",), "report"),
    ("SNDG", "CNAM"): ("creature", ("CREA",), "report"),
    ("SNDG", "SNAM"): ("sound", ("SOUN",), "report"),
}
DANGLING_TAGS = frozenset(t for t, _s in DANGLING_FIELDS)

# A placed reference's fields that name a record: subrecord -> (label, record types or None for any object)
CELL_REF_FIELDS = {"ANAM": ("owner", _ACTORS), "CNAM": ("owner faction", ("FACT",)), "KNAM": ("key", None),
                   "TNAM": ("trap", None), "XSOL": ("soul", None)}


def dangling_field_id(tag, sub, data):
    """The id a DANGLING_FIELDS subrecord names: a fixed 32-byte name (NPCS, AI_A, a region's SNAM), the target
    of an escort or follow package (after its x, y, z and duration), else the whole string. Case and trailing
    spaces are kept: the engine keeps them too."""
    if sub in ("AI_E", "AI_F"):
        return cstr(data[14:46]) if len(data) >= 46 else ""
    if sub in ("NPCS", "AI_A") or (tag == "REGN" and sub == "SNAM"):
        return cstr(data[:32])
    return cstr(data)


def dangling_values(tag, body):
    """[(subrecord, id)] of the DANGLING_FIELDS a record holds, in their order."""
    return [(n, dangling_field_id(tag, n, d)) for n, d in iter_subs(body) if (tag, n) in DANGLING_FIELDS]


JUNKCELL_SUBTYPES = {"NAME", "DATA", "RGNN"}


def split_cell(body, off=0):
    """A CELL body as (head, persistent blocks, NAM0 data or None, temporary blocks). A block is a list
    of [name, data] from an FRMR (or an MVRF and its FRMR) up to the next one."""
    head, pers, temp = [], [], []
    nam0, block, in_temp = None, None, False
    for n, d in iter_subs(body, off):
        in_moved = block is not None and block[0][0] == "MVRF" and not any(x[0] == "FRMR" for x in block)
        if n == "MVRF" or (n == "FRMR" and not in_moved):
            if block is not None:
                (temp if in_temp else pers).append(block)
            block = [[n, d]]
        elif n == "NAM0":
            if block is not None:
                (temp if in_temp else pers).append(block)
            block, in_temp, nam0 = None, True, d
        elif block is not None:
            block.append([n, d])
        else:
            head.append([n, d])
    if block is not None:
        (temp if in_temp else pers).append(block)
    return head, pers, nam0, temp


def cell_head(body, off=0):
    """A CELL's settings (the subrecords before its references): {name: first value}."""
    hd = {}
    for n, d in split_cell(body, off)[0]:
        hd.setdefault(n, bytes(d))
    return hd


def block_key(block, masters_l, own):
    """(owner file, reference index) of a reference block, or None for a moved reference."""
    if block[0][0] != "FRMR" or len(block[0][1]) < 4:
        return None
    v = struct.unpack_from("<I", block[0][1])[0]
    k = v >> 24
    owner = own if k == 0 else (masters_l[k - 1] if k <= len(masters_l) else None)
    return (owner, v & 0xFFFFFF) if owner else None


def block_digest(block):
    return digest(*(n.encode("ascii") + struct.pack("<I", len(d)) + d for n, d in block[1:]))


def index_masters(needs, lookup):
    """Read each needed master once, keeping only what the plugins being cleaned can be compared to.
    needs: master lower -> (set of record ids, set of cell keys)."""
    recs, cells = {}, {}
    for m, (want_recs, want_cells) in needs.items():
        path = lookup.get(m)
        if not path:
            continue
        print(f"  indexing master {os.path.basename(path)}", file=sys.stderr)
        data = read_plugin_bytes(path)
        mmasters = [x.lower() for x in plugin_masters(data)]
        r, c = recs.setdefault(m, {}), cells.setdefault(m, {})
        for off, tag, flags, body in iter_records(data):
            if tag == "TES3":
                continue
            rid = record_id(tag, body)
            if rid is None:
                continue
            if rid in want_recs:
                r[rid] = (digest(body), flags)
            if tag == "CELL" and rid[1] in want_cells:
                _head, pers, _nam0, temp = split_cell(body, off)
                hd = cell_head(body, off)
                refs = {}
                for b in pers + temp:
                    bk = block_key(b, mmasters, m)
                    if bk:
                        refs[bk] = block_digest(b)
                c[rid[1]] = {"head": hd, "refs": refs}
    return recs, cells


def clean_cell(body, off, masters_l, own, infos, persistent):
    """Clean one CELL against its masters' versions. Returns (new body or None to delete, [what]).
    masters_l: the plugin's masters in MAST order (FRMR numbers count them); infos: the masters' versions of
    this cell in LOAD order. Each part is compared with the version that wins before this plugin (the last
    master that has it), never with just any master: a copy of an older master's value deliberately undoes
    a later master's change and must stay."""
    head, pers, nam0, temp = split_cell(body, off)
    what = []

    def keep(block):
        bk = block_key(block, masters_l, own)
        if bk is None or bk[0] == own:            # moved references and the plugin's own are kept
            return True
        obj = next((cstr(d) for n, d in block if n == "NAME"), "")
        if obj.lower() in persistent:            # tes3cmd: never clean instances of persistent objects
            return True
        dg = block_digest(block)
        winner = next((info["refs"][bk] for info in reversed(infos) if bk in info["refs"]), None)
        if winner == dg:
            what.append(f"duplicate object instance {obj} (#{bk[1]} from {bk[0]})")
            return False
        return True

    new_pers = [b for b in pers if keep(b)]
    new_temp = [b for b in temp if keep(b)]
    if nam0 is not None and len(new_temp) != len(temp) and len(nam0) >= 4:
        nam0 = struct.pack("<I", max(0, struct.unpack_from("<I", nam0)[0] - (len(temp) - len(new_temp))))

    dd = next((d for n, d in head if n == "DATA"), None)
    interior = dd is not None and len(dd) >= 4 and struct.unpack_from("<I", dd)[0] & 1
    if interior:
        ambi = next((d for n, d in head if n == "AMBI"), None)
        last_ambi = next((info["head"]["AMBI"] for info in reversed(infos) if "AMBI" in info["head"]), None)
        if ambi is not None and last_ambi == bytes(ambi):
            head = [x for x in head if x[0] != "AMBI"]
            what.append("redundant AMBI")
        wh = next((d for n, d in head if n == "WHGT"), None)
        if wh is not None and len(wh) >= 4:
            pw = struct.unpack_from("<f", wh)[0]
            for info in reversed(infos):            # the last master that sets a water height wins
                mw = info["head"].get("WHGT")
                mi = info["head"].get("INTV")   # Morrowind.esm keeps some water heights in INTV
                mval = (struct.unpack_from("<f", mw)[0] if mw and len(mw) >= 4 else
                        struct.unpack_from("<i", mi)[0] if mi and len(mi) >= 4 else None)
                if mval is None:
                    continue
                if pw == mval:
                    head = [x for x in head if x[0] != "WHGT"]
                    what.append("redundant WHGT")
                break

    n_subs = len(head) + sum(len(b) for b in new_pers + new_temp) + (1 if nam0 is not None else 0)
    if n_subs < 4 and all(n in JUNKCELL_SUBTYPES for n, _d in head) and not new_pers and not new_temp:
        last = infos[-1] if infos else None             # the master version this cell overrides
        if last is not None and all(last["head"].get(n) == bytes(d) for n, d in head):
            return None, what + ["junk cell (nothing new compared to its master)"]
    if not what:
        return body, []
    out = head + [x for b in new_pers for x in b]
    if nam0 is not None:
        out.append(["NAM0", nam0])
        out += [x for b in new_temp for x in b]
    return b"".join(pack_sub(n, d) for n, d in out), what


def cell_owner_keys(tag, body):
    """The cell keys (cell_key form) a LAND or PGRD record belongs to, for keeping an empty CELL record
    that carries landscape or a pathgrid: LAND's INTV grid; PGRD's DATA grid and NAME (interior cell)."""
    out = set()
    if tag == "LAND":
        iv = first_sub(body, b"INTV")
        if iv is not None and len(iv) >= 8:
            out.add(("e",) + struct.unpack_from("<ii", iv))
    elif tag == "PGRD":
        d = first_sub(body, b"DATA")
        if d is not None and len(d) >= 8:
            out.add(("e",) + struct.unpack_from("<ii", d))
        nm = first_sub(body, b"NAME")
        if nm is not None and cstr(nm):
            out.add(("i", cstr(nm).lower()))
    return out


def empty_cell(body, off=0):
    """True when a CELL body holds no references at all (no persistent or temporary blocks, and no NAM0
    count): the TESTool 'empty cell' check."""
    _head, pers, nam0, temp = split_cell(body, off)
    if pers or temp:
        return False
    return nam0 is None or len(nam0) < 4 or struct.unpack_from("<I", nam0)[0] == 0


SPEAKER_SUBS = {"ONAM": "speaker", "RNAM": "race", "CNAM": "class", "FNAM": "faction", "ANAM": "cell",
                "DNAM": "PC faction"}

COND_KINDS = {"4": "journal", "5": "item", "6": "dead", "7": "not id", "8": "not faction", "9": "not class",
              "A": "not race", "B": "not cell"}


SCRIPT_CELL_RE = re.compile(r'\b(GetPCCell|PositionCell|PlaceItemCell|AIFollowCell|AIEscortCell|CenterOnCell|COC)\b'
                            r'[^"\n;]*"([^"\n]+)"', re.I)


def script_cell_refs(text):
    """(function, cell name) pairs from a script source that look a cell up by name."""
    out = []
    for line in text.splitlines():
        code = line.split(";", 1)[0]
        for mo in SCRIPT_CELL_RE.finditer(code):
            cell = mo.group(2).strip()
            if mo.group(1).lower() == "placeitemcell":     # PlaceItemCell "obj" "cell" ...
                m2 = re.match(r'\s*,?\s*"([^"\n]+)"', code[mo.end():])
                if not m2:
                    continue
                cell = m2.group(1).strip()
            if cell:
                out.append((mo.group(1), cell))
    return out


def plugin_cell_names_used(data):
    """Lowercase cell names a plugin's dialogue or scripts look up by name: INFO cell filters (ANAM),
    'not cell' conditions (SCVR 'B'), and script cell functions. A CELL record whose name one of these uses
    is not junk: without it the game warns 'Cell not found', or a script stops with 'Unable to find cell id'."""
    names = set()
    for off, tag, _flags, body in iter_records(data):
        if tag == "INFO":
            for n, d in iter_subs(body, off):
                if n == "ANAM":
                    v = cstr(d).strip().lower()
                    if v:
                        names.add(v)
                elif n == "SCVR":
                    raw = d.decode(_T.ENC, MW_ERRORS)
                    if len(raw) > 5 and raw[1] == "B":
                        v = raw[5:].split("\0")[0].strip().lower()
                        if v:
                            names.add(v)
        elif tag == "SCPT":
            tx = first_sub(body, b"SCTX")
            if tx:
                for _func, cell in script_cell_refs(tx.decode(_T.ENC, MW_ERRORS)):
                    names.add(cell.lower())
    return names


def plugin_references(data):
    """What a dialogue plugin's responses refer to: [(kind, name)]. Cells are matched by prefix."""
    refs = []
    for off, tag, flags, body in iter_records(data):
        if tag != "INFO":
            continue
        for n, d in iter_subs(body, off):
            if n in SPEAKER_SUBS:
                v = cstr(d)
                if v and not (n == "FNAM" and v.upper() == "FFFF"):
                    refs.append((SPEAKER_SUBS[n], v))
            elif n == "SCVR" and len(d) > 5:
                kind = COND_KINDS.get(chr(d[1]))
                v = d[5:].decode(_T.ENC, MW_ERRORS).split("\0")[0]
                if kind and v:
                    refs.append((kind, v))
    return refs


def unresolved_refs(refs, known, cells, topics):
    """The references that nothing defines: (kind, name) -> count."""
    miss = Counter()
    for kind, name in refs:
        low = name.lower()
        if kind in ("cell", "not cell"):
            ok = low in cells or any(c.startswith(low) for c in cells)
        elif kind == "journal":
            ok = low in topics
        elif kind in ("faction", "not faction", "PC faction"):
            ok = low in known["FACT"]
        elif kind in ("class", "not class"):
            ok = low in known["CLAS"]
        elif kind in ("race", "not race"):
            ok = low in known["RACE"]
        else:
            ok = low in known["*"]
        if not ok:
            miss[(kind, name)] += 1
    return miss


def defined_names(data):
    """IDs, cell names and topic names a plugin defines (for treating merge inputs as known)."""
    ids, cells, topics = defaultdict(set), set(), set()
    for off, tag, flags, body in iter_records(data):
        if tag == "TES3":
            continue
        if tag == "DIAL":
            nm = first_sub(body, b"NAME")
            if nm is not None:
                topics.add(cstr(nm).lower())
            continue
        if tag == "CELL":
            nm = first_sub(body, b"NAME")
            if nm is not None and cstr(nm):
                cells.add(cstr(nm).lower())
            continue
        rid = record_id(tag, body)
        if rid and isinstance(rid[1], str):
            ids[tag].add(rid[1])
            ids["*"].add(rid[1])
    return ids, cells, topics


def remap_frmr(v, masters_from, merged_index, own_map, own_counter):
    """An FRMR/MVRF value from one input, re-expressed for the merged plugin."""
    k, ref = v >> 24, v & 0xFFFFFF
    if k == 0:                                         # the input's own reference: give it a new number
        if ref not in own_map:
            own_counter[0] += 1
            own_map[ref] = own_counter[0]
        return own_map[ref], ("own", own_map[ref])
    if k > len(masters_from):
        return None, None
    m = masters_from[k - 1].lower()
    return (merged_index[m] << 24) | ref, (m, ref)


def parse_levlist(tag, body):
    """(flags, chance none, [(element id, level)]) of a LEVC/LEVI record."""
    flags, chance, entries, cur = 0, 0, [], None
    elem = b"CNAM" if tag == "LEVC" else b"INAM"
    for n, d in iter_subs(body):
        nb = n.encode("ascii")
        if nb == b"DATA" and len(d) >= 4:
            flags = struct.unpack_from("<I", d)[0]
        elif nb == b"NNAM" and len(d) >= 1:
            chance = d[0]
        elif nb == elem:
            cur = cstr(d)
        elif nb == b"INTV" and cur is not None and len(d) >= 2:
            entries.append((cur, struct.unpack_from("<H", d)[0]))
    return flags, chance, entries


def merge_levlist(tag, defs, known=None, masters_of=None):
    """Merge the definitions [(plugin, body, deleted)] of one leveled list, in load order. Start from the
    first; each later definition's changes are measured against the version it was made from - the latest
    earlier definition by one of its masters (masters_of(plugin) -> lowercase names of all its masters,
    masters' masters included), else the first - and applied: (id, level) entries it adds or whose count it
    changes, and (id, level) entries it removed. Another mod's copy of the same item at a different level
    stays. Flags and chance-none come from the last definition that changed them. Without masters_of every
    definition is measured against the first (tes3cmd's merge)."""
    levlist, casing = {}, {}
    parsed = []
    for plugin, body, _deleted in defs:
        f, c, entries = parse_levlist(tag, body)
        cur = Counter()
        for eid, lvl in entries:
            cur[(eid.lower(), lvl)] += 1
            casing[eid.lower()] = eid
        parsed.append(((plugin or "").lower(), f, c, cur))
    flags, chance = parsed[0][1], parsed[0][2]
    levlist = dict(parsed[0][3])
    for k in range(1, len(parsed)):
        plugin, f, c, cur = parsed[k]
        base = 0
        if masters_of is not None:
            mine = masters_of(plugin)
            base = next((j for j in range(k - 1, -1, -1) if parsed[j][0] in mine), 0)
        _pp, pf, pc, par = parsed[base]
        for key, n in cur.items():                   # additions and changes
            if par.get(key) != n:
                levlist[key] = n
        for key in par:                              # this (id, level) only; other levels of the id stay
            if key not in cur:
                levlist.pop(key, None)
        if f != pf:
            flags = f
        if c != pc:
            chance = c
    if known is not None:                            # an entry no active plugin defines: the game can't find it
        levlist = {k: n for k, n in levlist.items() if k[0] in known}
    out = sorted(((lvl, eid) for (eid, lvl), n in levlist.items() for _ in range(n)))
    elem = "CNAM" if tag == "LEVC" else "INAM"
    name = cstr(first_sub(defs[-1][1], b"NAME"))
    subs = [pack_sub("NAME", name.encode(_T.ENC, MW_ERRORS) + b"\0"), pack_sub("DATA", struct.pack("<I", flags)),
            pack_sub("NNAM", bytes([chance])), pack_sub("INDX", struct.pack("<I", len(out)))]
    for lvl, eid in out:
        subs += [pack_sub(elem, casing[eid].encode(_T.ENC, MW_ERRORS) + b"\0"), pack_sub("INTV", struct.pack("<H", lvl))]
    nb = b"".join(subs)
    return tag.encode("ascii") + struct.pack("<III", len(nb), 0, 0) + nb, len(out)


MERGE_GROUPS = {
    "NPC_": {"AI_W": "AI", "AI_T": "AI", "AI_F": "AI", "AI_E": "AI", "AI_A": "AI", "CNDT": "AI",
             "DODT": "TRAVEL", "DNAM": "TRAVEL"},
    "CREA": {"AI_W": "AI", "AI_T": "AI", "AI_F": "AI", "AI_E": "AI", "AI_A": "AI", "CNDT": "AI",
             "DODT": "TRAVEL", "DNAM": "TRAVEL"},
    "ARMO": {"INDX": "PARTS", "BNAM": "PARTS", "CNAM": "PARTS"},
    "CLOT": {"INDX": "PARTS", "BNAM": "PARTS", "CNAM": "PARTS"},
}

MERGE_LISTS = {"NPCO": lambda d: cstr(d[4:36]).lower() if len(d) >= 36 else None,      # inventory, by item
               "NPCS": lambda d: cstr(d).lower()}                                       # spells, by spell


def merge_fields(tag, body):
    """A record as [(field, value)] in order. A field is a subrecord, or a run of related ones (AI packages,
    travel destinations, body parts, repeated subrecords) kept as one value; inventory and spell lists are
    {(key, occurrence): data} so each entry merges on its own (an item listed twice is two entries)."""
    groups = MERGE_GROUPS.get(tag, {})
    out, idx = [], {}
    seen_keys = Counter()
    prev = None
    for n, d in iter_subs(body):
        if n in MERGE_LISTS:
            k = MERGE_LISTS[n](d)
            if k is not None:
                seen_keys[(n, k)] += 1
                k = (k, seen_keys[(n, k)])
            if n not in idx:
                idx[n] = len(out)
                out.append([n, {}])
            if k is not None:
                out[idx[n]][1][k] = d
            prev = n
            continue
        g = groups.get(n, n)
        if g == prev and g in idx:                  # continuing a run
            out[idx[g]][1].append((n, d))
            continue
        if g in idx:                                # the same field again later: still one value
            out[idx[g]][1].append((n, d))
        else:
            idx[g] = len(out)
            out.append([g, [(n, d)]])
        prev = g
    return out


MERGE_REF_FIELDS = {"SCRI": None, "ENAM": ("ARMO", "CLOT", "WEAP", "BOOK"), "RNAM": ("NPC_",), "CNAM": ("NPC_",),
                    "ANAM": ("NPC_",), "BNAM": ("NPC_",), "KNAM": ("NPC_",)}

MERGE_FILE_FIELDS = {"MODL": "mesh", "ITEX": "icon"}

NPC_AUTOCALC = 0x10


def _same_field(tag, f, a, b):
    """Equal, ignoring the unused bytes of an auto-calculated NPC's 12-byte NPDT (Morrowind.esm has junk there;
    a mod saving them as zeros hasn't changed the NPC's stats)."""
    if a == b:
        return True
    if tag == "NPC_" and f == "NPDT" and a and b and len(a) == len(b) == 1:
        x, y = a[0][1], b[0][1]
        return len(x) == len(y) == 12 and x[:5] == y[:5] and x[8:] == y[8:]
    return False


NPC_FEMALE = 0x1
NPC_LOOK = ("RNAM", "BNAM", "KNAM")      # race, head, hair: one linked group with the female flag

# Equipment slots, from the CLOT CTDT / ARMO AODT type: items sharing a slot can't both be worn.
# Rings (two slots) and anything else are never listed here, so they are never de-duplicated.
CLOT_SLOTS = {0: "pants", 1: "shoes", 2: "shirt", 3: "belt", 4: "robe", 5: "right glove", 6: "left glove",
              7: "skirt", 9: "amulet"}
ARMO_SLOTS = {0: "helmet", 1: "cuirass", 2: "left pauldron", 3: "right pauldron", 4: "greaves", 5: "boots",
              6: "left gauntlet", 7: "right gauntlet", 8: "shield", 9: "left bracer", 10: "right bracer"}


def equip_slot(tag, body):
    """The slot a CLOT or ARMO record fills (a string), or None for a ring, another record or an unreadable one."""
    if tag not in ("CLOT", "ARMO"):
        return None
    d = first_sub(body, b"CTDT" if tag == "CLOT" else b"AODT")
    if d is None or len(d) < 4:
        return None
    return (CLOT_SLOTS if tag == "CLOT" else ARMO_SLOTS).get(struct.unpack_from("<i", d)[0])


def _look_of(f):
    """One NPC version's appearance as compared by the merge: race, head, hair (lowercase) and the female flag."""
    def name(k):
        v = f.get(k)
        return cstr(v[0][1]).lower() if v else None
    fl = f.get("FLAG")
    female = bool(struct.unpack_from("<I", fl[0][1])[0] & NPC_FEMALE) if fl and len(fl[0][1]) >= 4 else None
    return tuple(name(k) for k in NPC_LOOK) + (female,)


def _head_hair_defined(look, defined):
    """True if this version's head and hair are ids some active plugin defines (or defined is not in use)."""
    return defined is None or all(n is None or n == "" or n in defined for n in look[1:3])


def _set_head_hair(merged, src):
    """Copy only head and hair from version `src` into `merged`. Race and the female flag stay as merged."""
    for k in ("BNAM", "KNAM"):
        if src.get(k) is None:
            merged.pop(k, None)
        else:
            merged[k] = src[k]


def _fitting_look(fields, race, female, defined, look_ok):
    """The last version whose head and hair fit `race` and `female`. With look_ok, that is the BODY-parts
    check; without it, the version's own race and female flag have to match. Versions that name a head or
    hair no active plugin defines are skipped. None if no version fits."""
    src = None
    for f in fields:
        look = _look_of(f)
        if not _head_hair_defined(look, defined):
            continue
        if look_ok is not None:
            ok = look_ok(race, look[1], look[2], female)
        else:
            ok = look[0] == race and (female is None or look[3] == female)
        if ok:
            src = f
    return src


def dedupe_equipment(inv, origin, held, slot_of):
    """The merged inventory {(item, n): data} without items that only the merge put into the same equipment slot.
    origin[(item, n)] is the version index that last added or changed the entry (0: the original); held is one
    set of item ids per version. Two items in one slot are kept when a single plugin's version already lists
    both (its author meant it: an NPC with two outfits). Otherwise the one the later plugin added stays, and
    an earlier plugin's item for that slot goes (a later plugin that replaces the outfit wins, so the NPC
    doesn't carry both pants). Items that aren't wearable, rings and unknown ids are never touched."""
    by_slot = defaultdict(set)
    for item, _n in inv:
        s = slot_of(item)
        if s:
            by_slot[s].add(item)
    drop = set()
    for _s, items in by_slot.items():
        if len(items) < 2:
            continue
        rank = {i: max(origin.get(e, 0) for e in inv if e[0] == i) for i in items}
        kept = []
        for i in sorted(items, key=lambda x: (-rank[x], x)):
            if not kept or any(i in h and k in h for h in held for k in kept):
                kept.append(i)
            else:
                drop.add(i)
    return {e: d for e, d in inv.items() if e[0] not in drop}


def merge_object(tag, versions, parent_of, known, defined=None, file_ok=None, slot_of=None, look_ok=None):
    """versions: [(plugin index, body)] in load order. parent_of(k) -> the version index plugin k's changes
    are measured against (its masters' latest, else the first). Returns the merged body, or None if the
    last version already has every change. An NPC's race, head, hair and female flag are checked as a look:
    when merging them one by one gives a look no plugin has, and the head or hair belongs to another race or
    sex, the race (and female flag) from the last plugin that changed them is kept, and head and hair come
    from the last version whose parts fit that race and sex. look_ok(race, head, hair, female) says whether
    a look fits the body parts (None: a version fits when its own race and female flag match). slot_of(item
    id) -> an equipment slot or None lets the merged inventory drop a second item for a slot
    (dedupe_equipment)."""
    parsed = [merge_fields(tag, b) for _i, b in versions]
    fields = [dict(p) for p in parsed]
    orders = [[f for f, _v in p] for p in parsed]
    merged = {f: (dict(v) if isinstance(v, dict) else v) for f, v in fields[0].items()}
    origin, look_from = {}, None
    for k in range(1, len(versions)):
        cur, par = fields[k], fields[parent_of(k)]
        if tag == "NPC_" and _look_of(cur) != _look_of(par):
            look_from = k
        for f in set(cur) | set(par):
            a, b = par.get(f), cur.get(f)
            if f in MERGE_LISTS:
                a, b = a or {}, b or {}
                m = merged.setdefault(f, {})
                for e in set(a) | set(b):
                    if a.get(e) != b.get(e):
                        if e in b:
                            m[e] = b[e]
                            if f == "NPCO":
                                origin[e] = k
                        else:
                            m.pop(e, None)
            elif not _same_field(tag, f, a, b):
                if b is None:
                    merged.pop(f, None)
                else:
                    merged[f] = b
    last = fields[-1]
    if look_from is not None:                        # incoherent look: race wins, fitting head and hair
        mine = _look_of(merged)
        if not any(_look_of(f) == mine for f in fields) and (look_ok is None or not look_ok(*mine)):
            src = _fitting_look(fields, mine[0], mine[3], defined, look_ok)
            if src is not None:
                _set_head_hair(merged, src)
    if defined is not None:                          # a field naming something no active plugin has (a script, a
        for f, tags in MERGE_REF_FIELDS.items():     # race...): the last version's value, as the game had it
            if tags is not None and tag not in tags:
                continue
            v = merged.get(f)
            if v is None or v == last.get(f):
                continue
            ref = cstr(v[0][1]).lower() if v else ""
            if ref and ref not in defined:
                if last.get(f) is None:
                    merged.pop(f, None)
                else:
                    merged[f] = last[f]
    if file_ok is not None:                          # a model or icon that wouldn't load (missing, not a real
        for f, kind in MERGE_FILE_FIELDS.items():    # model file, or an empty "hide it" model): the last version's
            v = merged.get(f)
            if v is None or v == last.get(f) or not v:
                continue
            path = cstr(v[0][1])
            if path.strip() and not file_ok(kind, path):
                if last.get(f) is None:
                    merged.pop(f, None)
                else:
                    merged[f] = last[f]
    for f in MERGE_LISTS:                            # entries for things no active plugin defines: left out
        if f in merged and known is not None:
            merged[f] = {e: d for e, d in merged[f].items() if e[0] in known or e in (last.get(f) or {})}
    if tag == "NPC_" and slot_of is not None and merged.get("NPCO"):
        merged["NPCO"] = dedupe_equipment(merged["NPCO"], origin, [{e[0] for e in f.get("NPCO", {})} for f in fields],
                                          slot_of)
    if tag == "NPC_" and merged.get("NPDT") and merged.get("FLAG"):    # stats and the auto-calculate flag from
        npdt, (fn, fd) = merged["NPDT"][0][1], merged["FLAG"][0]        # different mods: the flag follows the stats
        if len(fd) >= 4 and len(npdt) in (12, 52):
            fl = struct.unpack_from("<I", fd)[0]
            fl = fl | NPC_AUTOCALC if len(npdt) == 12 else fl & ~NPC_AUTOCALC
            merged["FLAG"] = [(fn, struct.pack("<I", fl) + fd[4:])]
    order = list(orders[-1])
    for o in reversed(orders[:-1]):
        for i, f in enumerate(o):
            if f in order:
                continue
            before = next((g for g in reversed(o[:i]) if g in order), None)
            order.insert(order.index(before) + 1 if before else 0, f)
    out = []
    for f in order:
        v = merged.get(f)
        if v is None:
            continue
        if f in MERGE_LISTS:
            seen = last.get(f) or {}
            keys = [e for e in seen if e in v] + sorted(e for e in v if e not in seen)     # same bytes every run
            out += [pack_sub(f, v[e]) for e in keys]
        else:
            out += [pack_sub(n, d) for n, d in v]
    body = b"".join(out)
    return None if body == versions[-1][1] else body


def land_heights(vhgt):
    """A LAND record's VHGT as 65 x 65 heights in game units (row by row, south to north)."""
    if not vhgt or len(vhgt) < 4 + 65 * 65:
        return None
    off = struct.unpack_from("<f", vhgt)[0]
    d = struct.unpack_from("<4225b", vhgt, 4)
    h = [0.0] * 4225
    row = off
    for y in range(65):
        row += d[y * 65]
        col = row
        h[y * 65] = col
        for x in range(1, 65):
            col += d[y * 65 + x]
            h[y * 65 + x] = col
    return [v * 8.0 for v in h]


def height_at(h, g, x, y):
    """The land's height at (x, y) in cell g (bilinear between the 128-unit vertices)."""
    if h is None:
        return None
    lx = min(max((x - g[0] * 8192) / 128.0, 0.0), 64.0)
    ly = min(max((y - g[1] * 8192) / 128.0, 0.0), 64.0)
    x0, y0 = min(int(lx), 63), min(int(ly), 63)
    fx, fy = lx - x0, ly - y0
    a, b = h[y0 * 65 + x0], h[y0 * 65 + x0 + 1]
    c, d = h[(y0 + 1) * 65 + x0], h[(y0 + 1) * 65 + x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy
