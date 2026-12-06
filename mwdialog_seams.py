"""Terrain seams: where two neighbouring exterior cells' land (the versions in use) don't share their edge heights,
the game shows a gap or a cliff along the cell border. Cell Fixes closes them:
  1. a cell whose last plugin's land leaves a seam, but whose land from an earlier plugin meets all four
     neighbours, gets that earlier land back (the last plugin was made against other land);
  2. any seam left: the side from the plugin that loads later (either side, when one plugin made both) takes the
     neighbour's edge heights, blended back into the cell over enough vertices for the height format.
Objects standing on changed land move with it (Cell Fixes' reshaped-land step). Heights are 65 x 65 lists,
row by row from the south, in game units. See docs/dev/No-Pack/SEAMS_PLAN.md."""
import math
import struct

SEAM_INVISIBLE = 8           # one VHGT height step: rounding, not a seam
STEP = 127 * 8               # the most one vertex may rise over the next (int8 deltas, 8 units each)
MIN_BAND = 8                 # vertices the blend reaches into the cell at least (1024 units)
MAX_SEAM = 2048              # wider than this, a plugin was made for other land: not a seam to blend
SIDES = {"E": (1, 0, "W"), "W": (-1, 0, "E"), "N": (0, 1, "S"), "S": (0, -1, "N")}


def edge(h, side):
    if side == "E":
        return [h[r * 65 + 64] for r in range(65)]
    if side == "W":
        return [h[r * 65] for r in range(65)]
    return h[64 * 65:] if side == "N" else h[:65]


def gap(a, b):
    """(largest difference, highest point) of two matching edges."""
    return max(abs(p - q) for p, q in zip(a, b)), max(max(a), max(b))


def visible(d, top):
    return d > SEAM_INVISIBLE and top >= 0


def neighbours(g):
    for side, (dx, dy, other) in SIDES.items():
        yield side, (g[0] + dx, g[1] + dy), other


def restorations(versions, now):
    """grid -> index into versions[grid] of an earlier land to use. versions: grid -> [heights or None] in load
    order (the last is in use); now: grid -> heights in use. A cell qualifies when its land in use leaves a
    visible seam and an earlier, different land meets every neighbour within SEAM_INVISIBLE. Two touching cells
    are never both changed (each was judged against the other's land in use)."""
    out = {}
    for g, vs in versions.items():
        h = now.get(g)
        if h is None or len(vs) < 2:
            continue
        nb = [(edge(now[n], o), side) for side, n, o in neighbours(g) if now.get(n) is not None]
        if not any(visible(*gap(edge(h, side), e)) for e, side in nb):
            continue
        for i in range(len(vs) - 2, -1, -1):
            old = vs[i]
            if old is not None and old != h and all(gap(edge(old, side), e)[0] <= SEAM_INVISIBLE for e, side in nb):
                out[g] = i
                break
    for g in sorted(out):
        if g in out and any(n in out for _s, n, _o in neighbours(g)):
            for _s, n, _o in neighbours(g):
                out.pop(n, None)
    return out


def seams(now):
    """[(grid, side, neighbour, largest difference)] for every visible seam between two cells in `now` (E and N
    sides only, so each shared edge is listed once)."""
    out = []
    for g in sorted(now):
        for side in ("E", "N"):
            n = (g[0] + 1, g[1]) if side == "E" else (g[0], g[1] + 1)
            if now.get(n) is None or now[g] is None:
                continue
            d, top = gap(edge(now[g], side), edge(now[n], SIDES[side][2]))
            if visible(d, top):
                out.append((g, side, n, d))
    return out


# a side's two ends, as the grid corner each is at: corner (x, y) is the south-west vertex of cell (x, y)
_ENDS = {"S": ((0, 0), (1, 0)), "N": ((0, 1), (1, 1)), "W": ((0, 0), (0, 1)), "E": ((1, 0), (1, 1))}
_AT = {(0, 0): 0, (1, 0): 64, (0, 1): 64 * 65, (1, 1): 64 * 65 + 64}     # corner offset -> vertex index


def _ends(g, side):
    return tuple((g[0] + dx, g[1] + dy) for dx, dy in _ENDS[side])


def repair(now, rank, versions=None, max_seam=MAX_SEAM):
    """One pass over every visible seam. now: grid -> heights in use; rank: grid -> load index of that land;
    versions: grid -> [heights or None] in load order, for restorations(). Returns (new, restored, left):
      new:      grid -> heights for every cell that changes (restored or reshaped)
      restored: grids given an earlier plugin's land back
      left:     [(grid, neighbour, difference, why)] seams not closed ("too big", "too steep")
    Each seam is decided once: the later-loading side gives way to the other's edge. Each grid corner on such an
    edge is decided once: the height of a cell there that gives way on neither of its edges at that corner (the
    earliest-loading one; if every cell there gives way, the earliest-loading of all), and every cell around it
    reaches that height. Each changed cell is then reshaped once toward all four of its final edges, which agree
    with its neighbours' by construction, so no corner reopens."""
    orig, now = now, dict(now)
    restored = restorations(versions, now) if versions else {}
    restored = {g: i for g, i in restored.items()     # an earlier land that far off undoes the plugin's own work
                if max(abs(a - b) for a, b in zip(versions[g][i], now[g])) <= max_seam}
    for g, i in restored.items():
        now[g] = versions[g][i]
    giving, left = {}, []                         # grid -> {side: the edge it must take}
    for a, side, b, d in seams(now):
        if d > max_seam:
            left.append((a, b, d, "too big"))
            continue
        other = SIDES[side][2]
        if rank[a] > rank[b]:
            giving.setdefault(a, {})[side] = edge(now[b], other)
        else:                                     # b loads later (or the same plugin: north/east gives way)
            giving.setdefault(b, {})[other] = edge(now[a], side)
    corner = {}
    for g, sides in sorted(giving.items()):
        for side in sides:
            for k in _ends(g, side):
                if k in corner:
                    continue
                around = [((k[0] - dx, k[1] - dy), _AT[(dx, dy)]) for dx, dy in _AT
                          if now.get((k[0] - dx, k[1] - dy)) is not None]
                givers = [now[c][i] for c, i in around if any(k in _ends(c, s) for s in giving.get(c, ()))]
                near = [(c, i) for c, i in around if all(abs(now[c][i] - v) <= max_seam for v in givers)]
                firm = [(c, i) for c, i in near if not any(k in _ends(c, s) for s in giving.get(c, ()))]
                if near:                          # never a height from across a seam too big to blend
                    c, i = min(firm or near, key=lambda ci: (rank[ci[0]], ci[0]))
                    corner[k] = now[c][i]
    touched = set(giving) | {(k[0] - dx, k[1] - dy) for k in corner for dx, dy in _AT}
    new = {g: now[g] for g in restored}
    for g in sorted(touched):
        h = now.get(g)
        if h is None:
            continue
        corr = {}
        for side in SIDES:
            mine = edge(h, side)
            base = giving.get(g, {}).get(side, mine)
            s, e = _ends(g, side)
            ds = corner[s] - base[0] if s in corner else 0.0
            de = corner[e] - base[64] if e in corner else 0.0
            c = [b + ds + (de - ds) * i / 64.0 - m for i, (b, m) in enumerate(zip(base, mine))]
            if any(abs(v) >= 0.5 for v in c):
                corr[side] = c
        if not corr:
            continue
        if max(abs(v) for c in corr.values() for v in c) > max_seam:
            for side in giving.get(g, ()):
                left.append((g, (g[0] + SIDES[side][0], g[1] + SIDES[side][1]), None, "too big"))
            continue
        out = blend(h, corr)
        if out is None:
            for side in giving.get(g, ()):
                left.append((g, (g[0] + SIDES[side][0], g[1] + SIDES[side][1]), None, "too steep"))
            continue
        new[g] = out
    # a cell left as it was (too steep, too big) may not take the corner its neighbours were shaped to: a change
    # that opens a seam the land in use didn't have is dropped, until none does
    was = {frozenset((a, b)) for a, _s, b, _d in seams(orig)}
    while True:
        after = dict(orig)
        after.update(new)
        opened = [(a, b, d) for a, _s, b, d in seams(after) if frozenset((a, b)) not in was]
        if not opened:
            break
        for a, b, d in opened:
            for g in (a, b):
                if g in new:
                    del new[g]
                    restored.pop(g, None)
                    left.append((g, b if g == a else a, d, "its neighbour can't change"))
    listed = {frozenset((a, b)) for a, b, _d, _w in left if b is not None}
    left += [(a, b, d, "a corner it shares can't change") for a, _s, b, d in seams(after)
             if frozenset((a, b)) not in listed]
    return new, set(restored), left


def blend(h, corr):
    """h moved by each side's edge corrections (side -> 65 values; a side not given stays as it is), fading into
    the cell over a band wide enough for the slope the height format allows; None if it can't be encoded. The
    corrections must agree where two sides meet (a corner)."""
    big = max(abs(v) for c in corr.values() for v in c)
    band = max(MIN_BAND, math.ceil(big / (STEP * 0.75)) + 1)
    while True:
        band = min(band, 64)
        new = _blend(h, corr, band)
        if encodable(new):
            return new
        if band == 64:
            return None
        band *= 2


def encodable(h):
    """No vertex rises over the one before it (along a row, or down the first column) by more than an int8 step."""
    lim = STEP - 8
    return all(abs(h[y * 65 + x] - h[y * 65 + x - 1]) <= lim for y in range(65) for x in range(1, 65)) and \
        all(abs(h[y * 65] - h[(y - 1) * 65]) <= lim for y in range(1, 65))


def _blend(h, corr, band):
    """Boolean sum (Coons patch) of the four sides' corrections, each fading to nothing `band` vertices in:
    on each side the result is exactly that side's correction, so pinned sides (none given) stay put."""
    zero = [0.0] * 65
    cs, cn, cw, ce = (corr.get(s, zero) for s in "SNWE")
    f = [max(0.0, 1.0 - d / band) for d in range(65)]
    new = list(h)
    for y in range(65):
        ws, wn = f[y], f[64 - y]
        cy0, cy64 = ws * cs[0] + wn * cn[0], ws * cs[64] + wn * cn[64]
        for x in range(65):
            ww, we = f[x], f[64 - x]
            new[y * 65 + x] += (ww * cw[y] + we * ce[y]) + (ws * cs[x] + wn * cn[x]) - (ww * cy0 + we * cy64)
    return new


def encode_vhgt(h, old_vhgt):
    """VHGT bytes for heights h (the old record's offset and trailing bytes kept), or None when a slope is too
    steep for int8 deltas."""
    off = struct.unpack_from("<f", old_vhgt)[0]
    q = [int(round(v / 8.0 - off)) for v in h]
    off, q = off + q[0], [v - q[0] for v in q]     # the first height in the offset: every other one stays exact
    d = []
    for y in range(65):
        for x in range(65):
            if x:
                v = q[y * 65 + x] - q[y * 65 + x - 1]
            else:
                v = q[y * 65] - (q[(y - 1) * 65] if y else 0)
            if not -128 <= v <= 127:
                return None
            d.append(v)
    return struct.pack("<f", off) + struct.pack("<4225b", *d) + old_vhgt[4 + 4225:]


def normals(h):
    """VNML bytes (65 x 65 x, y, z, int8) for heights h, as the CS makes them: the slope between neighbours."""
    out = bytearray()
    for y in range(65):
        for x in range(65):
            dx = h[y * 65 + min(x + 1, 64)] - h[y * 65 + max(x - 1, 0)]
            dy = h[min(y + 1, 64) * 65 + x] - h[max(y - 1, 0) * 65 + x]
            nx, ny, nz = -dx, -dy, 2 * 128.0
            k = 127.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            out += struct.pack("<3b", int(round(nx * k)), int(round(ny * k)), int(round(nz * k)))
    return bytes(out)


def wnam(old_wnam, old_h, h):
    """WNAM (the 9 x 9 world-map heights) moved by the land's change at each sample: the stored values don't
    follow one formula of the heights (the CS's own map data), so only the difference is applied (16 units each)."""
    v = list(struct.unpack_from("<81b", old_wnam))
    for y in range(9):
        for x in range(9):
            i = y * 8 * 65 + x * 8
            v[y * 9 + x] = max(-128, min(127, v[y * 9 + x] + int(round((h[i] - old_h[i]) / 16.0))))
    return struct.pack("<81b", *v) + old_wnam[81:]


def rebuilt_land(record, h, subs_of, pack_sub, old_h=None, tex=None):
    """A LAND record (16-byte header + body) with new heights (and normals, when it has them; the world-map
    heights moved with them when old_h, the heights it had, is given); None when the heights can't be encoded.
    tex: the land's texture numbers (VTEX: 0 the default, else its plugin's LTEX index + 1) -> the new plugin's;
    None when one of them has no entry. subs_of(body) -> [(name, data)]; pack_sub(name, data) -> bytes."""
    tag, size, unk, flags = struct.unpack_from("<4sIII", record)
    body = record[16:16 + size]
    subs = subs_of(body)
    out = []
    for name, data in subs:
        if name == "VHGT":
            data = encode_vhgt(h, data)
            if data is None:
                return None
        elif name == "VNML" and len(data) >= 65 * 65 * 3:
            data = normals(h) + data[65 * 65 * 3:]
        elif name == "WNAM" and old_h is not None and len(data) >= 81:
            data = wnam(data, old_h, h)
        elif name == "VTEX" and tex is not None and len(data) >= 512:
            v = struct.unpack_from("<256H", data)
            if any(t and t not in tex for t in v):
                return None
            data = struct.pack("<256H", *(tex[t] if t else 0 for t in v)) + data[512:]
        out.append(pack_sub(name, data))
    nb = b"".join(out)
    return tag + struct.pack("<III", len(nb), unk, flags) + nb
