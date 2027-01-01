"""Grain-preserving P3 fabric markers. Input: filtered P2 pieces, dimensions in mm.

Bounding rectangles are deliberately conservative. Curved offcuts stay free for
trial seams. All optimisation is deterministic. No mirror or 90/180° rotation.
"""
from collections import defaultdict
from math import ceil

WIDTH, EDGE, GAP = 1500, 15, 20
# Assign half-open padded rectangles, including a trailing gap on both axes.
# Outward rounding to microns keeps the calculated gap even on curved panels.
SCALE = 1000
HEIGHT = (WIDTH - 2 * EDGE + GAP) * SCALE


def _free_after(free, used):
    """Split intersecting free rectangles, then prune contained rectangles."""
    x, y, r, t = used
    remain = []
    fragments = set()
    for a, b, c, d in free:
        if r <= a or x >= c or t <= b or y >= d:
            remain.append((a, b, c, d))
            continue
        if a < x:
            fragments.add((a, b, x, d))
        if r < c:
            fragments.add((r, b, c, d))
        if b < y:
            fragments.add((a, b, c, y))
        if t < d:
            fragments.add((a, t, c, d))
    # Larger rectangles first. A retained rectangle cannot be contained in
    # any new fragment, as that fragment is part of a former free rectangle.
    for a, b, c, d in sorted(fragments, key=lambda z: (z[0], z[1], -z[2], -z[3])):
        if not any(i <= a and j <= b and k >= c and l >= d for i, j, k, l in remain):
            remain.append((a, b, c, d))
    return remain


def _trial(order, policy):
    free = [(0, 0, sum(w for w, h, key in order), HEIGHT)]
    end, pos = 0, {}
    for w, h, key in order:
        choices = []
        for x, y, r, t in free:
            dx, dy = r - x - w, t - y - h
            if min(dx, dy) < 0:
                continue
            extent = max(x + w, end)
            secondary = (x, dy, min(dx, dy), (dx + w) * (dy + h), y)[policy]
            choices.append((extent, secondary, x, y))
        end, _, x, y = min(choices)
        pos[key] = (x, y)
        free = _free_after(free, (x, y, x+w, y+h))
    return end, pos


def _marker(group):
    rects = []
    for key, (x0, y0, x1, y1) in group.items():
        w = ceil((x1 - x0 + GAP) * SCALE - 1e-7)
        h = ceil((y1 - y0 + GAP) * SCALE - 1e-7)
        if h > HEIGHT or x1 <= x0 or y1 <= y0:
            raise ValueError(('Invalid grain-oriented envelope', key))
        rects.append((w, h, key))
    best = None
    seen = set()
    for rank in (lambda w,h:w*h, lambda w,h:h, lambda w,h:w, lambda w,h:w+h,
                 lambda w,h:max(w,h), lambda w,h:min(w,h), lambda w,h:w*h*h,
                 lambda w,h:w*w*h, lambda w,h:w+2*h, lambda w,h:w+4*h):
        order = tuple(sorted(rects, key=lambda p:(-rank(*p[:2]), -p[1], -p[0], p[2])))
        if order in seen:
            continue
        seen.add(order)
        for policy in range(5):
            trial = _trial(order, policy)
            if best is None or trial[0] < best[0]:
                best = trial
    end, positions = best
    length = end / SCALE - GAP + 2 * EDGE
    placed, verified = [], []
    eps = 1e-7
    for key in sorted(positions, key=lambda k: (positions[k], k)):
        x, y = positions[key]
        a, b, c, d = group[key]
        tx, ty = EDGE + x / SCALE - a, EDGE + y / SCALE - b
        l, m, r, t = a+tx, b+ty, c+tx, d+ty
        if min(l, m, length-r, WIDTH-t) < EDGE - eps:
            raise ValueError(('Selvedge', key))
        for left, bottom, right, top, other in verified:
            if max(l-right, m-top, left-r, bottom-t) < GAP - eps:
                raise ValueError(('CUT rectangle spacing', key, other))
        verified.append((l, m, r, t, key))
        placed.append(dict(id=key[0], copy=key[1], translation_mm=[tx, ty], rotation_deg=0))
    if positions.keys() != group.keys():
        raise ValueError('Missing or extra panels')
    return dict(width_mm=WIDTH, length_mm=length, selvedge_mm=EDGE,
                gap_mm=GAP, placements=placed)


def nest(parts):
    """Map fabric names to P2-compatible markers. Exclude obsolete sleeves and webbing first."""
    groups = defaultdict(dict)
    seen = set()
    for p in parts:
        name, mat = p['id'], p['material']
        if name in seen or p['quantity'] < 1:
            raise ValueError(('Invalid panel count', name))
        if mat == 'webbing' or name.startswith(('W03_', 'W04_', 'W05_', 'W06_')):
            raise ValueError(('Not in the P3 fabric set', name))
        seen.add(name)
        xx, yy = zip(*p['cut_outline_mm'])
        bounds = min(xx), min(yy), max(xx), max(yy)
        for copy in range(1, p['quantity']+1):
            groups[mat][name, copy] = bounds
    return {mat: _marker(group) for mat, group in groups.items()}
