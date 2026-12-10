"""blocks() with each triangle's height range and wall test worked out once gives the same answers."""
import math
import random
import unittest

import mwdialog_pathgrid as PG


def old_blocks(built, p, q):
    """blocks() as it was before the triangle facts were kept per placed model."""
    if built is None:
        return False
    tris, (x1, x2, y1, y2, z1, z2) = built
    lo, hi = min(p[2], q[2]) + PG.STEP, max(p[2], q[2]) + PG.BODY
    if z2 <= lo or z1 >= hi or max(p[0], q[0]) + PG.RADIUS < x1 or min(p[0], q[0]) - PG.RADIUS > x2 \
            or max(p[1], q[1]) + PG.RADIUS < y1 or min(p[1], q[1]) - PG.RADIUS > y2:
        return False

    def stands(pt):
        for t in tris:
            if not PG._upright(t) and PG._inside(pt, t):
                h = PG._height(t, pt[0], pt[1])
                if h is not None and abs(h - pt[2]) <= PG.STEP:
                    return True
        return False
    if stands(p) or stands(q):
        return False
    lines = PG._lines(p, q)
    samples = max(1, int(math.dist(p[:2], q[:2]) // 16))
    for t in tris:
        tz1, tz2 = min(v[2] for v in t), max(v[2] for v in t)
        if tz2 <= lo or tz1 >= hi:
            continue
        if PG._upright(t):
            if any(PG._crosses(a, b, t) for a, b in lines):
                return True
            continue
        for a, b in lines:
            if not PG._crosses(a, b, t):
                continue
            for k in range(samples + 1):
                f = k / samples
                h = PG._height(t, a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
                ground = p[2] + (q[2] - p[2]) * f
                if h is not None and ground + PG.STEP < h < ground + PG.BODY:
                    return True
    return False


def built(rng):
    tris = [tuple((rng.uniform(-150, 150), rng.uniform(-150, 150), rng.uniform(-20, 180)) for _ in range(3))
            for _ in range(rng.randint(1, 12))]
    vs = [v for t in tris for v in t]
    xs, ys, zs = zip(*vs)
    return tris, (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


class TriangleFacts(unittest.TestCase):
    def test_same_answers_as_before(self):
        rng = random.Random(7)
        shapes = [built(rng) for _ in range(60)]
        hits = 0
        for _ in range(3000):
            b = rng.choice(shapes)
            p = (rng.uniform(-200, 200), rng.uniform(-200, 200), rng.uniform(-30, 60))
            q = (rng.uniform(-200, 200), rng.uniform(-200, 200), rng.uniform(-30, 60))
            want = old_blocks(b, p, q)
            hits += want
            self.assertEqual(PG.blocks(b, p, q), want)
        self.assertTrue(0 < hits < 3000)

    def test_a_new_list_at_a_reused_id_is_measured_again(self):
        tris = [((0, 0, 0), (10, 0, 0), (0, 10, 0))]
        first = PG._facts(tris)
        PG._FACTS[id(tris)] = ([], [])               # an entry left by a list that was freed
        self.assertEqual(PG._facts(tris), first)


if __name__ == "__main__":
    unittest.main()
