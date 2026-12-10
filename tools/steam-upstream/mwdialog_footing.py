"""mwdialog_footing.py - for --fix (Cell Fixes): people left over water because a later mod took away what they
stood on (a fisherman whose dock another mod rebuilt a little to the side, or a guard whose land another mod sank).
An NPC is moved only when the structure or land they were placed on is gone and only water is under them now: to
level footing of about the same height close by, else to the closest dry level footing within WIDE_REACH, so that
nobody (perhaps someone a quest needs) is left cut off on the seabed. When the land they stood on is in use
unchanged a few cells away (a mod moved the island), they go to the same spot there. Someone moved into another
cell is moved there (MVRF), as the CS does when a reference is dragged across a cell border.
Footing is worked out from the land heights and the collision triangles of the models.
The 4.0.0.2 model reading here also serves the Multipatch: a model's node tree (read_nif, skeleton) and a copy
with missing bones grafted (graft_bones), for beast-race NPCs whose pose model lacks the beast bones.
"""
from collections import defaultdict
import functools
import hashlib
import json
import math
import os
import re
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mwdialog_bsa import bsa_index  # noqa: E402
from mwdialog_records import height_at, land_heights, split_cell  # noqa: E402
from mwdialog_tes3 import FormatError, cstr, first_sub  # noqa: E402
from mwdialog_cellmods import FLOAT_ITEM_TAGS, FLOAT_TOLERANCE, float_items  # noqa: E402

RESCUE_DATA = "mwfloatfix_rescue.json"         # Data Files\MWSE\config\, read by the mwfloatfix MWSE mod

SUNK = -64.0                                    # lower than this under their feet, a person is in over the waist
REACH, RING_STEP = 128, 8                       # footing is looked for this far around, in rings this far apart
SAME_LEVEL = 64.0                               # new footing is at most this much above or below the old
WIDE_REACH, WIDE_STEP = 4096, 64                # then any dry footing this far around, across cell borders
CLIMB = 256.0                                   # out there, footing at most this much above or below the old first
SETTLE = 1024.0                                 # ...but footing at another height this much closer wins
SKY = 1e9
MOVE_CELLS = 16                                 # land a mod moved (an island set elsewhere) is looked for this far
LEVEL, STAND = 24.0, 24.0                       # footing: five probes this far apart, at most this uneven
FEET = 8.0                                      # what is right under someone: five probes this far apart
EYE = 64.0                                      # rays start this far over the feet
HEAD_ROOM = 128.0
UNREADABLE_NEAR = 1024.0                        # a model that can't be read this close: no telling what is there
NO_LAND = -2048.0                               # the game's ground in a cell without land

SUPPORT_TAGS = frozenset(("STAT", "ACTI", "CONT", "DOOR"))
STAND_ON_TAGS = frozenset(("STAT", "ACTI", "LAND"))     # not a crate or a door

BLOCK_RE = re.compile(rb"(?=([\x06-\x30]\x00\x00\x00)((?:Ni|RootCollisionNode|AvoidNode)[A-Za-z0-9]*))")
SHAPE = b"NiTriShape"
COLLISION_ROOT, AVOID = b"RootCollisionNode", b"AvoidNode"
NODE_TYPES = frozenset((b"NiNode", SHAPE, COLLISION_ROOT, AVOID, b"NiBSAnimationNode", b"NiBSParticleNode",
                        b"NiBillboardNode", b"NiCollisionSwitch", b"NiSwitchNode", b"NiLODNode"))
NO_COLLISION = (b"\x03\x00\x00\x00NCO", b"\x02\x00\x00\x00NC")


def nif_triangles(data, visible=False):
    """The triangles an actor stands on in a Morrowind model (RootCollisionNode's, where it has one), or None
    when the model can't be read. visible: the shown shapes instead, collision or not (what a placed object
    looks like: an oar marked no-collision still has a bottom to rest on a dock)."""
    try:
        return _triangles(data, visible)
    except (ValueError, IndexError, struct.error, RecursionError):
        return None


def _triangles(b, visible=False):
    def u32(p):
        return struct.unpack_from("<I", b, p)[0]
    count = u32(b.index(b"\n") + 5)
    blocks, after = [], None
    for found in BLOCK_RE.finditer(b):
        size, word = u32(found.start()), found.group(2)
        if size > len(word) or found.start() == after:
            continue                             # the latter: a node's name that is spelt like a type
        after = found.start() + 4 + size
        blocks.append((word[:size], after))
    if len(blocks) != count:
        raise ValueError("blocks not found")
    nodes = {}
    for i, (kind, p) in enumerate(blocks):
        if kind not in NODE_TYPES:
            continue
        p += 4 + u32(p) + 8                      # name, extra data, controller
        hidden = struct.unpack_from("<H", b, p)[0] & 1
        transform = struct.unpack_from("<13f", b, p + 2)
        p += 2 + 52 + 12                         # flags, transform, velocity
        p += 4 + 4 * u32(p)                      # properties
        p += 4 + (64 if u32(p) else 0)           # bounding box
        kids = struct.unpack_from("<i", b, p) if kind == SHAPE else struct.unpack_from(f"<{u32(p)}i", b, p + 4)
        nodes[i] = (kind, hidden, transform, kids)
    rooted = not visible and any(n[0] == COLLISION_ROOT for n in nodes.values())
    if not visible and not rooted and any(mark in b for mark in NO_COLLISION):
        return []
    out = []

    def walk(i, chain, solid):
        if i not in nodes:
            return
        kind, hidden, transform, kids = nodes[i]
        if kind == AVOID or (visible and kind == COLLISION_ROOT):
            return

        solid = solid or kind == COLLISION_ROOT
        chain = [transform] + chain
        if kind != SHAPE:
            for k in kids[:1] if kind in (b"NiSwitchNode", b"NiLODNode") else kids:
                walk(k, chain, solid)
            return
        if (rooted and not solid) or (not rooted and hidden) or not 0 <= kids[0] < len(blocks):
            return
        data_kind, p = blocks[kids[0]]
        if data_kind != b"NiTriShapeData":
            return
        n, has_vertices = struct.unpack_from("<HI", b, p)
        p += 6
        if not has_vertices:
            return
        vs = list(struct.iter_unpack("<3f", b[p:p + 12 * n]))
        p += 12 * n
        for tx, ty, tz, a, c, d, e, f, g, h, j, k, s in chain:
            vs = [(tx + s * (a * x + c * y + d * z), ty + s * (e * x + f * y + g * z),
                   tz + s * (h * x + j * y + k * z)) for x, y, z in vs]
        p += 4 + (12 * n if u32(p) else 0) + 16  # normals, bounding sphere
        p += 4 + (16 * n if u32(p) else 0)       # colours
        uv_sets, has_uv = struct.unpack_from("<HI", b, p)
        p += 6 + (8 * n * uv_sets if has_uv else 0)
        faces = struct.unpack_from("<H", b, p)[0]
        p += 6
        out.extend((vs[u], vs[v], vs[w]) for u, v, w in struct.iter_unpack("<3H", b[p:p + 6 * faces]))
    children = {k for n in nodes.values() if n[0] != SHAPE for k in n[3]}
    for i in nodes:
        if i not in children:
            walk(i, [], False)
    return out


def to_world(pos, scale):
    """A model point -> where it is in the world, for a reference at pos (x, y, z and its three rotations)."""
    x0, y0, z0, rx, ry, rz = pos
    ca, sa = math.cos(-rx), math.sin(-rx)
    cb, sb = math.cos(-ry), math.sin(-ry)
    cc, sc = math.cos(-rz), math.sin(-rz)

    def place(v):                                # about z, then y, then x, as the game turns a reference
        a, b, c = v[0] * scale, v[1] * scale, v[2] * scale
        a, b = a * cc - b * sc, a * sc + b * cc
        a, c = a * cb + c * sb, -a * sb + c * cb
        b, c = b * ca - c * sa, b * sa + c * ca
        return a + x0, b + y0, c + z0
    return place


class ModelShapes:
    """Each model's collision triangles, read once, and those of the placed models looked at."""

    def __init__(self, data_dir, archives):
        self.read = model_reader(data_dir, archives)
        self.triangles = functools.cache(self._triangles)
        self.radius = functools.cache(self._radius)
        self.placed = functools.cache(self._placed)
        self.digest = functools.cache(self._digest)

    def _digest(self, model):
        """The model's bytes as a hash ("" for none): a replacer swapped in changes it."""
        data = self.read(model)
        return "" if data is None else hashlib.sha1(data).hexdigest()

    def _triangles(self, model, visible=False):
        data = self.read(model)
        return None if data is None else nif_triangles(data, visible)

    def _radius(self, model):
        return max((math.hypot(*v) for t in self.triangles(model) or () for v in t), default=0.0)

    def _placed(self, pos, scale, model, visible=False):
        """(triangles in the world, their box), or None for nothing to stand on (visible: nothing shown)."""
        tris = self.triangles(model, visible)
        if not tris:
            return None
        place, at = to_world(pos, scale), {}
        for t in tris:
            for v in t:
                if v not in at:
                    at[v] = place(v)
        xs, ys, zs = zip(*at.values())
        return [(at[u], at[v], at[w]) for u, v, w in tris], (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

    def top(self, pos, scale, model):
        """The highest point of a placed model, or None when that can't be told."""
        tris = self.triangles(model) if model else None
        if not tris:
            return None
        place = to_world(pos, scale)
        return max(place(v)[2] for v in {v for t in tris for v in t})


def model_reader(data_dir, archives):
    """model path under Meshes -> its bytes or None: the loose file, else the last of the archives that has it."""
    packed = {}
    for bsa in archives:
        try:
            packed.update((name, (bsa, at)) for name, at in bsa_index(bsa).items() if name.startswith("meshes\\"))
        except (OSError, FormatError, struct.error):
            continue

    def read(model):
        try:
            with open(os.path.join(data_dir, "Meshes", model), "rb") as f:
                return f.read()
        except (OSError, ValueError):
            pass
        hit = packed.get("meshes\\" + model.replace("/", "\\").lower())    # archive names are lowercase
        if hit:
            try:
                with open(hit[0], "rb") as f:
                    f.seek(hit[1][0])
                    return f.read(hit[1][1])
            except OSError:
                pass
        return None
    return read


class Surfaces:
    """Placed models and the land: what is under a point."""

    def __init__(self, placed, land, shapes):
        self.land, self.shapes = land, shapes
        self.grid = defaultdict(list)
        self._floor_candidates = {}
        for p in placed:                         # (position and rotation, scale, model, object, record type)
            self.grid[(int(p[0][0] // 2048), int(p[0][1] // 2048))].append(p)

    def near(self, x, y):
        gx, gy = int(x // 2048), int(y // 2048)
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                yield from self.grid.get((gx + dx, gy + dy), ())

    def unreadable(self, x, y):
        return next((p[3] for p in self.near(x, y) if math.dist(p[0][:2], (x, y)) <= UNREADABLE_NEAR
                     and self.shapes.triangles(p[2]) is None), None)

    def _floor_placements(self, x, y):
        key = int(x // 2048), int(y // 2048)
        if key not in self._floor_candidates:
            xmin, ymin = key[0] * 2048, key[1] * 2048
            xmax, ymax = xmin + 2048, ymin + 2048
            candidates = []
            for placement in self.near(x, y):
                px, py, pz = placement[0][:3]
                reach = self.shapes.radius(placement[2]) * abs(placement[1])
                dx = max(xmin - px, px - xmax, 0)
                dy = max(ymin - py, py - ymax, 0)
                # Exclude only models too far from every point in this bucket.
                if dx ** 2 + dy ** 2 > reach * reach:
                    continue
                candidates.append((placement, px, py, pz, reach))
            self._floor_candidates[key] = candidates
        return self._floor_candidates[key]

    def floor(self, x, y, top, skip=None):
        """(height, object, record type) of the highest surface at (x, y) not above top. skip: (object, position) of
        a placement left out (an object is never the floor under itself)."""
        h = self.land(x, y)
        best = (h, "land", "LAND") if h <= top else (-math.inf, "", "")
        for p, px, py, pz, reach in self._floor_placements(x, y):
            if skip and p[3] == skip[0] and tuple(p[0]) == tuple(skip[1]):
                continue
            if (px - x) ** 2 + (py - y) ** 2 > reach * reach or pz - reach > top or pz + reach < best[0]:
                continue                         # too far to matter: not worth placing its triangles
            built = self.shapes.placed(*p[:3])
            if built is None:
                continue
            tris, (x1, x2, y1, y2, z1, z2) = built
            if x < x1 or x > x2 or y < y1 or y > y2 or z1 > top or z2 <= best[0]:
                continue
            for (ax, ay, az), (bx, by, bz), (cx, cy, cz) in tris:
                if (ax < x and bx < x and cx < x) or (ax > x and bx > x and cx > x):
                    continue
                det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
                if abs(det) < 1e-6:
                    continue                     # a wall
                u = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / det
                v = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / det
                if u < 0 or v < 0 or u + v > 1:
                    continue
                h = u * az + v * bz + (1 - u - v) * cz
                if best[0] < h <= top:
                    best = (h, p[3], p[4])
        return best

    def under(self, x, y, top):
        return max((self.floor(x + dx, y + dy, top)
                    for dx, dy in ((0, 0), (FEET, 0), (-FEET, 0), (0, FEET), (0, -FEET))), key=lambda f: f[0])

    def _spot(self, px, py, top):
        """(height, object) of a dry, level place to stand at (px, py) under top, or None."""
        h, what, tag = self.floor(px, py, top)
        if h < 0 or tag not in STAND_ON_TAGS:
            return None
        around = [self.floor(px + dx, py + dy, top)[0] for dx, dy in ((STAND, 0), (-STAND, 0), (0, STAND), (0, -STAND))]
        if min(around) < 0 or max(around + [h]) - min(around + [h]) > LEVEL:
            return None
        if self.floor(px, py, h + HEAD_ROOM)[0] > h + LEVEL:
            return None                          # inside or under something
        return h, what

    def stand_near(self, x, y, z, was, grid):
        """(x, y, height, object) of the closest place to stand, or None: level footing about as high in the cell
        within REACH; else the closest dry level footing within WIDE_REACH, anywhere, within CLIMB of the old
        height unless footing at another height is SETTLE closer."""
        top = max(z, was) + EYE
        for radius in range(0, REACH + 1, RING_STEP):
            spots = []
            for i in range(16 if radius else 1):
                px, py = x + radius * math.cos(i * math.pi / 8), y + radius * math.sin(i * math.pi / 8)
                if (math.floor(px / 8192), math.floor(py / 8192)) != grid:
                    continue
                s = self._spot(px, py, top)
                if s and abs(s[0] - was) <= SAME_LEVEL:
                    spots.append((abs(s[0] - was), px, py, *s))
            if spots:
                return min(spots)[1:]
        other, other_at, radius = None, 0, RING_STEP
        while radius <= WIDE_REACH:
            if other and radius > other_at + SETTLE:
                return other
            n = max(16, math.ceil(2 * math.pi * radius / WIDE_STEP))
            spots = []
            for i in range(n):
                px, py = x + radius * math.cos(i * 2 * math.pi / n), y + radius * math.sin(i * 2 * math.pi / n)
                s = self._spot(px, py, SKY)
                if s:
                    spots.append((abs(s[0] - was), px, py, *s))
            near = [s for s in spots if s[0] <= CLIMB]
            if near:
                return min(near)[1:]
            if spots and other is None:
                other, other_at = min(spots)[1:], radius
            radius += RING_STEP if radius < REACH else WIDE_STEP
        return other


def _ref_key(block, masters, own):
    if len(block[0][1]) < 4:                     # FRMR, or MVRF for one moved to another cell
        return None
    v = struct.unpack_from("<I", block[0][1])[0]
    k = v >> 24
    owner = own if k == 0 else (masters[k - 1] if k <= len(masters) else None)
    return (owner, v & 0xFFFFFF) if owner else None


def _state(blocks):
    """(position and rotation, scale, object, deleted) of a reference after these versions of it, in load order."""
    pos, scale, oid, dele = None, 1.0, "", False
    for blk in blocks:
        dele = False
        for s, d in blk:
            if s == "DATA" and len(d) >= 24:
                pos = struct.unpack_from("<6f", d)
            elif s == "XSCL" and len(d) >= 4:
                scale = struct.unpack_from("<f", d)[0]
            elif s == "NAME":
                oid = cstr(d).lower()
            elif s == "DELE":
                dele = True
    return pos, scale, oid, dele


class Placements:
    """The exterior cells and land of a load order, read only around the places asked about."""

    def __init__(self, order, ext_recs, land_vers, masters_of):
        self.order, self.ext_recs, self.land_vers, self.masters_of = order, ext_recs, land_vers, masters_of
        self.names = [n.lower() for n, _p in order]
        self._knows, self._cells, self._around, self._heights = {}, {}, {}, {}
        self.repaired = {}   # grid -> (heights, VHGT) Cell Fixes' patch gives it (terrain seams): the land in use

    def knows(self, name):
        if name not in self._knows:
            seen, stack = {name}, list(self.masters_of.get(name, []))
            while stack:
                x = stack.pop()
                if x not in seen:
                    seen.add(x)
                    stack += self.masters_of.get(x, [])
            self._knows[name] = seen
        return self._knows[name]

    def _record(self, pi, off):
        with open(self.order[pi][1], "rb") as f:
            f.seek(off + 4)
            size = struct.unpack("<I", f.read(4))[0]
            f.seek(off + 16)
            return f.read(size)

    def cell(self, g):
        if g not in self._cells:
            rows = self._cells[g] = []
            for pi, off in self.ext_recs.get(g, ()):
                own = self.names[pi]
                _head, pers, _n0, temp = split_cell(self._record(pi, off), off)
                for grp, blocks in (("p", pers), ("t", temp)):
                    for blk in blocks:
                        bk = _ref_key(blk, self.masters_of.get(own, []), own)
                        if bk:
                            rows.append((pi, bk, g, grp, blk))
        return self._cells[g]

    def around(self, g):
        """ref key -> [(plugin, cell, group, block)] in load order, in this cell and the eight around it."""
        if g not in self._around:
            found = defaultdict(list)
            rows = [r for dx in (-1, 0, 1) for dy in (-1, 0, 1) for r in self.cell((g[0] + dx, g[1] + dy))]
            for pi, bk, cell, grp, blk in sorted(rows, key=lambda r: r[0]):
                found[bk].append((self.names[pi], cell, grp, blk))
            self._around[g] = found
        return self._around[g]

    def may_be_wet(self, g):
        """Some of cell g's land in use is deep enough to be in over the waist."""
        h = self._land_of(g)
        return h is None or min(h) < SUNK

    def _land_of(self, g, known=None):
        if known is None and g in self.repaired:
            return self.repaired[g][0]
        v = next((v for v in reversed(self.land_vers.get(g, ()))
                  if known is None or self.names[v[0]] in known), None)
        if v is None:
            return None
        key = (v[0], v[2])
        if key not in self._heights:
            self._heights[key] = land_heights(first_sub(self._record(v[0], v[2]), b"VHGT"))
        return self._heights[key]

    def moved_land(self, g, known):
        """(dx, dy) in cells when the land a plugin knowing only `known` had at g was put, unchanged, in exactly
        one other cell within MOVE_CELLS (a mod moved the island; later mods may touch it up there), else None."""
        v = next((v for v in reversed(self.land_vers.get(g, ())) if self.names[v[0]] in known), None)
        if v is None or self.land_vers[g][-1][1] == v[1]:
            return None
        hits = [(c[0] - g[0], c[1] - g[1]) for c, vs in self.land_vers.items()
                if any(x[1] == v[1] for x in vs) and c != g and max(abs(c[0] - g[0]), abs(c[1] - g[1])) <= MOVE_CELLS]
        return hits[0] if len(hits) == 1 else None

    def versions(self, g, bk):
        """The versions of one reference in cell g, as around() gives them."""
        return [(self.names[pi], cell, grp, blk) for pi, key, cell, grp, blk in self.cell(g) if key == bk]

    def land(self, known=None):
        """(x, y) -> the land's height: the land in use, or the one a plugin knowing only `known` was made on."""
        def at(x, y):
            g = (math.floor(x / 8192), math.floor(y / 8192))
            h = height_at(self._land_of(g, known), g, x, y)
            return NO_LAND if h is None else h
        return at


def surfaces_of(world, patched, tag_of, model_of, shapes):
    """grid, known -> the Surfaces around that exterior cell: with the patch's versions (known None), or as a plugin
    knowing only `known` saw them."""
    @functools.cache
    def surfaces(g, known=None):
        placed = []
        for bk, vers in world.around(g).items():
            blocks = [v[3] for v in vers if known is None or v[0] in known]
            if known is None:
                blocks += [patched[ck][bk][1] for ck in {("e", v[1][0], v[1][1]) for v in vers}
                           if bk in patched.get(ck, ())]
            if not blocks:
                continue
            pos, scale, oid, dele = _state(blocks)
            tag, model = tag_of.get(oid), model_of.get(oid)
            if dele or not pos or tag not in SUPPORT_TAGS or not model:
                continue
            if "editormarker" in model or model.startswith("marker_"):
                continue
            placed.append((pos, scale, model, oid, tag))
        return Surfaces(placed, world.land(known), shapes)
    return surfaces


FLOAT_MAX_DROP = 160.0                          # mwfloatfix's maxDrop: further down than this, it isn't the floor
FLOAT_REST = 0.5                                # left this far over the floor, as mwfloatfix does: no sinking in
# Fixtures: statics a mod set down on something a later mod lowered (an oar on a dock rebuilt lower). Only small
# ones (FIXTURE_MAX_SIZE across, in every direction), only ones that rested on something where their author put
# them (so a hanging rope, sign or chimney never counts), and only a short way down.
FIXTURE_TAGS = frozenset(("STAT",))
FIXTURE_MAX_SIZE = 256.0
FIXTURE_MAX_DROP = 64.0


def find_float_drops(world, grids, patched, tag_of, model_of, shapes, ours_name, esm_only=frozenset(),
                     tol=FLOAT_TOLERANCE, max_drop=FLOAT_MAX_DROP, settled=None, fixtures=False):
    """(drops, left) for the loose items in the exterior cells `grids` left hanging over what a plugin their own
    plugin doesn't know took away (float_items, with the patch's versions as the last word): each is put down on
    the highest surface under it, the land or a placed model's collision, when that is between tol and max_drop
    below it, dry, and no model nearby that can't be read could be in the way. The same fix mwfloatfix makes in
    the game, made once in the patch, so it holds in every save and needs no ray test.
      drops: (ref key, cell key, group, block) to write in the patch, with the new height
      left:  what was found and not moved, as text
    settled: if a list, filled with (cell "#x,y", id, x, y, z) of each item put down (where it is now) or found resting
    after all, so write_float_data leaves them out of mwfloatfix's list (only `left` is still for the game to check).
    patched: what the patch already changes, cell key -> {ref key: (group, block)}; ours_name: the patch (lower).
    fixtures: judge small statics instead of loose items (FIXTURE_TAGS): each must also have rested on something
    as its author placed it, be at most FIXTURE_MAX_SIZE across, not have been moved by a later plugin, and the
    drop is at most FIXTURE_MAX_DROP. One not put down for a reason worth checking goes in `left`.
    Interiors aren't looked at: Placements reads only the exterior cells."""
    tags = FIXTURE_TAGS if fixtures else FLOAT_ITEM_TAGS
    if fixtures:
        max_drop = min(max_drop, FIXTURE_MAX_DROP)
    n = len(world.names)
    ref_hist, land_v, finals = {}, {}, {}
    for g in sorted(grids):
        key = ("e",) + tuple(g)
        refs, blocks = defaultdict(list), defaultdict(list)
        for pi, bk, _cell, grp, blk in world.cell(g):
            if blk[0][0] == "MVRF":
                refs[bk].append(None)                     # moved between cells: left to the game
                continue
            pos, scale, oid, dele = _state([blk])
            refs[bk].append((pi, world.names[pi], oid, pos[:3] if pos else None, scale, dele))
            blocks[bk].append((grp, blk))
        for bk, (grp, blk) in patched.get(key, {}).items():
            pos, scale, oid, dele = _state([blk])
            refs[bk].append((n, ours_name, oid, pos[:3] if pos else None, scale, dele))
            blocks[bk].append((grp, blk))
        refs = {bk: vs for bk, vs in refs.items() if None not in vs}
        ref_hist[key] = refs
        for bk, vs in refs.items():
            last = vs[-1]
            if not last[5] and last[3] and tag_of.get(last[2]) in tags:
                x, y, z = last[3]
                ck = f"#{int(math.floor(x / 8192))},{int(math.floor(y / 8192))}"
                finals[(ck, last[2], int(math.floor(x + 0.5)), int(math.floor(y + 0.5)), int(math.floor(z + 0.5)))] = \
                    (g, bk, blocks[bk])
        lv = world.land_vers.get(g, ())
        if len(lv) > 1 or g in world.repaired:
            land_v[g] = [(pi, world.names[pi], first_sub(world._record(pi, off), b"VHGT")) for pi, _d, off in lv]
            if g in world.repaired:                       # the patch's own land (terrain seams) is the last word
                land_v[g].append((n, ours_name, world.repaired[g][1]))
    found = float_items(ref_hist, land_v, world.knows, tag_of, tol=tol, ours=frozenset({ours_name}),
                        esm_only=frozenset(esm_only), model_of=model_of, item_tags=tags)
    surfaces = surfaces_of(world, patched, tag_of, model_of, shapes)
    drops, left = [], []
    for ck, hits in sorted(found.items()):
        for k, (author, why) in sorted(hits.items()):
            hit = finals.get((ck,) + k)
            if hit is None:
                continue
            g, bk, vers = hit
            grp, blk = vers[-1]
            pos, scale, oid, _dele = _state([b for _g, b in vers])
            x, y, z = pos[:3]
            where = f"{oid} ({ck}, from {author}; {why})"
            # its own bottom is what is shown: a no-collision oar has no collision box but rests on its blade
            box = shapes.placed(tuple(pos), scale, model_of[oid], True) if model_of.get(oid) else None
            bottom = box[1][4] if box else z
            now = surfaces(g)
            probes = [(x, y)]
            if box:
                x1, x2, y1, y2 = box[1][:4]
                probes += [(x + (cx - x) * 0.7, y + (cy - y) * 0.7) for cx in (x1, x2) for cy in (y1, y2)]
            skip = (oid, tuple(pos)) if fixtures else None
            if fixtures:
                if why.startswith("moved off"):
                    continue                              # a later plugin moved it there on purpose
                if not box or max(box[1][1] - box[1][0], box[1][3] - box[1][2], box[1][5] - box[1][4])                         > FIXTURE_MAX_SIZE:
                    continue                              # no readable model, or too big to be clutter
                was = surfaces(g, frozenset(world.knows(author)))
                if bottom - max(was.floor(px, py, bottom + tol, skip)[0] for px, py in probes) > tol:
                    continue                              # never rested on anything: it hangs on purpose
            h, what, _tag = max((now.floor(px, py, bottom + tol, skip) for px, py in probes), key=lambda f: f[0])
            gap = bottom - h
            if gap <= tol:
                if settled is not None:
                    settled.append((ck,) + k)
                continue                                  # resting on something after all
            cant_tell = now.unreadable(x, y)
            if cant_tell:
                left.append(f"{where}: {cant_tell}'s model can't be read, so it may be resting on it")
                continue
            if gap > max_drop:
                left.append(f"{where}: nothing to rest on within {max_drop:.0f} units below it")
                continue
            if h < 0:
                left.append(f"{where}: what is under it ({what}) is under water")
                continue
            new_z = z - gap + FLOAT_REST
            if settled is not None:
                settled.append((ck, k[0], k[1], k[2], int(math.floor(new_z + 0.5))))
            data = next(d for s_, d in blk if s_ == "DATA" and len(d) >= 24)
            data = data[:8] + struct.pack("<f", new_z) + data[12:]
            new = [[s_, data if s_ == "DATA" and len(d) >= 24 else d] for s_, d in blk]
            drops.append((bk, ("e",) + tuple(g), grp, new, f"{where}: down {gap - FLOAT_REST:.0f} onto {what} "
                                                          f"(z {z:.1f} -> {new_z:.1f})"))
    return drops, left


# The model's lowest point this far over what is under it: adrift, deleted. A full cell up is never a hanging rope
# or Baar Dau over Vivec (those float on purpose, 2000-5000 up); between ADRIFT_NOTE and ADRIFT_GAP it is only listed.
ADRIFT_GAP = 8192.0
ADRIFT_NOTE = 2048.0
ADRIFT_STASH = 4                                # this many of one plugin's objects at one height: a stash, on purpose
ADRIFT_BUILD = 2048.0                           # ...or this close to each other, at any heights: a build in the sky
ADRIFT_TAGS = frozenset(("STAT", "ACTI", "CONT", "DOOR", "LIGH") + tuple(FLOAT_ITEM_TAGS))


def ref_history(world, patched=None):
    """ref key -> [(plugin index, grid, group, block)] in load order, for every exterior reference of every plugin;
    the patch's versions (patched: cell key -> {ref key: (group, block)}) last, as plugin index len(world.names).
    Shared by find_adrift and mwdialog_crosscell."""
    n = len(world.names)
    hist = defaultdict(list)
    for g in list(world.ext_recs):
        for pi, bk, cell, grp, blk in world.cell(g):
            hist[bk].append((pi, cell, grp, blk))
    for ck, refs in (patched or {}).items():
        if ck[0] == "e":
            for bk, (grp, blk) in refs.items():
                hist[bk].append((n, tuple(ck[1:]), grp, blk))
    for vs in hist.values():
        vs.sort(key=lambda v: v[0])
    return hist


def find_adrift(world, patched, tag_of, model_of, scripted, named, shapes, gap=ADRIFT_GAP, note=ADRIFT_NOTE):
    """(gone, left) for the exterior objects left hanging in the sky: the model's lowest point more than `gap` over
    the highest thing under it (the land, the sea at 0, or another object's collision), in every exterior cell;
    more than `note` over it is listed in `left`, not deleted.
    Left alone on purpose: markers and objects without a model, objects with a script or that any script or
    dialogue names (named(), called only when something is found), actors, objects moved between cells, and
    stashes (ADRIFT_STASH or more of one plugin's objects at one height, out of sight until a script brings them)
    and builds (ADRIFT_STASH or more of one plugin's high objects within ADRIFT_BUILD of each other: a sky island's
    lowest piece is part of it, though the pieces above stand on it and it stands on nothing).
      gone: (ref key, cell key, group, object id, line) to delete in the patch
      left: what looks adrift and is not deleted, as text
    patched: what the patch already changes, cell key -> {ref key: (group, block)}."""
    land = world.land()
    hist = ref_history(world, patched)
    high = []
    for bk, vs in hist.items():
        if any(v[3][0][0] == "MVRF" for v in vs):
            continue                               # moved between cells: left to the game
        pos, scale, oid, dele = _state([v[3] for v in vs])
        model = (model_of.get(oid) or "").lower()
        if dele or not pos or tag_of.get(oid) not in ADRIFT_TAGS or not model or "marker" in model \
                or "marker" in oid or oid in scripted:
            continue
        if pos[2] - max(land(pos[0], pos[1]), 0.0) > note:     # the cheap test first: its origin over the land
            high.append((bk, vs[-1], pos, scale, oid))
    if not high:
        return [], []
    height = defaultdict(int)
    near = defaultdict(list)                       # (plugin, box of ADRIFT_BUILD) -> positions of its high objects
    for bk, _v, pos, _s, _o in high:
        height[(bk[0], round(pos[2] / 256))] += 1
        near[(bk[0],) + tuple(math.floor(c / ADRIFT_BUILD) for c in pos[:3])].append(pos[:3])

    def build(plugin, pos):
        """ADRIFT_STASH or more of the plugin's high objects (this one counted) within ADRIFT_BUILD of it"""
        bx, by, bz = (math.floor(c / ADRIFT_BUILD) for c in pos[:3])
        n = 0
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    n += sum(1 for p in near.get((plugin, bx + dx, by + dy, bz + dz), ())
                             if math.dist(p, pos[:3]) <= ADRIFT_BUILD)
        return n >= ADRIFT_STASH

    names = named()
    surfaces = surfaces_of(world, patched, tag_of, model_of, shapes)
    gone, left = [], []
    for bk, (_pi, cell, grp, _blk), pos, scale, oid in sorted(high, key=lambda h: (str(h[0][0]), h[0][1])):
        if height[(bk[0], round(pos[2] / 256))] >= ADRIFT_STASH or oid in names or build(bk[0], pos):
            continue
        x, y, z = pos[:3]
        where = f"{oid} at ({x:.0f}, {y:.0f}, {z:.0f}), placed by {bk[0]}"
        if shapes.triangles(model_of[oid]) is None:
            left.append(f"{where}: its model can't be read")
            continue
        box = shapes.placed(tuple(pos), scale, model_of[oid])     # None: a model with nothing solid (an effect)
        x1, x2, y1, y2, bottom = box[1][:5] if box else (x, x, y, y, z)
        now = surfaces((math.floor(x / 8192), math.floor(y / 8192)))
        probes = [(x, y)] + [(x + (cx - x) * 0.7, y + (cy - y) * 0.7) for cx in (x1, x2) for cy in (y1, y2)]
        # strictly under its lowest point: at it, the floor found would be its own model
        h, what, _tag = max((now.floor(px, py, bottom - 1.0) for px, py in probes), key=lambda f: f[0])
        if h < 0:
            h, what = 0.0, "the sea"
        if bottom - h <= note:
            continue                               # something under it after all (a tower, a cliff)
        if bottom - h <= gap:
            left.append(f"{where}: {bottom - h:.0f} over {what} (may hang there on purpose)")
            continue
        cant_tell = now.unreadable(x, y)
        if cant_tell:
            left.append(f"{where}: {cant_tell}'s model can't be read, so it may be standing on it")
            continue
        gone.append((bk, ("e",) + tuple(cell), grp, oid, f"{where}: {bottom - h:.0f} over {what}"))
    return gone, left


def find_footing(world, npcs, patched, kept_dry, tag_of, model_of, shapes):
    """(moves, rescue, left) for the living exterior NPCs in npcs (ref key -> grid):
      moves:  (ref key, cell key, group, block) to write in the patch
      rescue: what mwfloatfix puts right in a save made while they were under water
      left:   what was found and not moved, as text
    patched: what the patch already changes, cell key -> {ref key: (group, block)}. kept_dry: the references
    kept from following land under the sea."""
    surfaces = surfaces_of(world, patched, tag_of, model_of, shapes)

    final_land = world.land()
    moves, rescue, left = [], [], []
    for bk, g in sorted(npcs.items()):
        if not world.may_be_wet(g):
            continue
        vers = world.versions(g, bk)
        if not vers or any(v[3][0][0] == "MVRF" for v in vers):
            continue
        placed_at, _scale, oid, dele = _state([v[3] for v in vers])
        if dele or not placed_at:
            continue
        ck = ("e", g[0], g[1])
        base = patched[ck][bk][1] if bk in patched.get(ck, ()) else None
        pos, _scale, _oid, dele = _state([v[3] for v in vers] + ([base] if base else []))
        x, y, z = pos[:3]
        if dele or z < SUNK or final_land(x, y) >= SUNK:
            continue
        now = surfaces(g)
        if now.under(x, y, z + EYE)[0] >= SUNK:
            if bk in kept_dry:                   # an older patch put this one under, and saves keep that
                rescue.append(_rescue(oid, g, placed_at[:3], (x, y, z)))
            continue
        author = next((v[0] for v in vers if _state([v[3]])[0] == placed_at), vers[-1][0])
        was, stood_on, kind = surfaces(g, frozenset(world.knows(author))).under(*placed_at[:2], placed_at[2] + EYE)
        if was < SUNK:
            continue                             # never had footing that could be found: a swimmer, or placed so
        where = f"{oid} (#{g[0]},{g[1]}, from {author})"
        cant_tell = now.unreadable(x, y) if kind != "LAND" else None
        if cant_tell:
            left.append(f"{where}: {stood_on} is gone, but {cant_tell}'s model can't be read, so there may be footing")
            continue
        spot = None
        off = world.moved_land(g, frozenset(world.knows(author))) if kind == "LAND" else None
        if off:                                  # the same spot where the island is now
            g2 = (g[0] + off[0], g[1] + off[1])
            spot = surfaces(g2).stand_near(placed_at[0] + off[0] * 8192, placed_at[1] + off[1] * 8192,
                                           placed_at[2], was, g2)
        if spot is None:
            spot = now.stand_near(x, y, z, was, g)
        if spot is None:
            lost = "the land they stood on is under the sea now" if kind == "LAND" else f"{stood_on} is gone"
            left.append(f"{where}: {lost}, and there is no dry footing within {WIDE_REACH} units")
            continue
        blk = base or next((v[3] for v in reversed(vers) if any(s == "DATA" and len(d) >= 24 for s, d in v[3])), None)
        if blk is None:
            continue
        px, py, h, _what = spot
        to = (px, py, h + 3.0)
        data = struct.pack("<6f", *to, *pos[3:])
        new = [[s, data + d[24:] if s == "DATA" and len(d) >= 24 else d] for s, d in blk
               if s not in ("MVRF", "CNDT", "CNAM")]
        g_to = (math.floor(px / 8192), math.floor(py / 8192))
        if g_to != g:                            # into the cell the spot is in, so it loads with that cell
            new = [["MVRF", new[0][1]], ["CNDT", struct.pack("<ii", *g_to)]] + new
        moves.append((bk, ck, vers[-1][2], new))
        rescue.append(_rescue(oid, g, placed_at[:3], to))
    return moves, rescue, left


def _rescue(oid, g, was, to):
    return {"id": oid, "cell": f"#{g[0]},{g[1]}", "from": [round(v) for v in was], "to": [round(v) for v in to]}


def write_rescue_data(data_dir, rescue, left):
    out_dir = os.path.join(data_dir, "MWSE", "config")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, RESCUE_DATA)
    payload = {"version": 1, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "npcs": rescue, "left": left}
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


# Skeletons: the node tree of a model and grafting missing bones into a copy (the Multipatch's beast bones in
# a mod's pose model, rule approved by dej / dejunai, 2026-11-26). A 4.0.0.2 file has no block sizes: blocks
# are found as above (each starts with its type name), node blocks are read field by field, and links are
# block numbers. A bone is grafted as a new NiNode appended after the last block, linked from its parent's
# child list; nothing else in the file moves or changes.
NIF_HEADER = b"NetImmerse File Format, Version 4.0.0.2\n"
NIF_VERSION = 0x04000002
BONE_NODE = b"NiNode"
# node types that can carry children (a shape's links are its data and skin, not children)
PARENT_TYPES = frozenset(t for t in NODE_TYPES if t != SHAPE)


class NifError(ValueError):
    """The model can't be read as a 4.0.0.2 node tree."""


def _u32(b, p):
    return struct.unpack_from("<I", b, p)[0]


def read_nif(b):
    """{"count", "blocks": [(type, start)], "footer": offset, "roots": [..], "nodes": {i: node}} of a 4.0.0.2
    model, where `start` is the offset of the block's type name and a node is {"type", "name", "flags",
    "transform" (13 floats: translation, rotation 3x3, scale), "kids" ([] for a shape), "kids_at" (offset of
    the child count; None for a shape)}. NifError when it can't be read."""
    try:
        return _read(b)
    except (IndexError, struct.error, UnicodeDecodeError, OverflowError) as e:
        raise NifError(f"model can't be read ({e})") from None


def _read(b):
    if not b.startswith(NIF_HEADER) or _u32(b, len(NIF_HEADER)) != NIF_VERSION:
        raise NifError("not a Morrowind (4.0.0.2) model")
    count = _u32(b, len(NIF_HEADER) + 4)
    first = len(NIF_HEADER) + 8
    footer = None
    for n in range(1, 9):                            # the footer: root count, then that many block numbers
        at = len(b) - 4 - 4 * n
        if at >= first and _u32(b, at) == n:
            footer = at
            break
    if footer is None:
        raise NifError("no footer")
    blocks, after = [], None
    for found in BLOCK_RE.finditer(b, first, footer):
        size, word = _u32(b, found.start()), found.group(2)
        if size > len(word) or found.start() == after:
            continue                                 # the latter: a node's name spelt like a type
        if blocks and found.start() < blocks[-1][2]:
            continue                                 # inside the previous node's fields
        after = found.start() + 4 + size
        blocks.append((word[:size], found.start(), after))
        if word[:size] in NODE_TYPES:                # a node's fields are known: skip past them
            blocks[-1] = blocks[-1][:2] + (_node(b, word[:size], after)["end"],)
    if len(blocks) != count or (blocks and blocks[0][1] != first):
        raise NifError(f"{len(blocks)} of {count} blocks found")
    nodes = {}
    for i, (kind, start, _end) in enumerate(blocks):
        if kind in NODE_TYPES:
            nodes[i] = _node(b, kind, start + 4 + len(kind))
    roots = list(struct.unpack_from(f"<{_u32(b, footer)}i", b, footer + 4))
    return {"count": count, "blocks": [(k, s) for k, s, _e in blocks], "footer": footer, "roots": roots,
            "nodes": nodes}


def _node(b, kind, p):
    name_len = _u32(b, p)
    if name_len > 1024:
        raise NifError("node name out of range")
    name = b[p + 4:p + 4 + name_len].decode("latin-1")
    p += 4 + name_len + 8                            # name, extra data, controller
    flags = struct.unpack_from("<H", b, p)[0]
    transform = struct.unpack_from("<13f", b, p + 2)
    p += 2 + 52 + 12                                 # flags, transform, velocity
    p += 4 + 4 * _u32(b, p)                          # properties
    p += 4 + (64 if _u32(b, p) else 0)               # bounding box
    if kind == SHAPE:
        return {"type": kind, "name": name, "flags": flags, "transform": transform, "kids": [],
                "kids_at": None, "end": p + 8}
    n = _u32(b, p)
    if n > 100000:
        raise NifError("child count out of range")
    kids = list(struct.unpack_from(f"<{n}i", b, p + 4))
    kids_at = p
    p += 4 + 4 * n
    p += 4 + 4 * _u32(b, p)                          # effects
    return {"type": kind, "name": name, "flags": flags, "transform": transform, "kids": kids,
            "kids_at": kids_at, "end": p}


def skeleton(info):
    """{bone name lower: (block number, parent block number or None)} for every named node in the model."""
    parent = {}
    for i, nd in info["nodes"].items():
        for k in nd["kids"]:
            if k in info["nodes"] and k not in parent:
                parent[k] = i
    out = {}
    for i, nd in sorted(info["nodes"].items()):
        key = nd["name"].lower()
        if key and key not in out:
            out[key] = (i, parent.get(i))
    return out


def bone_names(data):
    """The lowercase names of every node in a model (a set), or None when it can't be read."""
    try:
        return set(skeleton(read_nif(data)))
    except NifError:
        return None


def missing_bones(pose, ref, need):
    """Which of `need` (lowercase bone names, all in the reference skeleton) a pose model lacks, with the
    ancestors (in the reference) they need that it lacks too, parents first: [name lower]. pose/ref: read_nif."""
    have, rs = skeleton(pose), skeleton(ref)
    rname = {i: n for n, (i, _p) in rs.items()}
    want = set()
    for n in need:
        while n and n in rs and n not in have and n not in want:
            want.add(n)
            par = rs[n][1]
            n = rname.get(par) if par is not None else None
    depth = {}

    def d(n):
        if n not in depth:
            par = rs[n][1]
            depth[n] = 0 if par is None or rname.get(par) is None else d(rname[par]) + 1
        return depth[n]
    return sorted(want, key=lambda n: (d(n), rs[n][0]))


def _new_node(name, flags, transform, kids):
    nm = name.encode("latin-1")
    return (struct.pack("<I", len(BONE_NODE)) + BONE_NODE + struct.pack("<I", len(nm)) + nm
            + struct.pack("<iiH", -1, -1, flags) + struct.pack("<13f", *transform) + struct.pack("<3f", 0, 0, 0)
            + struct.pack("<II", 0, 0) + struct.pack(f"<I{len(kids)}i", len(kids), *kids) + struct.pack("<I", 0))


def graft_bones(data, ref_data, need):
    """A copy of model `data` with the bones of `need` (lowercase names) it lacks added from the reference
    model `ref_data` (the beast skeleton): each a plain NiNode with the reference's name, flags and local (bind)
    transform, under the parent it has in the reference (found in the pose by name, else grafted too).
    Returns (new bytes, [grafted names as the reference spells them]); (the same bytes, []) when none is
    missing. NifError when either model can't be read or a bone has no parent to hang from."""
    pose, ref = read_nif(data), read_nif(ref_data)
    todo = missing_bones(pose, ref, need)
    if not todo:
        return data, []
    have, rs = skeleton(pose), skeleton(ref)
    rname = {i: n for n, (i, _p) in rs.items()}
    new_index = {n: pose["count"] + k for k, n in enumerate(todo)}
    new_kids = {n: [] for n in todo}
    add_to = {}                                      # pose block number -> [new block numbers]
    for n in todo:
        par = rs[n][1]
        pn = rname.get(par) if par is not None else None
        if pn is None:
            raise NifError(f"bone '{n}' is a root in the reference")
        if pn in new_index:
            new_kids[pn].append(new_index[n])
        elif pn in have and pose["nodes"][have[pn][0]]["type"] in PARENT_TYPES:
            add_to.setdefault(have[pn][0], []).append(new_index[n])
        else:
            raise NifError(f"bone '{n}': its parent '{pn}' can't hold it")
    out = bytearray(data)
    for i in sorted(add_to, key=lambda i: pose["nodes"][i]["kids_at"], reverse=True):
        nd = pose["nodes"][i]
        at, extra = nd["kids_at"], add_to[i]
        end = at + 4 + 4 * len(nd["kids"])
        out[end:end] = struct.pack(f"<{len(extra)}i", *extra)
        struct.pack_into("<I", out, at, len(nd["kids"]) + len(extra))
    footer = pose["footer"] + sum(4 * len(v) for v in add_to.values())
    out[footer:footer] = b"".join(_new_node(ref["nodes"][rs[n][0]]["name"], ref["nodes"][rs[n][0]]["flags"],
                                            ref["nodes"][rs[n][0]]["transform"], new_kids[n]) for n in todo)
    struct.pack_into("<I", out, len(NIF_HEADER) + 4, pose["count"] + len(todo))
    return bytes(out), [ref["nodes"][rs[n][0]]["name"] for n in todo]
