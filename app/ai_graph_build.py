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


# ---------------------------------------------------------------- объекты
SKIPPED = []
BLOCKING, HARD, EASY, DANGER, BRIDGE, IGNORED = range(6)


def _rot(q, v):
    """runtimeNavigationRotateVector: кватернион раскрывается в матрицу БЕЗ нормализации."""
    x, y, z, w = q
    x2, y2, z2 = x + x, y + y, z + z
    wx2, wy2, wz2 = x2 * w, y2 * w, z2 * w
    xx2, xy2, xz2 = x2 * x, x2 * y, z2 * x
    yy2, yz2, zz2 = y2 * y, z2 * y, z2 * z
    m00 = 1 - (zz2 + yy2); m01 = xy2 - wz2; m02 = xz2 + wy2
    m10 = xy2 + wz2; m11 = 1 - (zz2 + xx2); m12 = yz2 - wx2
    m20 = xz2 - wy2; m21 = yz2 + wx2; m22 = 1 - (yy2 + xx2)
    return (m02 * v[2] + m01 * v[1] + m00 * v[0],
            m12 * v[2] + m10 * v[0] + m11 * v[1],
            m22 * v[2] + m20 * v[0] + m21 * v[1])


_FACE_NORMALS = ((0, 0, -1), (-1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0), (0, -1, 0))
_FACE_WALK = (1, 0, 2, 6, 7, 5, 1, 0)


def _upper_mask(q):
    m = 0
    for f, n in enumerate(_FACE_NORMALS):
        if _rot(q, n)[2] > 0:
            m |= 1 << f
    return m


def _part_kind(name):
    u = name.upper()
    if u.startswith('BASE'):
        return BRIDGE
    if u.startswith('CROWN'):
        return EASY
    if u.startswith('EMPTY'):
        return IGNORED
    return BLOCKING


def _ai_coord(v):
    return round(v / 0.5 - 0.5)          # nearbyint: до чётного, как round() в Python


def sample_box(corners, upper_mask, ax, ay):
    """sampleCollisionBoxFaces: {индекс плитки: [min, max, has_min, has_max]} (numpy-версия)."""
    P = np.array(corners, dtype=np.float64)
    acc_min = {}
    acc_max = {}
    for face in range(1, 7):
        c = P[_FACE_WALK[face]]
        A = P[_FACE_WALK[face - 1]] - c
        Bv = P[_FACE_WALK[face + 1]] - c
        upper = bool(upper_mask & (1 << (face - 1)))
        if upper_mask == 0:
            n = np.cross(A, Bv)
            if face & 1:
                n = -n
            upper = n[2] > 0
        pa = math.hypot(A[0], A[1]); pb = math.hypot(Bv[0], Bv[1])
        sa = max(2, int(round(pa / 0.5 * 1.5)) + 2)
        sb = max(2, int(round(pb / 0.5 * 1.5)) + 2)
        fa = ((np.arange(sa) + 0.5) / sa)[:, None]
        fb = ((np.arange(sb) + 0.5) / sb)[None, :]
        px = (c[0] + fa * A[0] + fb * Bv[0]).ravel()
        py = (c[1] + fa * A[1] + fb * Bv[1]).ravel()
        pz = (c[2] + fa * A[2] + fb * Bv[2]).ravel()
        x = np.rint(px / 0.5 - 0.5).astype(np.int64)
        y = np.rint(py / 0.5 - 0.5).astype(np.int64)
        ok = (x >= 0) & (y >= 0) & (x < ax) & (y < ay)
        if not ok.any():
            continue
        idx = y[ok] * ax + x[ok]
        z = pz[ok]
        order = np.argsort(idx, kind='stable')
        idx, z = idx[order], z[order]
        uniq, start = np.unique(idx, return_index=True)
        zmax = np.maximum.reduceat(z, start)
        zmin = np.minimum.reduceat(z, start)
        target = acc_max if upper else acc_min
        for t, lo, hi in zip(uniq.tolist(), zmin.tolist(), zmax.tolist()):
            if upper:
                target[t] = max(target.get(t, -1e30), hi)
            else:
                target[t] = min(target.get(t, 1e30), lo)
    out = {}
    for t in set(acc_min) | set(acc_max):
        out[t] = [acc_min.get(t, 1e30), acc_max.get(t, -1e30), t in acc_min, t in acc_max]
    return out


def object_proxies(mob_path, figures_res, accumulate=True):
    """[(object_id, kind, corners(8), upper_mask)] для всех статических объектов .mob."""
    import mob_scene, fig_parser, mob_parser
    from resfile import ResFile
    fields = mob_parser.parse_chunks(open(mob_path, 'rb').read())
    sec = mob_scene._find_objsection(fields)
    objs = mob_scene._extract_scene_objects(sec, include_units=False, keep_field_ref=True)
    res = ResFile(figures_res)
    cache = {}
    out = []
    for o in objs:
        if o.kind not in ('object', 'lever', 'torch') or o.field is None:
            continue
        rot_f = mob_parser.find_first(o.field.children, 'ID_OBJROTATION')
        q = tuple(rot_f.value) if rot_f is not None and rot_f.value else (1.0, 0.0, 0.0, 0.0)
        q = (q[1], q[2], q[3], q[0])        # в .mob кватернион W,X,Y,Z; _rot ждёт x,y,z,w (так совпадение с оригиналом выше)
        key = (o.template.lower(), tuple(o.body_parts or ()))
        if key not in cache:
            parts = mob_scene.resolve_model_parts(o.template, res, o.body_parts or None)
            lst = []
            for data, name, off in (parts or []):
                if data[:4] != b'FIG8':
                    continue
                f = fig_parser.parse(data, name)
                cen, mn, mx = f.center[0], f.fmin[0], f.fmax[0]
                lo = tuple(cen[k] + mn[k] + (off[k] if accumulate else 0) for k in range(3))
                hi = tuple(cen[k] + mx[k] + (off[k] if accumulate else 0) for k in range(3))
                lst.append((name, lo, hi))
            cache[key] = lst
        out.append((o, q, cache[key]))
    return out


def rasterize_objects(proxies, H, max_z):
    """-> (collisions {tile: [(minq, maxq, kind), ...]}, bridges {tile: (minq, maxq)})."""
    ay, ax = H.shape
    coll = {}
    bridges = {}
    for oi, (o, q, parts) in enumerate(proxies):
        ix, iy = _ai_coord(o.x), _ai_coord(o.y)
        if 0 <= ix < ax and 0 <= iy < ay:
            surf = int(np.clip(round(H[iy, ix] * 511.0 / max_z), 0, 511)) * max_z / 511.0
        else:
            surf = 0.0
        base = (o.x, o.y, surf + o.z)
        umask = _upper_mask(q)
        pend = {}
        pend_b = {}
        for name, lo, hi in parts:
            kind = _part_kind(name)
            if kind == IGNORED:
                continue
            corners = []
            for z in range(2):
                for y in range(2):
                    for x in range(2):
                        loc = (hi[0] if x else lo[0], hi[1] if y else lo[1], hi[2] if z else lo[2])
                        r = _rot(q, loc)
                        corners.append((r[0] + base[0], r[1] + base[1], r[2] + base[2]))
            if max(c[2] for c in corners) <= min(c[2] for c in corners):
                continue
            if max(abs(v) for c in corners for v in c) > 5000:     # мусорные границы модели
                SKIPPED.append((o.template, name))
                continue
            samples = sample_box(corners, umask, ax, ay)
            for t, (mn, mxv, hmn, hmx) in samples.items():
                if kind != BRIDGE:
                    p = pend.get(t)
                    if p is None:
                        p = pend[t] = [1e30, -1e30, False, False, kind]
                    if hmn: p[0] = min(p[0], mn); p[2] = True
                    if hmx: p[1] = max(p[1], mxv); p[3] = True
                    if hmx and kind < p[4]:
                        p[4] = kind
                else:
                    p = pend_b.get(t)
                    if p is None:
                        p = pend_b[t] = [1e30, -1e30, False, False]
                    if hmn: p[0] = min(p[0], mn); p[2] = True
                    if hmx: p[1] = max(p[1], mxv); p[3] = True
        for t, (mn, mxv, hmn, hmx) in pend_b.items():
            if not (hmn and hmx):
                continue
            a = int(np.clip(round(mn * 511.0 / max_z), 0, 1020))
            b = int(np.clip(round(mxv * 511.0 / max_z), 0, 1020))
            if a >= b:
                continue
            old = bridges.get(t)
            bridges[t] = (a, b) if old is None else (min(old[0], a), max(old[1], b))
        for t, (mn, mxv, hmn, hmx, kind) in pend.items():
            if not (hmn and hmx) or mn >= mxv:
                continue
            a = int(np.clip(round(mn * 511.0 / max_z), 0, 1020))
            b = int(np.clip(round(mxv * 511.0 / max_z), 0, 1020))
            coll.setdefault(t, []).append((a, b, kind))
    return coll, bridges


def build_quality(mpr, traversal_cost, heights=None, types=None, proxies=None):
    """Возвращает (quality[8][ay][ax], qheights[ay][ax])."""
    H = navigation_heights(mpr) if heights is None else heights
    T = tile_types(mpr) if types is None else types
    D, T = water_info(mpr, H, T)
    qdepth = quantized_depth(D, mpr.max_z)
    ay, ax = H.shape
    coll, bridges = ({}, {})
    if proxies:
        coll, bridges = rasterize_objects(proxies, H, mpr.max_z)
    ay, ax = H.shape
    qh = np.clip(np.rint(H * (MAX_H / mpr.max_z)), 0, MAX_H).astype(np.int64)
    for t, (a, b) in bridges.items():
        yy, xx = divmod(t, ax)
        qh[yy, xx] = max(qh[yy, xx], b)
        qdepth[yy, xx] = 0
        T[yy, xx] = 7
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
        danger = np.zeros(T.shape, dtype=bool)
        special = {}
        if coll:
            unit_h = max(1, int(np.clip(round(PROFILE_H[layer] * MAX_H / mpr.max_z), 0, 1020)))
            for t, lst in coll.items():
                yy, xx = divmod(t, ax)
                sp, cs = int(speed[yy, xx]), int(cost[yy, xx])
                dg = False
                tmin = int(qh[yy, xx]) + (int(qdepth[yy, xx]) if layer == 0 else 0)
                tmax = tmin + unit_h
                for (a, b, kind) in lst:
                    if kind in (IGNORED, EASY, BRIDGE):
                        continue
                    if kind == DANGER:
                        dg = True
                        continue
                    if sp < 0 or a > tmax or b < tmin:
                        continue
                    a2, b2 = max(a, tmin), min(b, tmax)
                    frac = (b2 - a2) / max(1, tmax - tmin)
                    hard, sc = (290, 7) if kind == BLOCKING else (20, 2)
                    cs += int(math.floor(hard * frac + 0.5))
                    sp = int(math.floor(sp * math.exp(math.log(0.6) * frac * sc) + 0.5))
                special[(yy, xx)] = terrain_class(sp, cs, dg)
        for sp in np.unique(speed):
            for cs in np.unique(cost[speed == sp]):
                m = (speed == sp) & (cost == cs)
                raw[m] = terrain_class(int(sp), int(cs))
        for (yy, xx), cl in special.items():
            raw[yy, xx] = cl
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
