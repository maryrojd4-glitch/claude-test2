"""Controlled experiments with the AI passability graph on a COPY of a map.

Usage:  python ai_experiments.py <path/to/zone.mob> <out_dir> [cx cy size]

Writes into <out_dir>:
  zone_nograph.mob   - ID_AIGRAPH chunk removed
  zone_patch.mob     - a size x size block of cells made impassable in all 8
                       layers (edges into/out of the patch = 0xFFFF, symmetric)
  EXPERIMENTS.txt    - what to do in the game and what to report

The original file is never modified.  Put ONE variant at a time into a COPY of
the game (or back up the original .mob), start the zone, order units to walk.
"""
import os
import shutil
import sys

import mob_parser as M
import ai_graph as A

VEC = {0: (0, -1), 1: (-1, -1), 2: (-1, 0), 3: (-1, 1),
       4: (0, 1), 5: (1, 1), 6: (1, 0), 7: (1, -1)}


def block_patch(g, cx, cy, size):
    xs = range(cx, min(g.w, cx + size))
    ys = range(cy, min(g.h, cy + size))
    inside = {(x, y) for x in xs for y in ys}
    for L in range(A.LAYERS):
        for y in range(g.h):
            for x in range(g.w):
                r = L * g.h + y
                n = list(g.nodes[r][x])
                for k, (dx, dy) in VEC.items():
                    nb = (x + dx, y + dy)
                    if (x, y) in inside or nb in inside:
                        n[k] = A.BLOCKED
                g.nodes[r][x] = tuple(n)
    return len(inside)


def run(src, out_dir, cx=None, cy=None, size=6):
    os.makedirs(out_dir, exist_ok=True)
    data = open(src, 'rb').read()
    fields = M.parse_chunks(data)
    if M.write_chunks(fields) != data:
        raise RuntimeError('source .mob does not round-trip; aborting')
    ai = [f for f in fields if f.name == 'ID_AIGRAPH']
    if not ai:
        raise RuntimeError('this map has no ID_AIGRAPH')
    g = A.decode(ai[0].payload)
    base = os.path.splitext(os.path.basename(src))[0]
    # 1. no graph
    f1 = [f for f in fields if f.name != 'ID_AIGRAPH']
    p1 = os.path.join(out_dir, base + '_nograph.mob')
    open(p1, 'wb').write(M.write_chunks(f1))
    # 2. blocked patch (deliberately asymmetric position)
    if cx is None:
        cx, cy = g.w // 3, g.h // 4
    n = block_patch(g, cx, cy, size)
    ai[0].payload = A.encode(g)
    p2 = os.path.join(out_dir, base + '_patch.mob')
    open(p2, 'wb').write(M.write_chunks(fields))
    ai[0].payload = None
    txt = ('Zone %s: graph %dx%d cells (1 cell = 4x4 world units)\n'
           'Patch: cells x=%d..%d, y=%d..%d (%d cells) => world x %d..%d, '
           'y %d..%d IF graph y runs like world y (orientation unverified;\n'
           'if the patch appears mirrored vertically, report it: y = %d - y).\n\n'
           'Test 1 (%s): load the zone, order several units to walk across the map.\n'
           '  Report: do they move at all? straight line? any crash/freeze?\n'
           'Test 2 (%s): order units to a point on the far side of the patch.\n'
           '  Report: do they walk around the square or through it? where is it?\n'
           'Use a COPY of the game folder or back up the original .mob first.\n'
           % (base, g.w, g.h, cx, cx + size - 1, cy, cy + size - 1, n,
              cx * 4, (cx + size) * 4, cy * 4, (cy + size) * 4, g.h - 1,
              os.path.basename(p1), os.path.basename(p2)))
    open(os.path.join(out_dir, 'EXPERIMENTS.txt'), 'w', encoding='utf-8').write(txt)
    return p1, p2


if __name__ == '__main__':
    a = sys.argv[1:]
    if len(a) < 2:
        print(__doc__); sys.exit(1)
    kw = {}
    if len(a) >= 5:
        kw = dict(cx=int(a[2]), cy=int(a[3]), size=int(a[4]))
    print(run(a[0], a[1], **kw))
