"""
Terrain editing on a parsed MprFile (heights, normals, tiles, blank maps).

Conventions (checked on the real maps):
  * land_vertices[y][x] inside a sector; sector (sx, sy) covers world vertices
    x = sx*32 .. sx*32+32, y = sy*32 .. sy*32+32. The outermost row/column of
    a sector is stored again by its neighbour, so a changed vertex is written
    to every sector that holds a copy.
  * z is uint16 scaled by mpr.max_z (world height = z * max_z / 65535).
  * normal = normalize(-dh/dx, -dh/dy, 1) from central differences (median
    error against the game's stored normals: 4 degrees), packed as
    nz*1000 << 22 | (nx*1000+1000) << 11 | (ny*1000+1000).
"""
import math
from collections import Counter

import mpr_parser as P

FLAT_NORMAL = (1000 << 22) | (1000 << 11) | 1000      # (0, 0, 1) -- the game's most common value


def pack_normal(nx, ny, nz):
    return ((max(0, min(1000, round(nz * 1000))) << 22)
            | (max(0, min(2000, round(nx * 1000) + 1000)) << 11)
            | max(0, min(2000, round(ny * 1000) + 1000)))


def _copies(mpr, wx, wy):
    """[(sector, row, col)] of every stored copy of world vertex (wx, wy)."""
    out = []
    for sx in {wx // 32, (wx - 1) // 32}:
        for sy in {wy // 32, (wy - 1) // 32}:
            sec = mpr.sectors.get((sx, sy))
            if sec is None:
                continue
            col, row = wx - sx * 32, wy - sy * 32
            if 0 <= col <= 32 and 0 <= row <= 32:
                out.append((sec, row, col))
    return out


def in_range(mpr, wx, wy):
    return 0 <= wx <= mpr.world_w and 0 <= wy <= mpr.world_h


def get_z(mpr, wx, wy):
    """Raw uint16 height of a world vertex."""
    c = _copies(mpr, wx, wy)
    sec, row, col = c[0]
    return sec.land_vertices[row][col].z


def get_height(mpr, wx, wy):
    wx = max(0, min(mpr.world_w, wx))
    wy = max(0, min(mpr.world_h, wy))
    return get_z(mpr, wx, wy) * mpr.max_z / 65535.0


def set_z(mpr, wx, wy, z):
    z = max(0, min(65535, int(round(z))))
    for sec, row, col in _copies(mpr, wx, wy):
        sec.land_vertices[row][col].z = z


def _touched_sectors(mpr, wx, wy):
    return {(sec.x, sec.y) for sec, _r, _c in _copies(mpr, wx, wy)}


def recompute_normals(mpr, x0, y0, x1, y1):
    """Re-derives normals of world vertices in [x0..x1] x [y0..y1] (inclusive)."""
    for wy in range(max(0, y0), min(mpr.world_h, y1) + 1):
        for wx in range(max(0, x0), min(mpr.world_w, x1) + 1):
            dx = (get_height(mpr, wx + 1, wy) - get_height(mpr, wx - 1, wy)) / 2.0
            dy = (get_height(mpr, wx, wy + 1) - get_height(mpr, wx, wy - 1)) / 2.0
            ln = math.sqrt(dx * dx + dy * dy + 1.0)
            pn = pack_normal(-dx / ln, -dy / ln, 1.0 / ln)
            for sec, row, col in _copies(mpr, wx, wy):
                sec.land_vertices[row][col].packed_normal = pn


def apply_brush(mpr, cx, cy, radius, mode, strength=1.0, level=None):
    """Raises/lowers/smooths/flattens terrain around world point (cx, cy).
    mode: 'raise' | 'lower' (strength = world units at the centre),
          'smooth' (strength 0..1 blend to neighbour average),
          'flatten' (blend toward `level` in world units; strength 0..1).
    Weight falls off as a cosine bell. Returns the set of (sx, sy) sectors
    whose heights changed (so the caller can rebuild them)."""
    r = float(radius)
    x0, x1 = int(math.floor(cx - r)), int(math.ceil(cx + r))
    y0, y1 = int(math.floor(cy - r)), int(math.ceil(cy + r))
    scale = 65535.0 / mpr.max_z
    plan = []
    for wy in range(max(0, y0), min(mpr.world_h, y1) + 1):
        for wx in range(max(0, x0), min(mpr.world_w, x1) + 1):
            d = math.hypot(wx - cx, wy - cy)
            if d > r:
                continue
            w = 0.5 * (1.0 + math.cos(math.pi * d / r)) if r > 0 else 1.0
            cur = get_z(mpr, wx, wy)
            if mode == 'raise':
                new = cur + strength * w * scale
            elif mode == 'lower':
                new = cur - strength * w * scale
            elif mode == 'smooth':
                avg = sum(get_height(mpr, wx + dx, wy + dy)
                          for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))) / 4.0 * scale
                new = cur + (avg - cur) * min(1.0, strength * w)
            elif mode == 'flatten':
                if level is None:
                    raise ValueError('flatten needs a level')
                new = cur + (level * scale - cur) * min(1.0, strength * w)
            else:
                raise ValueError('unknown mode %s' % mode)
            plan.append((wx, wy, new))
    touched = set()
    for wx, wy, new in plan:           # all reads happen before any write
        set_z(mpr, wx, wy, new)
        touched |= _touched_sectors(mpr, wx, wy)
    if plan:
        recompute_normals(mpr, x0 - 1, y0 - 1, x1 + 1, y1 + 1)
        for wx, wy in ((x0 - 1, y0 - 1), (x1 + 1, y1 + 1)):
            pass
        # normals on the ring just outside also change -> their sectors count as touched
        for wy in range(max(0, y0 - 1), min(mpr.world_h, y1 + 1) + 1):
            for wx in range(max(0, x0 - 1), min(mpr.world_w, x1 + 1) + 1):
                touched |= _touched_sectors(mpr, wx, wy)
    return touched


def paint_tile(mpr, wx, wy, texture, index, rotation=0):
    """Sets the land tile covering world point (wx, wy). Returns its sector key."""
    sx, sy = int(wx) // 32, int(wy) // 32
    sec = mpr.sectors.get((sx, sy))
    if sec is None:
        return None
    col, row = (int(wx) - sx * 32) // 2, (int(wy) - sy * 32) // 2
    t = sec.land_tiles[row][col]
    t.texture, t.index, t.rotation = int(texture) & 255, int(index) & 63, int(rotation) & 3
    return (sx, sy)


def _tile_class():
    return P.Tile


def new_blank(template, n_x, n_y, level=None):
    """A flat n_x * n_y sector map that reuses the template's header
    (materials, tile types, texture set, zone name). `level` = world height
    of the plain (default: the template's lowest ground)."""
    if not (1 <= n_x <= 64 and 1 <= n_y <= 64):
        raise ValueError('размер карты: от 1 до 64 секторов по каждой стороне')
    m = P.MprFile()
    for a in ('zone_name', 'max_z', 'n_texture', 'texture_size', 'n_tile', 'tile_size'):
        setattr(m, a, getattr(template, a))
    m.materials = list(template.materials)
    m.tile_types = list(template.tile_types)
    m.anim_tiles = list(template.anim_tiles)
    m.n_x_sector, m.n_y_sector = n_x, n_y
    zs = [v.z for s in template.sectors.values() for r in s.land_vertices for v in r]
    z0 = min(zs) if level is None else max(0, min(65535, int(round(level * 65535.0 / m.max_z))))
    tiles = Counter()
    for s in template.sectors.values():
        for r in s.land_tiles:
            for t in r:
                tiles[(t.texture, t.index, t.rotation)] += 1
    (tex, idx, rot), _ = tiles.most_common(1)[0]
    packed = idx | (tex << 6) | (rot << 14)
    for sy in range(n_y):
        for sx in range(n_x):
            verts = [[P.Vertex(0, 0, z0, FLAT_NORMAL) for _ in range(P.N_VERTEX)] for _ in range(P.N_VERTEX)]
            tl = [[P.Tile(packed) for _ in range(P.N_TILE)] for _ in range(P.N_TILE)]
            m.sectors[(sx, sy)] = P.Sector(sx, sy, False, verts, tl)
    return m
