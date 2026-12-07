"""Текстуры домика охотника: одна атласная текстура 1024x1024 (DXT1) и раскладка UV по граням.

Атлас (доли от 1024):
  [0..512]x[0..512]      стена из брёвен (зеркальный 2x2-тайл)
  [512..1024]x[0..512]   доски (пол, дверь, мебель)
  [0..512]x[512..1024]   трава (рисуется кодом, бесшовная) для крыши
  [512..768]x[512..768]  спил бревна (торцы брёвен под крышей)
  [768..1024]x[512..768] кора (бока брёвен под крышей)
  [512..1024]x[768..800] плашки цвета для остальных материалов (стекло, железо, печь ...)
UV для повторяющихся текстур считаются проекцией по оси грани; треугольники режутся по границам тайлов,
чтобы повтор получался настоящим (иначе UV вышли бы за свою клетку атласа)."""
import math
import os

import numpy as np
from PIL import Image

import new_object as N

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'hut_textures')
ATLAS = 1024
# клетки (x0, y0, w, h) в пикселях
CELL = {'logwall': (0, 0, 512, 512), 'planks': (512, 0, 512, 512), 'grass': (0, 512, 512, 512),
        'ring': (512, 512, 256, 256), 'bark': (768, 512, 256, 256)}
PAL = (512, 768, 512, 32)
TILE_M = {'logwall': 1.6, 'planks': 1.3, 'grass': 2.0, 'bark': 1.2}      # метров на один повтор текстуры
WOOD = ('house_wood_dark', 'house_wood_light', 'red_wood')


def _mirror_tile(im, size):
    c = im.resize((size // 2, size // 2), Image.LANCZOS)
    out = Image.new('RGB', (size, size))
    out.paste(c, (0, 0))
    out.paste(c.transpose(Image.FLIP_LEFT_RIGHT), (size // 2, 0))
    out.paste(c.transpose(Image.FLIP_TOP_BOTTOM), (0, size // 2))
    out.paste(c.transpose(Image.ROTATE_180), (size // 2, size // 2))
    return out


def _grass(size=512, seed=7):
    """Бесшовная трава: несколько слоёв периодического шума + мелкие «травинки»."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), np.float32)
    for octave, w in ((4, 1.0), (8, 0.7), (16, 0.5), (32, 0.4), (128, 0.25)):
        n = rng.random((octave, octave)).astype(np.float32)
        up = np.kron(n, np.ones((size // octave, size // octave), np.float32))
        f = np.fft.fft2(up)
        fy = np.fft.fftfreq(size)[:, None]
        fx = np.fft.fftfreq(size)[None, :]
        g = np.exp(-(fx ** 2 + fy ** 2) * (size / octave) ** 2 * 1.6)
        acc += np.real(np.fft.ifft2(f * g)) * w
    acc = (acc - acc.min()) / (acc.max() - acc.min())
    streak = rng.random((size, size)).astype(np.float32)
    streak = np.real(np.fft.ifft2(np.fft.fft2(streak) * np.exp(-(np.fft.fftfreq(size)[:, None] ** 2) * 900
                                                                - (np.fft.fftfreq(size)[None, :] ** 2) * 6000)))
    streak = (streak - streak.min()) / (streak.max() - streak.min())
    t = np.clip(acc * 0.65 + streak * 0.35, 0, 1)
    dark, light, dry = np.array([28, 62, 20]), np.array([96, 150, 44]), np.array([120, 118, 52])
    col = dark[None, None] * (1 - t[..., None]) + light[None, None] * t[..., None]
    patch = np.clip((acc - 0.72) * 5, 0, 1)[..., None]
    col = col * (1 - 0.35 * patch) + dry[None, None] * 0.35 * patch
    return Image.fromarray(np.clip(col, 0, 255).astype(np.uint8), 'RGB')


def build_atlas(colors, assets=ASSETS):
    """-> (PIL RGBA 1024x1024, palette_uv {material: (u, v)})"""
    atlas = Image.new('RGBA', (ATLAS, ATLAS), (128, 128, 128, 255))

    def put(name, im):
        x, y, w, h = CELL[name]
        atlas.paste(im.convert('RGBA'), (x, y))

    def load(n):
        return Image.open(os.path.join(assets, n + '.jpg')).convert('RGB')
    put('logwall', _mirror_tile(load('logwall'), 512))
    put('planks', _mirror_tile(load('planks'), 512))
    put('grass', _grass(512))
    r = load('ring')
    cx, cy, half = r.width // 2, r.height // 2, 200
    put('ring', r.crop((cx - half, cy - half, cx + half, cy + half)).resize((256, 256), Image.LANCZOS))
    b = load('bark')
    put('bark', _mirror_tile(b, 256))
    pal, centres = N.palette_texture(colors, cols=16, tile=(32, 16))
    assert pal.width == PAL[2] and pal.height <= 256
    atlas.paste(pal, (PAL[0], PAL[1]))
    ph = pal.height
    uv = {m: ((PAL[0] + cu * PAL[2]) / ATLAS, (PAL[1] + cv * ph) / ATLAS) for m, (cu, cv) in centres.items()}
    return atlas, uv


def _cell_uv(name, fu, fv, inset=0.004):
    x, y, w, h = CELL[name]
    fu = min(max(fu, inset), 1 - inset)
    fv = min(max(fv, inset), 1 - inset)
    return ((x + fu * w) / ATLAS, (y + fv * h) / ATLAS)


def _clip(poly, axis, lo, hi):
    """Sutherland-Hodgman по полосе lo<=attr[axis]<=hi; вершина = кортеж (x,y,z,s,t), интерполируется линейно."""
    for sign, bound in ((1, lo), (-1, -hi)):
        out = []
        n = len(poly)
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            da, db = sign * a[axis] - bound, sign * b[axis] - bound
            if da >= 0:
                out.append(a)
            if (da >= 0) != (db >= 0):
                k = da / (da - db)
                out.append(tuple(a[j] + (b[j] - a[j]) * k for j in range(5)))
        poly = out
        if not poly:
            break
    return poly


def retexture(pos, tris, meta, part, pal_uv):
    """pos: [(x,y,z)] в игровых координатах; tris: [[(pi, ui)]*3]; meta: [(объект, материал)] на каждый треугольник.
    Возвращает (pos2, uv2, tris2)."""
    P = np.asarray(pos, float)
    # оси и центры брёвен по объектам
    boxes = {}
    for t, (obj, _m) in zip(tris, meta):
        for pi, _u in t:
            boxes.setdefault(obj, set()).add(pi)
    info = {}
    for obj, ids in boxes.items():
        q = P[sorted(ids)]
        lo, hi = q.min(0), q.max(0)
        info[obj] = (lo, hi, int(np.argmax(hi - lo)))

    pos2, pmap, uv2, umap, tris2 = [], {}, [], {}, []

    def pidx(p):
        k = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
        i = pmap.get(k)
        if i is None:
            i = pmap[k] = len(pos2)
            pos2.append(tuple(p))
        return i

    def uidx(uv):
        k = (round(uv[0], 5), round(uv[1], 5))
        i = umap.get(k)
        if i is None:
            i = umap[k] = len(uv2)
            uv2.append(uv)
        return i

    def flat(tri, uv):
        tris2.append([(pidx(P[pi]), uidx(uv)) for pi, _u in tri])

    for t, (obj, mat) in zip(tris, meta):
        a, b, c = (P[pi] for pi, _u in t)
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            continue
        n /= ln
        if mat not in WOOD:
            flat(t, pal_uv.get(mat, (0.7, 0.99)))
            continue
        lo, hi, ax = info[obj]
        name = None
        if obj.startswith('Log'):
            if abs(n[ax]) > 0.7:                                    # торец -> спил
                ctr = (lo + hi) / 2
                oth = [i for i in range(3) if i != ax]
                rad = max(hi[oth[0]] - lo[oth[0]], hi[oth[1]] - lo[oth[1]]) / 2 or 1e-6
                tri3 = []
                for pi, _u in t:
                    p = P[pi]
                    fu = 0.5 + (p[oth[0]] - ctr[oth[0]]) / (2 * rad)
                    fv = 0.5 - (p[oth[1]] - ctr[oth[1]]) / (2 * rad)
                    tri3.append((pidx(p), uidx(_cell_uv('ring', fu, fv, 0.02))))
                tris2.append(tri3)
                continue
            name = 'bark'
        elif obj.startswith('Roof'):
            name = 'grass' if n[2] > 0.05 else 'logwall'
        elif obj.startswith('Wall'):
            name = 'logwall'
        elif obj.startswith(('Floor', '2Floor', 'Stair')) or part in ('door', 'wall01'):
            name = 'planks'
        else:
            flat(t, pal_uv.get(mat, (0.7, 0.99)))
            continue
        size = TILE_M[name]
        d = int(np.argmax(np.abs(n)))
        if obj.startswith('Log'):
            along = ax
            perp = [i for i in range(3) if i not in (ax, d)]
            sa, ta = along, perp[0] if perp else (ax + 1) % 3
        elif d == 2:
            sa, ta = 0, 1
        else:
            sa, ta = (1 if d == 0 else 0), 2
        verts = []
        for (pi, _u) in t:
            p = P[pi]
            s = p[sa] / size
            tt = -p[ta] / size
            verts.append((p[0], p[1], p[2], s, tt))
        s_lo, s_hi = math.floor(min(v[3] for v in verts)), math.ceil(max(v[3] for v in verts))
        t_lo, t_hi = math.floor(min(v[4] for v in verts)), math.ceil(max(v[4] for v in verts))
        if (s_hi - s_lo) * (t_hi - t_lo) > 400:                    # мусорная геометрия: без разбиения, одна клетка
            s_lo, s_hi, t_lo, t_hi = 0, 1, 0, 1
        for si in range(s_lo, max(s_hi, s_lo + 1)):
            for ti in range(t_lo, max(t_hi, t_lo + 1)):
                poly = _clip(verts, 3, si, si + 1)
                poly = _clip(poly, 4, ti, ti + 1) if poly else poly
                if len(poly) < 3:
                    continue
                pts = [(pidx(v[:3]), uidx(_cell_uv(name, v[3] - si, v[4] - ti))) for v in poly]
                for k in range(1, len(pts) - 1):
                    tris2.append([pts[0], pts[k], pts[k + 1]])
    return pos2, uv2, tris2


def split_part(pos, uv, tris, limit=24000):
    """Формат модели хранит индексы вершин как int16: в одной части не больше ~32767 вершин (позиция+UV).
    Режет список треугольников на части так, чтобы в каждой было не больше `limit` разных пар (позиция, UV)."""
    chunks, cur, seen = [], [], set()
    for t in tris:
        new = [c for c in t if c not in seen]
        if len(seen) + len(set(new)) > limit and cur:
            chunks.append(cur)
            cur, seen = [], set()
        cur.append(t)
        seen.update(t)
    if cur:
        chunks.append(cur)
    out = []
    for ch in chunks:
        pm, um, p2, u2, t2 = {}, {}, [], [], []
        for t in ch:
            row = []
            for pi, ui in t:
                a = pm.get(pi)
                if a is None:
                    a = pm[pi] = len(p2)
                    p2.append(pos[pi])
                b = um.get(ui)
                if b is None:
                    b = um[ui] = len(u2)
                    u2.append(uv[ui])
                row.append((a, b))
            t2.append(row)
        out.append((p2, u2, t2))
    return out
