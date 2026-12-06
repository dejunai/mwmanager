"""--sort: does a new load order change what --fix and --multipatch build? Only the order of two plugins that change
the same record (an object, a dialogue line, a cell's settings, one placed reference, land, a pathgrid) decides
which version wins. A sort that only swaps plugins with nothing in common, or with byte-identical copies of what
they share, builds the same patches, so the follow-up --fix --multipatch can be skipped."""
import hashlib

from mwdialog_records import block_key, split_cell
from mwdialog_tes3 import FormatError, iter_records, plugin_masters, record_id


def flipped_pairs(old, new):
    """[(a, b)]: a loaded before b in `old` and after it in `new`."""
    pos = {n: i for i, n in enumerate(new)}
    return [(a, b) for i, a in enumerate(old) for b in old[i + 1:] if pos[a] > pos[b]]


def record_digests(path, name):
    """{record key: digest} for one plugin; a cell's settings and each reference it places are keys of their own."""
    with open(path, "rb") as f:
        data = f.read()
    masters = [m.lower() for m in plugin_masters(data)]
    out = {}
    for off, tag, flags, body in iter_records(data):
        if tag == "TES3":
            continue
        rid = record_id(tag, body)
        if rid is None:
            continue
        if tag != "CELL":
            out[rid] = hashlib.md5(flags.to_bytes(4, "little") + body, usedforsecurity=False).digest()
            continue
        head, pers, _n0, temp = split_cell(body, off)
        out[rid] = hashlib.md5(repr(head).encode(), usedforsecurity=False).digest()
        for blk in pers + temp:
            bk = block_key(blk, masters, name.lower())
            if bk is not None:
                out[("REF", rid[1], bk)] = hashlib.md5(repr(blk).encode(), usedforsecurity=False).digest()
    return out


def clashes(old, new, paths):
    """[(a, b, [shared record keys that differ])] for each flipped pair that changes a winner; None when a plugin
    can't be read (then the order counts as changed)."""
    pairs = flipped_pairs(old, new)
    digests = {}
    for n in {x for p in pairs for x in p}:
        try:
            digests[n] = record_digests(paths[n], n)
        except (OSError, FormatError, KeyError):
            return None
    out = []
    for a, b in pairs:
        da, db = digests[a], digests[b]
        if len(da) > len(db):
            da, db = db, da
        diff = [k for k, v in da.items() if k in db and db[k] != v]
        if diff:
            out.append((a, b, diff))
    return out


def describe(keys, limit=3):
    """A short list of what two plugins both change, for the sort's output."""
    def cell(ck):
        return f"#{ck[1]},{ck[2]}" if ck[0] == "e" else f"'{ck[1]}'"
    names = []
    for k in keys[:limit]:
        if k[0] == "REF":
            names.append(f"a reference in {cell(k[1])}")
        elif k[0] == "CELL":
            names.append(f"cell {cell(k[1])}")
        else:
            names.append(f"{k[0]} {k[1]}")
    more = len(keys) - limit
    return ", ".join(names) + (f" and {more} more" if more > 0 else "")
