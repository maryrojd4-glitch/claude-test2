"""Terrain-only reimplementation of CAIMap's static 4 m block graph (after Cursed Lands nav_grid.gd /
nav_blocks.gd / nav_build.h), for comparison with the stored ID_AIGRAPH. No objects, no water yet."""
import sys, math, heapq
import numpy as np
sys.path.insert(0, '/home/claude/work/moddev/app'); sys.path.insert(0, '/tmp/claude-0/-home-claude/454b9eee-59a2-5a02-99d0-404de011ff5e/scratchpad/rule')
import mpr_parser as P, resfile, regp

STEP_COST = [-1, 0x6400, 0x77ec, 0x8bd8, 0x2ff8, 0x37f0, 0x3ffc, 0xdfc, 0xfff, 0x11fd, 0x1400, 0x666, 0x732, 0x800, 0x400, 0x4cc]
VALUE = [0,0,1,1,1,1,4,7,11,12,14,14,15,15,15,15,
         0,0,1,1,1,1,4,7,11,12,13,13,13,13,13,13,
         0,0,1,1,1,1,4,7,8,9,10,10,10,10,10,10,
         0,0,1,1,1,1,4,5,6,6,6,6,6,6,6,6,
         0,0,1,1,1,1,2,3,3,3,3,3,3,3,3,3]
CLASS_H = [2.0, 0.4, 1.0, 1.6, 2.2, 1.7, 3.0, 6.0]
DIRS = [(0, 0), (0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1)]
CELL_ORDER = [4, 5, 6, 7, 3, 2, 1, 8]
SLOPE_MID = 1023
BLOCK = 8

def value(cost, speed=1024):
    if cost < 0 or cost > 70 or speed < 0: return 0
    row = (1 if cost > 1 else 0) if cost < 3 else (2 if cost < 10 else (3 if cost < 35 else 4))
    return VALUE[row * 16 + min(15, (speed + 50) // 102)]

def cost_of():
    r = resfile.ResFile('/home/claude/work/game_data/extracted/Res/aiinfo.res')
    with r.open('tiledesc.reg') as f: reg = regp.parse(f.read())
    c = [1] * 32
    for k, v in reg.items():
        if k.isdigit() and int(k) < 32: c[int(k)] = int(v.get('CostMul', 1))
    return c

class Terrain:
    def __init__(self, mpr_path):
        m = P.parse(mpr_path)
        self.m = m
        self.nx, self.ny = m.n_x_sector, m.n_y_sector
        qw, qh = self.nx * 32, self.ny * 32
        self.qw, self.qh = qw, qh
        gw, gh = qw + 1, qh + 1
        hs = np.zeros((gh, gw))
        per_tex = (m.texture_size // m.tile_size) ** 2
        ground = np.zeros((qh, qw), dtype=np.int32)
        water = np.full((qh, qw), -np.inf)
        self.has_water = False
        co = cost_of()
        for s in m.sectors.values():
            for r in range(33):
                for c in range(33):
                    hs[s.y * 32 + r, s.x * 32 + c] = np.float32(s.land_vertices[r][c].z * (m.max_z / 65535.0))
            for ty in range(16):
                for tx in range(16):
                    t = s.land_tiles[ty][tx]
                    idx = t.texture * per_tex + t.index
                    g = m.tile_types[idx] if idx < len(m.tile_types) else 0
                    ground[s.y * 32 + ty * 2:s.y * 32 + ty * 2 + 2, s.x * 32 + tx * 2:s.x * 32 + tx * 2 + 2] = g
            if s.has_water:
                self.has_water = True
        self.alt = 511.0 / m.max_z if m.max_z > 0 else 1.0
        H, W = 2 * qh, 2 * qw
        self.W, self.H = W, H
        cy, cx = np.mgrid[0:H, 0:W]
        qy, qx = cy >> 1, cx >> 1
        ny_, nx_ = cy & 1, cx & 1
        gz = hs[qy + ny_, qx + nx_] * 0.5 + (hs[qy + ny_, qx + (1 - nx_)] + hs[qy + (1 - ny_), qx + nx_]) * 0.25
        self.gz = gz
        self.hq = np.rint(gz * self.alt).astype(np.int64)
        self.cost = np.vectorize(lambda g: co[g & 31])(ground[qy, qx]).astype(np.int64)

def slope_tab(cls0, alt):
    t = np.zeros(SLOPE_MID * 2 + 1, dtype=np.int64)
    for i in range(len(t)):
        dh = i - SLOPE_MID
        th = math.degrees(math.atan((abs(dh) / alt) / 0.5))
        if cls0: t[i] = -1 if th > 60.0 else 1024
        elif th > 40.0: t[i] = -1
        else:
            s2 = math.sin(math.radians(th)) ** 2
            t[i] = round(1024.0 * (1 + s2) ** 2) if dh >= 0 else round(1024.0 / (1 + s2))
    return t

def paint(dst, mask_idx_fn, offs):
    pass

def shape(cls):
    if cls < 5: return [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]
    r = [(x, y) for y in range(-2, 3) for x in range(-2, 3) if cls == 7 or abs(x) + abs(y) <= 2]
    if cls == 7: r += [(3, 0), (-3, 0), (0, 3), (0, -3)]
    return r

class Layer:
    def __init__(self, T, cls):
        self.T, self.cls = T, cls
        W, H = T.W, T.H
        self.W, self.H = W, H
        s60, s40 = slope_tab(True, T.alt), slope_tab(False, T.alt)
        self.slope = s60 if cls == 0 else s40
        hq = T.hq
        cost = T.cost
        # steep
        st = np.zeros((H, W), dtype=np.int8)
        c = hq[1:-1, 1:-1]
        dh = np.maximum.reduce([np.abs(hq[1:-1, :-2] - c), np.abs(hq[1:-1, 2:] - c), np.abs(hq[:-2, 1:-1] - c), np.abs(hq[2:, 1:-1] - c)])
        bad60 = (dh > 1023) | (s60[np.minimum(dh, 1023) + 1023] < 0)
        bad40 = s40[np.minimum(dh, 1023) + 1023] < 0
        st[1:-1, 1:-1] = np.where(bad60, 2, np.where(bad40, 1, 0))
        # dry raw (cost closed)
        vals = np.vectorize(lambda x: value(int(x), 1024))(cost)
        dry = (vals == 0)
        # weight per cell (class>=1) / flat (class 0)
        if cls == 0:
            weight = np.full((H, W), 1024, dtype=np.int64)
        else:
            weight = np.vectorize(lambda v: STEP_COST[v] if v > 0 else 1024)(vals).astype(np.int64)
        fixed = np.zeros((H, W), dtype=bool)
        offs = shape(cls)
        near = shape(5) if cls == 7 else ([(1, 0), (-1, 0), (0, 1), (0, -1)] if cls in (5, 6) else [])
        def paint(arr, ys, xs, offsets):
            for dx, dy in offsets:
                yy, xx = ys + dy, xs + dx
                ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
                arr[yy[ok], xx[ok]] = True
        ys, xs = np.nonzero(dry); paint(fixed, ys, xs, offs)
        ys, xs = np.nonzero(st > 0)
        if len(ys):
            sel2 = st[ys, xs] == 2
            if cls != 0: fixed[ys, xs] = True
            else: fixed[ys[sel2], xs[sel2]] = True
            paint(fixed, ys, xs, near)
        fixed[:3, :] = True; fixed[-3:, :] = True; fixed[:, :3] = True; fixed[:, -3:] = True
        self.land = fixed
        self.weight = weight
        self.hq = hq
        self.vals = vals
        self.cache = {}

    # step (from i to neighbour k) cost or -1
    def step(self, x, y, k):
        dx, dy = DIRS[k]
        qx, qy = x + dx, y + dy
        if qx < 0 or qy < 0 or qx >= self.W or qy >= self.H: return -1
        if self.land[qy, qx]: return -1
        dh = int(self.hq[qy, qx] - self.hq[y, x]) + SLOPE_MID
        if dh < 0 or dh >= len(self.slope): return -1
        sl = int(self.slope[dh]); c = int(self.weight[qy, qx])
        if sl < 0 or c < 0: return -1
        stepc = 0x5a8 if (k & 1) == 0 else 0x400
        return (((sl * c) >> 10) * stepc) >> 10

    def reachable(self, x0, y0, w, h, sx, sy):
        seen = {(sx, sy)}
        stack = [(sx, sy)]
        while stack:
            x, y = stack.pop()
            for k in range(1, 9):
                dx, dy = DIRS[k]
                qx, qy = x + dx, y + dy
                if qx < x0 or qy < y0 or qx >= x0 + w or qy >= y0 + h or (qx, qy) in seen: continue
                if self.step(x, y, k) < 0: continue
                seen.add((qx, qy)); stack.append((qx, qy))
        return seen

    def cell_value(self, x, y):
        if x < 0 or y < 0 or x >= self.W or y >= self.H or self.land[y, x]: return 0
        c = int(self.weight[y, x])
        return STEP_COST.index(c) if c in STEP_COST else -1

    def representative(self, bx, by):
        key = (bx, by)
        if key in self.cache: return self.cache[key]
        chosen = (bx * BLOCK + 3, by * BLOCK + 3); best = 0; crossing = False
        for radius in range(1, 5):
            for y in range(4 - radius, 4 + radius):
                for x in range(4 - radius, 4 + radius):
                    px, py = bx * BLOCK + x, by * BLOCK + y
                    v = self.cell_value(px, py)
                    if v == 0 or (crossing and v <= best): continue
                    f = self.reachable(bx * BLOCK, by * BLOCK, 9, 9, px, py)
                    ox, oy = bx * BLOCK, by * BLOCK
                    left = any((ox, oy + i) in f for i in range(9)); right = any((ox + 8, oy + i) in f for i in range(9))
                    top = any((ox + i, oy) in f for i in range(9)); bottom = any((ox + i, oy + 8) in f for i in range(9))
                    connects = (left and right) or (top and bottom)
                    if connects or not crossing:
                        chosen = (px, py); best = v; crossing = connects
        self.cache[key] = chosen
        return chosen

    def dist(self, bx, by, goals):
        """Dijkstra from representative(b) in the 25x25 window; returns {goal: cost}."""
        sx, sy = self.representative(bx, by)
        x0, y0 = bx * BLOCK - 8, by * BLOCK - 8
        reach = self.reachable(x0, y0, 25, 25, sx, sy)
        wanted = {g for g in goals if g in reach}
        costs = {(sx, sy): 0}; closed = set(); heap = [(0, sx, sy)]
        while heap and wanted:
            c, x, y = heapq.heappop(heap)
            if (x, y) in closed or costs.get((x, y)) != c: continue
            closed.add((x, y)); wanted.discard((x, y))
            for k in CELL_ORDER:
                dx, dy = DIRS[k]; qx, qy = x + dx, y + dy
                if qx < x0 or qy < y0 or qx >= x0 + 25 or qy >= y0 + 25 or (qx, qy) in closed: continue
                s = self.step(x, y, k)
                if s < 0: continue
                n = c + s
                if n >= costs.get((qx, qy), 1 << 60): continue
                costs[(qx, qy)] = n; heapq.heappush(heap, (n, qx, qy))
        return costs

    def raw(self, bx, by, bw, bh):
        key = ('raw', bx, by)
        if key in self.cache: return self.cache[key]
        goals = []
        for k in range(1, 9):
            qx, qy = bx + DIRS[k][0], by + DIRS[k][1]
            if 0 <= qx < bw and 0 <= qy < bh: goals.append(self.representative(qx, qy))
        costs = self.dist(bx, by, goals)
        res = []
        for k in range(1, 9):
            qx, qy = bx + DIRS[k][0], by + DIRS[k][1]
            if 0 <= qx < bw and 0 <= qy < bh and self.representative(qx, qy) in costs:
                res.append(min(costs[self.representative(qx, qy)] >> 7, 32767))
            else: res.append(-1)
        self.cache[key] = res
        return res

    def edge(self, bx, by, k, bw, bh):
        qx, qy = bx + DIRS[k][0], by + DIRS[k][1]
        if not (0 <= bx < bw and 0 <= by < bh and 0 <= qx < bw and 0 <= qy < bh): return -1
        a = self.raw(bx, by, bw, bh)[k - 1]; b = self.raw(qx, qy, bw, bh)[(k + 3) & 7]
        return min(a, b)
