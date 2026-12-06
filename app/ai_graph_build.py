"""Генератор старого AI-графа (ID_AIGRAPH) по рельефу.

Перенос алгоритма из ataman-mp (source/documents/ai_graph_preview_builder.cpp) на Python.
СТАТУС: версия без объектов (деревья, здания, мосты не учитываются) и без воды.
Правильность проверяется сравнением с оригинальными графами игры: tests/test_ai_graph_build.py.

Геометрия: вершина рельефа = 1 мировая единица, плитка рельефа = 2 единицы, клетка графа = 4 единицы
(8x8 «AI-плиток» по 0,5). Вес ребра = (стоимость кратчайшего пути между представителями клеток) // 128.
"""
import heapq
import math

import numpy as np

import ai_graph as A

TILES = 8                      # AI-плиток на клетку графа
MAX_H = 0x1FF
WALK_SLOPE = 40.0
FLY_SLOPE = 60.0
PROFILE_H = (2.0, 0.4, 1.0, 1.6, 2.2, 1.7, 3.0, 6.0)
ROUTE_COST = (-1, 25600, 30700, 35800, 12280, 14320, 16380, 3580,
              4095, 4605, 5120, 1638, 1842, 2048, 1024, 1228)
TERRAIN_INDEX = (
    (0, 0, 1, 1, 1, 1, 4, 7, 11, 12, 14, 14, 15, 15, 15, 15),
    (0, 0, 1, 1, 1, 1, 4, 7, 11, 12, 13, 13, 13, 13, 13, 13),
    (0, 0, 1, 1, 1, 1, 4, 7, 8, 9, 10, 10, 10, 10, 10, 10),
    (0, 0, 1, 1, 1, 1, 4, 5, 6, 6, 6, 6, 6, 6, 6, 6),
    (0, 0, 1, 1, 1, 1, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3))
STAR3 = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]
STAR5 = [(-2, 0), (-1, -1), (-1, 0), (-1, 1), (0, -2), (0, -1), (0, 0), (0, 1), (0, 2),
         (1, -1), (1, 0), (1, 1), (2, 0)]
STAR7 = [(-3, 0)] + [(dx, dy) for dx in (-2, -1, 0, 1, 2) for dy in (-3, -2, -1, 0, 1, 2, 3)
                     if (dx, dy) in {(-2, -2), (-2, -1), (-2, 0), (-2, 1), (-2, 2), (-1, -2), (-1, -1),
                                     (-1, 0), (-1, 1), (-1, 2), (0, -3), (0, -2), (0, -1), (0, 0), (0, 1),
                                     (0, 2), (0, 3), (1, -2), (1, -1), (1, 0), (1, 1), (1, 2), (2, -2),
                                     (2, -1), (2, 0), (2, 1), (2, 2)}] + [(3, 0)]
GRAD = [(1, 0), (-1, 0), (0, 1), (0, -1), (2, 0), (1, -1), (1, 0), (1, 1), (0, -2), (0, -1), (0, 0),
        (0, 1), (0, 2), (-1, -1), (-1, 0), (-1, 1), (-2, 0)]
# направления графа (порядок файла S,SW,W,NW,N,NE,E,SE) -> (dx,dy); см. ai_graph.DIRS
DIR_DELTA = {0: (0, -1), 1: (-1, -1), 2: (-1, 0), 3: (-1, 1), 4: (0, 1), 5: (1, 1), 6: (1, 0), 7: (1, -1)}
Z_DIV = 65534.0


def navigation_heights(mpr):
    """Высоты AI-плиток (в мировых единицах), формула ataman navigationHeightSample (Land)."""
    vx, vy = mpr.world_w + 1, mpr.world_h + 1
    h = np.zeros((vy, vx), dtype=np.float64)
    for (sx, sy), s in mpr.sectors.items():
        for r in range(33):
            gy = sy * 32 + r
            if gy >= vy:
                continue
            row = s.land_vertices[r]
            for c in range(33):
                gx = sx * 32 + c
                if gx < vx:
                    h[gy, gx] = row[c].z
    z = h * mpr.max_z / Z_DIV
    ax, ay = (vx - 1) * 2, (vy - 1) * 2
    out = np.zeros((ay, ax), dtype=np.float64)
    qx = np.arange(ax) // 2
    qy = np.arange(ay) // 2
    right = (np.arange(ax) & 1).astype(bool)[None, :]
    bottom = (np.arange(ay) & 1).astype(bool)[:, None]
    z00 = z[qy][:, qx]
    z10 = z[qy][:, qx + 1]
    z01 = z[qy + 1][:, qx]
    z11 = z[qy + 1][:, qx + 1]
    a = z01 / 4 + z10 / 4 + z00 / 2
    b = z00 / 4 + z11 / 4 + z10 / 2
    c_ = z00 / 4 + z11 / 4 + z01 / 2
    d = z01 / 4 + z10 / 4 + z11 / 2
    out = np.where(~right & ~bottom, a, np.where(right & ~bottom, b, np.where(~right & bottom, c_, d)))
    return out


def _grid_from(mpr, which):
    """Вершины 'land' или 'water' в общую сетку; для воды вне активных секторов 0."""
    vx, vy = mpr.world_w + 1, mpr.world_h + 1
    h = np.zeros((vy, vx), dtype=np.float64)
    for (sx, sy), s in mpr.sectors.items():
        grid = s.land_vertices if which == 'land' else s.water_vertices
        if grid is None:
            continue
        for r in range(33):
            gy = sy * 32 + r
            if gy >= vy:
                continue
            for c in range(33):
                gx = sx * 32 + c
                if gx < vx:
                    h[gy, gx] = grid[r][c].z
    return h


def _ai_heights(h, max_z):
    z = h * max_z / Z_DIV
    vy, vx = h.shape
    ax, ay = (vx - 1) * 2, (vy - 1) * 2
    qx = np.arange(ax) // 2
    qy = np.arange(ay) // 2
    right = (np.arange(ax) & 1).astype(bool)[None, :]
    bottom = (np.arange(ay) & 1).astype(bool)[:, None]
    z00 = z[qy][:, qx]; z10 = z[qy][:, qx + 1]; z01 = z[qy + 1][:, qx]; z11 = z[qy + 1][:, qx + 1]
    a = z01 / 4 + z10 / 4 + z00 / 2
    b = z00 / 4 + z11 / 4 + z10 / 2
    c_ = z00 / 4 + z11 / 4 + z01 / 2
    d = z01 / 4 + z10 / 4 + z11 / 2
    return np.where(~right & ~bottom, a, np.where(right & ~bottom, b, np.where(~right & bottom, c_, d)))


def quantized_depth(depth, max_z):
    q = np.clip(np.rint(depth * (MAX_H / max_z)), 0, 1020).astype(np.int64)
    return np.where(q > 62, 63, q)


def water_info(mpr, land_ai, types_ai):
    """(глубина воды в мировых ед. на AI-плитку, типы с учётом воды).

    Вода активна, если сектор с водой и материал плитки != -1 и тип материала 2 или 3
    (eTerrainUntexturedWater / eTerrainWater). Тип поверхности под водой = тип плитки воды."""
    if not any(s.has_water for s in mpr.sectors.values()):
        return np.zeros_like(land_ai), types_ai
    over = _ai_heights(_grid_from(mpr, 'water'), mpr.max_z)
    nx, ny = mpr.n_x_sector * 16, mpr.n_y_sector * 16
    mat = np.full((ny, nx), -1, dtype=np.int64)
    wtype = np.zeros((ny, nx), dtype=np.uint8)
    for (sx, sy), s in mpr.sectors.items():
        if not s.has_water:
            continue
        for r in range(16):
            for c in range(16):
                m = s.water_material[r][c]
                mat[sy * 16 + r, sx * 16 + c] = m
                tl = s.water_tiles[r][c]
                i = tl.texture * 64 + tl.index
                wtype[sy * 16 + r, sx * 16 + c] = mpr.tile_types[i] if 0 <= i < len(mpr.tile_types) else 0
    mtype = np.array([int(m[0]) for m in mpr.materials] + [-99], dtype=np.int64)
    kind = np.where(mat >= 0, mtype[np.minimum(mat, len(mpr.materials))], -99)
    active = (mat != -1) & ((kind == 2) | (kind == 3))
    rep = lambda a: np.repeat(np.repeat(a, 4, axis=0), 4, axis=1)
    active, wtype = rep(active), rep(wtype)
    depth = np.where(active, np.maximum(0.0, over - land_ai), 0.0)
    qd = quantized_depth(depth, mpr.max_z)
    types = np.where((qd > 0), wtype, types_ai)
    return depth, types


def tile_types(mpr):
    """Тип поверхности каждой AI-плитки (плитка рельефа 2 ед. = 4 AI-плитки)."""
    nx, ny = mpr.n_x_sector * 16, mpr.n_y_sector * 16
    t = np.zeros((ny, nx), dtype=np.uint8)
    for (sx, sy), s in mpr.sectors.items():
        for r in range(16):
            for c in range(16):
                tl = s.land_tiles[r][c]
                i = tl.texture * 64 + tl.index
                t[sy * 16 + r, sx * 16 + c] = mpr.tile_types[i] if 0 <= i < len(mpr.tile_types) else 0
    return np.repeat(np.repeat(t, 4, axis=0), 4, axis=1)


def elevation_multiplier(delta, max_z, flying):
    zmul = MAX_H / max_z
    world = abs(delta / zmul)
    ang = abs(math.degrees(math.atan2(world, 0.5)))
    if ang > (FLY_SLOPE if flying else WALK_SLOPE):
        return -1
    if flying:
        return 1024
    s = math.sin(math.radians(ang))
    m = (1.0 + s * s) ** 2
    if delta < 0:
        m = 1.0 / math.sqrt(m)
    return int(round(m * 1024.0))


def terrain_class(speed, cost, danger=False):
    if speed < 0 or cost > 70:
        return 0
    si = max(0, min(15, (speed + 50) // 102))
    c = cost * 2 if danger else cost
    if c < 10:
        ci = (0 if c < 2 else 1) if c < 3 else 2
    else:
        ci = 3 if c < 35 else 4
    return TERRAIN_INDEX[ci][si]


def expand_impassable(src, footprint):
    h, w = src.shape
    bad = np.zeros_like(src, dtype=bool)
    for dx, dy in footprint:
        sh = np.ones_like(bad)           # вне карты = блок
        ys0, ys1 = max(0, -dy), min(h, h - dy)
        xs0, xs1 = max(0, -dx), min(w, w - dx)
        sh[ys0:ys1, xs0:xs1] = src[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx] == 0
        bad |= sh
    out = src.copy()
    out[bad] = 0
    return out


def build_quality(mpr, traversal_cost, heights=None, types=None):
    """Возвращает (quality[8][ay][ax], qheights[ay][ax])."""
    H = navigation_heights(mpr) if heights is None else heights
    T = tile_types(mpr) if types is None else types
    D, T = water_info(mpr, H, T)
    qdepth = quantized_depth(D, mpr.max_z)
    ay, ax = H.shape
    qh = np.clip(np.rint(H * (MAX_H / mpr.max_z)), 0, MAX_H).astype(np.int64)
    slope = np.zeros((8, ay, ax), dtype=bool)
    for y in range(2, ay - 2):
        for x in range(2, ax - 2):
            ground = qh[y, x]
            diff = 0
            sel = 4
            for sel in range(4):
                dx, dy = GRAD[sel]
                test = abs(int(qh[y + dy, x + dx]) - int(ground))
                if test > diff:
                    diff = test
                    if elevation_multiplier(test, mpr.max_z, True) < 0:
                        break
            else:
                sel = 4
            if elevation_multiplier(diff, mpr.max_z, False) >= 0:
                continue
            fly_blocked = elevation_multiplier(diff, mpr.max_z, True) < 0
            for layer in range(0 if fly_blocked else 1, 8):
                slope[layer, y, x] = True
            dx, dy = GRAD[sel] if sel < 17 else GRAD[0]
            wx, wy = x + dx, y + dy
            if 0 <= wx < ax and 0 <= wy < ay:
                slope[5, wy, wx] = True
                slope[6, wy, wx] = True
            for k in range(4, 17):
                dx, dy = GRAD[k]
                if 0 <= x + dx < ax and 0 <= y + dy < ay:
                    slope[7, y + dy, x + dx] = True
    # класс по типу поверхности (скорость нейтральная 1024, стоимость из tiledesc)
    cls = np.zeros((ay, ax), dtype=np.uint8)
    lut = {}
    for layer in range(8):
        lut[layer] = np.array([terrain_class(1024, 1 if layer == 0 else traversal_cost.get(t, 1))
                               for t in range(16)], dtype=np.uint8)
    quality = np.zeros((8, ay, ax), dtype=np.uint8)
    for layer in range(8):
        raw = np.zeros(T.shape, dtype=np.uint8)
        speed = np.full(T.shape, 1024, dtype=np.int64)
        cost = np.array([1 if layer == 0 else traversal_cost.get(t, 1) for t in range(16)])[np.minimum(T, 15)].astype(np.int64)
        if layer != 0:
            unit = max(1, int(np.clip(round(PROFILE_H[layer] * MAX_H / mpr.max_z), 0, 1020)))
            wuh = 0 if layer == 1 else unit
            d = qdepth
            block = (d > 0) & ((d == 63) | (d >= wuh - 1))
            if wuh < 1024:
                deep = (d > 0) & ~block & (d > wuh // 2)
                shallow = (d > 0) & ~block & ~deep
                cost = np.where(deep, cost + 30, cost)
                speed = np.where(deep, (speed * 100) >> 7, np.where(shallow, (speed * 110) >> 7, speed))
            speed = np.where(block, -1, speed)
        for sp in np.unique(speed):
            for cs in np.unique(cost[speed == sp]):
                m = (speed == sp) & (cost == cs)
                raw[m] = terrain_class(int(sp), int(cs))
        fp = STAR3 if layer <= 4 else (STAR5 if layer <= 6 else STAR7)
        q = expand_impassable(raw, fp)
        q[:3, :] = 0; q[-3:, :] = 0; q[:, :3] = 0; q[:, -3:] = 0
        q[slope[layer]] = 0
        quality[layer] = q
    return quality, qh


def edge_costs(quality_layer, qh, max_z, layer):
    """[ay][ax][8] стоимость шага (-1 нельзя)."""
    ay, ax = quality_layer.shape
    out = np.full((ay, ax, 8), -1, dtype=np.int64)
    route = np.array(ROUTE_COST, dtype=np.int64)
    cache = {}
    for d, (dx, dy) in DIR_DELTA.items():
        ys0, ys1 = max(0, -dy), min(ay, ay - dy)
        xs0, xs1 = max(0, -dx), min(ax, ax - dx)
        nq = quality_layer[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx]
        delta = qh[ys0 + dy:ys1 + dy, xs0 + dx:xs1 + dx] - qh[ys0:ys1, xs0:xs1]
        for dv in np.unique(delta):
            if int(dv) not in cache:
                cache[int(dv)] = elevation_multiplier(int(dv), max_z, layer == 0)
        elev = np.vectorize(lambda v: cache[int(v)])(delta) if delta.size else delta
        step = route[nq]
        ok = (nq != 0) & (elev >= 0) & (step >= 0)
        cost = (step * elev) >> 10
        cost = (cost * (1448 if dx and dy else 1024)) >> 10
        sub = out[ys0:ys1, xs0:xs1, d]
        sub[ok] = cost[ok]
    return out


def crossing_candidates(quality_layer, costs, gx, gy):
    ay, ax = quality_layer.shape
    lx, ly = gx * TILES, gy * TILES
    hx, hy = min(ax - 1, lx + TILES), min(ay - 1, ly + TILES)
    lw = hx - lx + 1
    comp = {}
    crosses = []
    for sy in range(ly, hy + 1):
        for sx in range(lx, hx + 1):
            if (sx, sy) in comp or not quality_layer[sy, sx]:
                continue
            cid = len(crosses)
            comp[(sx, sy)] = cid
            stack = [(sx, sy)]
            L = R = T = B = False
            while stack:
                x, y = stack.pop()
                L |= x == lx; R |= x == hx; T |= y == ly; B |= y == hy
                for d in range(8):
                    dx, dy = DIR_DELTA[d]
                    nx, ny = x + dx, y + dy
                    if nx < lx or nx > hx or ny < ly or ny > hy or costs[y, x, d] < 0:
                        continue
                    if (nx, ny) not in comp:
                        comp[(nx, ny)] = cid
                        stack.append((nx, ny))
            crosses.append((L and R) or (T and B))
    res = [[False] * TILES for _ in range(TILES)]
    for y in range(TILES):
        for x in range(TILES):
            c = comp.get((lx + x, ly + y))
            if c is not None:
                res[y][x] = crosses[c]
    return res


def build_layer(quality_layer, costs, gw, gh):
    ay, ax = quality_layer.shape
    rep = {}
    packed = {}
    for gy in range(gh):
        for gx in range(gw):
            cc = crossing_candidates(quality_layer, costs, gx, gy)
            best = (gx * 8 + 3, gy * 8 + 3)
            bq = 0
            found = False
            for size in range(2, TILES + 1, 2):
                off = (TILES - size) // 2
                for ly_ in range(off, off + size):
                    for lx_ in range(off, off + size):
                        cx, cy = gx * 8 + lx_, gy * 8 + ly_
                        cq = int(quality_layer[cy, cx])
                        if cq <= 0:
                            continue
                        crosses = cc[ly_][lx_]
                        if cq > bq or not found:
                            if crosses or not found:
                                best = (cx, cy); bq = cq; found = crosses
            rep[(gx, gy)] = best
            packed[(gx, gy)] = ((best[1] - gy * 8) << 4) | (best[0] - gx * 8)
    weights = np.full((gh, gw, 8), -1, dtype=np.int64)
    for gy in range(gh):
        for gx in range(gw):
            sx, sy = rep[(gx, gy)]
            lowx, lowy = max(0, (gx - 1) * 8), max(0, (gy - 1) * 8)
            highx, highy = min(ax, (gx + 2) * 8 + 1), min(ay, (gy + 2) * 8 + 1)
            dest = {}
            for d in range(8):
                dx, dy = DIR_DELTA[d]
                ngx, ngy = gx + dx, gy + dy
                if not (0 <= ngx < gw and 0 <= ngy < gh):
                    continue
                px, py = rep[(ngx, ngy)]
                if lowx <= px < highx and lowy <= py < highy:
                    dest.setdefault((px, py), []).append(d)
            if not dest:
                continue
            remaining = set(dest)
            dist = {(sx, sy): 0}
            pq = [(0, sx, sy)]
            while pq and remaining:
                dcur, x, y = heapq.heappop(pq)
                if dcur != dist.get((x, y)):
                    continue
                remaining.discard((x, y))
                if not remaining:
                    break
                for d in range(8):
                    c = costs[y, x, d]
                    if c < 0:
                        continue
                    dx, dy = DIR_DELTA[d]
                    nx, ny = x + dx, y + dy
                    if nx < lowx or nx >= highx or ny < lowy or ny >= highy:
                        continue
                    nd = dcur + int(c)
                    if nd < dist.get((nx, ny), 1 << 60):
                        dist[(nx, ny)] = nd
                        heapq.heappush(pq, (nd, nx, ny))
            for p, ds in dest.items():
                if p in dist:
                    for d in ds:
                        weights[gy, gx, d] = min(32767, dist[p] // 128)
    # makeConsistent
    for gy in range(gh):
        for gx in range(gw):
            for d in range(8):
                dx, dy = DIR_DELTA[d]
                nx, ny = gx + dx, gy + dy
                if not (0 <= nx < gw and 0 <= ny < gh):
                    continue
                opp = next(k for k, v in DIR_DELTA.items() if v == (-dx, -dy))
                m = min(weights[gy, gx, d], weights[ny, nx, opp])
                weights[gy, gx, d] = m
                weights[ny, nx, opp] = m
    return weights, packed


def traversal_costs_from_game(aiinfo_res):
    from resfile import ResFile
    from reg_file import RegFile
    with ResFile(aiinfo_res) as r:
        rf = RegFile(r.open('tiledesc.reg').read())
    out = {}
    for s in rf.sections:
        try:
            t = int(s.name)
        except ValueError:
            continue
        for k in s.keys:
            if k.name.lower() == 'costmul':
                out[t] = k.value
    return out
