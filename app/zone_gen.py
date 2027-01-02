"""Новая игровая зона по описанию (spec, JSON): рельеф, вода, поверхность, объекты, граф путей.

Строится поверх zone_factory.create_zone (настройки мира и набор текстур земли берутся у зоны-образца,
ландшафт и объекты создаются с нуля — готовая карта не копируется).

Координаты: мировые, 1 = одна вершина рельефа; сторона сектора 32. x растёт на восток, y — на север.

У края карты игра затягивает экран бирюзовой дымкой, поэтому проходимую часть держите не ближе
EDGE_MARGIN от края (size берите с запасом).

Ключи spec (все размеры в мировых единицах):
  name, size [сек_x, сек_y], seed, base (высота равнины), template (по умолчанию zone1)
  valley  {center, rx, ry, wobble, wall, width, gaps: [{at:[x,y], r}]}  — овальная долина: снаружи овала стены
  hills   [{at, r, h}]            пологие холмы (h < 0 — впадина)
  slopes  [{side: north|south|east|west, from, h, to}]  подъём от линии from к краю карты (north: to - где кончается)
  lake    {center, rx, ry, level, depth}
  stream  {points: [[x,y],...], width, level_from, level_to, depth}
  path    [[x,y],...]             тропа (плитки земли, без объектов)
  forests [{at, r, count, kinds: [модель,...], spacing}]
  objects [{model, at, yaw}]      одиночные объекты
  scatter [{model|models, at, r, count, spacing}]
  deploy  [x1,y1,x2,y2]; view (угол камеры); exit {remove: [..], deploy: [..], to: 'зона', to_exit: n}
"""
import json
import math
import os
import random

import numpy as np

import ai_graph as A
import ai_graph_export
import mob_factory
import mob_parser
import mob_scene
import mpr_parser
import mpr_writer
import zone_picture
import terrain_edit
import zone_factory

WATER_MATERIAL = 0
EDGE_MARGIN = 48         # запас от проходимой части до края карты (иначе дымка закрывает обзор)
# Номер плитки index лежит в атласе 8x8 СНИЗУ ВВЕРХ (ряд = 7 - index // 8).
GRASS = [(0, 3), (0, 4), (0, 5), (0, 6), (0, 7)]      # 2 заметно темнее: давала «шашечки»
GROUND = [(0, 1)]                                     # бурая земля (0, 0 - сине-серая, годится только под водой)
BED = [(0, 0)]
ROCK = [(0, 48), (0, 49)]


class GenError(Exception):
    pass


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _noise(shape, cell, seed):
    """Плавный шум -1..1 с шагом решётки cell."""
    rng = np.random.RandomState(seed)
    h, w = shape
    g = rng.uniform(-1, 1, (h // cell + 3, w // cell + 3))
    y, x = np.mgrid[0:h, 0:w] / float(cell)
    xi, yi = x.astype(int), y.astype(int)
    fx, fy = _smooth(x - xi), _smooth(y - yi)
    top = g[yi, xi] * (1 - fx) + g[yi, xi + 1] * fx
    bot = g[yi + 1, xi] * (1 - fx) + g[yi + 1, xi + 1] * fx
    return top * (1 - fy) + bot * fy


def _segments_distance(X, Y, points):
    """(расстояние до ломаной, доля пути 0..1 ближайшей точки)."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    total = sum(lengths) or 1.0
    best = np.full(X.shape, 1e9)
    along = np.zeros(X.shape)
    done = 0.0
    for (a, b), ln in zip(zip(points, points[1:]), lengths):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = np.clip(((X - a[0]) * dx + (Y - a[1]) * dy) / (ln * ln or 1), 0, 1)
        d = np.hypot(X - a[0] - t * dx, Y - a[1] - t * dy)
        m = d < best
        best = np.where(m, d, best)
        along = np.where(m, (done + t * ln) / total, along)
        done += ln
    return best, along


def _ellipse(X, Y, center, rx, ry, wobble=0.0, seed=0):
    """Относительное расстояние от центра овала (1 = на границе), граница слегка неровная."""
    d = np.hypot((X - center[0]) / rx, (Y - center[1]) / ry)
    if wobble:
        a = np.arctan2(Y - center[1], X - center[0])
        rng = random.Random(seed)
        k = 0.0
        for n in (2, 3, 5):
            k = k + np.sin(n * a + rng.random() * 6.28) / (n - 0.5)
        d = d / (1.0 + wobble * k)
    return d


def landscape(spec):
    """(высоты H[y][x], уровень воды W[y][x] или NaN, маска тропы)."""
    nx, ny = spec['size']
    w, h = nx * 32 + 1, ny * 32 + 1
    Y, X = np.mgrid[0:h, 0:w].astype(float)
    seed = spec.get('seed', 1)
    base = spec.get('base', 5.0)
    H = base + 0.45 * _noise((h, w), 14, seed) + 0.2 * _noise((h, w), 6, seed + 1)
    for hill in spec.get('hills', []):
        d = np.hypot(X - hill['at'][0], Y - hill['at'][1]) / hill['r']
        H += hill['h'] * _smooth(1 - d)
    for s in spec.get('slopes', []):
        side, start = s['side'], s['from']
        if side == 'north':
            t = (Y - start) / max(1.0, s.get('to', h - 1) - start)
        elif side == 'south':
            t = (start - Y) / max(1.0, start)
        elif side == 'east':
            t = (X - start) / max(1.0, w - 1 - start)
        else:
            t = (start - X) / max(1.0, start)
        H += s['h'] * _smooth(t)
    v = spec.get('valley')
    if v:
        d = _ellipse(X, Y, v['center'], v['rx'], v['ry'], v.get('wobble', 0.0), seed + 2)
        rim = _smooth((d - 1.0) * min(v['rx'], v['ry']) / v.get('width', 9.0))
        rough = 1.0 + 0.25 * _noise((h, w), 8, seed + 3)
        for g in v.get('gaps', []):
            gd = np.hypot(X - g['at'][0], Y - g['at'][1]) / g['r']
            rim = rim * (1 - _smooth((1.3 - gd) / 0.6))
        H += v['wall'] * rim * rough
    path = np.zeros((h, w), bool)
    if spec.get('path'):
        d, _ = _segments_distance(X, Y, spec['path'])
        path = d <= 1.8
    W = np.full((h, w), np.nan)
    st = spec.get('stream')
    if st:
        d, t = _segments_distance(X, Y, st['points'])
        level = st['level_from'] + (st['level_to'] - st['level_from']) * t
        half = st['width'] / 2.0
        bed = level - st['depth']
        bank = bed + np.maximum(0.0, d - half * 0.6) * 0.55          # берега поднимаются плавно
        near = d < half + 7
        H = np.where(near, np.minimum(H, bank), H)
        W = np.where(d <= half + 1.5, level, W)
    lk = spec.get('lake')
    if lk:
        d = _ellipse(X, Y, lk['center'], lk['rx'], lk['ry'], 0.07, seed + 4)
        level, depth = lk['level'], lk['depth']
        inner = level - depth * _smooth((1.0 - d) / 0.55)
        shore = level + (d - 1.0) * min(lk['rx'], lk['ry']) * 0.16
        bowl = np.where(d <= 1.0, inner, shore)
        near = d < 1.55
        H = np.where(near, np.minimum(H, bowl), H)
        H = np.where((d >= 1.0) & (d < 1.25), np.maximum(H, shore), H)   # берег не ниже воды
        W = np.where(d <= 1.12, level, W)
    H = np.clip(H, 0.3, 21.5)
    return H, W, path


def shift_vertices(mpr, H, seed=1):
    """Сдвигает вершины в стороны, как в зонах игры (там разброс 0.1-0.16 ед., до 0.7): на стенах сильнее,
    на ровном чуть-чуть. Нормали считаются по настоящим положениям вершин. Смещение в файле - ед./254."""
    rs = np.random.RandomState(seed + 31)
    gy, gx = np.gradient(H)
    steep = np.clip((np.hypot(gx, gy) - 0.4) / 1.0, 0, 1)
    amp = 0.09 + 0.25 * steep
    dx = np.round(rs.uniform(-1, 1, H.shape) * amp * 254) / 254
    dy = np.round(rs.uniform(-1, 1, H.shape) * amp * 254) / 254
    for a in (dx, dy):                       # край карты остаётся ровным
        a[0, :] = a[-1, :] = a[:, 0] = a[:, -1] = 0
    h, w = H.shape
    Y, X = np.mgrid[0:h, 0:w].astype(float)
    P = np.pad(np.stack([X + dx, Y + dy, H], axis=2), ((1, 1), (1, 1), (0, 0)), mode='edge')
    n = np.cross(P[1:-1, 2:] - P[1:-1, :-2], P[2:, 1:-1] - P[:-2, 1:-1])
    n /= np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-9)
    for wy in range(h):
        for wx in range(w):
            pn = terrain_edit.pack_normal(*n[wy, wx])
            for sec, row, col in terrain_edit._copies(mpr, wx, wy):
                v = sec.land_vertices[row][col]
                v.x_offset, v.y_offset = int(round(dx[wy, wx] * 254)), int(round(dy[wy, wx] * 254))
                v.packed_normal = pn


def build_mpr(spec, mpr, land=None, grid=None):
    """Записывает рельеф, плитки и воду в заготовку mpr (плоскую, нужного размера).
    land = (H, W, path) и grid = плитки [ry][tx] - если посчитаны заранее (зона по картинке)."""
    H, W, path = land if land is not None else landscape(spec)
    rng = random.Random(spec.get('seed', 1))
    for wy in range(mpr.world_h + 1):
        for wx in range(mpr.world_w + 1):
            terrain_edit.set_z(mpr, wx, wy, H[wy, wx] * 65535.0 / mpr.max_z)
    if spec.get('picture', {}).get('cliffs'):
        shift_vertices(mpr, H, spec.get('seed', 1))
    else:
        terrain_edit.recompute_normals(mpr, 0, 0, mpr.world_w, mpr.world_h)
    for ty in range(mpr.world_h // 2):
        for tx in range(mpr.world_w // 2):
            x0, y0 = tx * 2, ty * 2
            cell = H[y0:y0 + 3, x0:x0 + 3]
            water = W[y0:y0 + 3, x0:x0 + 3]
            slope = max(np.abs(np.diff(cell, axis=0)).max(), np.abs(np.diff(cell, axis=1)).max())
            wet = np.isfinite(water).any() and np.nanmax(water - cell) > 0      # берег режет рельеф, а не края плиток
            shore = np.isfinite(water).any() and cell.min() < np.nanmax(water) + 0.3
            if slope > 0.7:
                tile = rng.choice(ROCK)
            elif wet:
                tile = rng.choice(BED)
            elif shore:
                tile = rng.choice(GROUND)
            else:
                tile = rng.choice(GRASS)
            turn = rng.randrange(4)
            if grid is not None:
                tile, turn = grid[ty][tx][:2], grid[ty][tx][2]
            terrain_edit.paint_tile(mpr, x0, y0, tile[0], tile[1], turn)
            if wet:
                level = float(np.nanmean(water))
                sx, sy, col, row = tx // 16, ty // 16, tx % 16, ty % 16
                sec = mpr.sectors[(sx, sy)]
                terrain_edit._ensure_water(sec)
                sec.water_tiles[row][col] = mpr_parser.Tile(
                    terrain_edit._packed_tile(terrain_edit.WATER_TILE_INDEX, 0, rng.randrange(4)))
                sec.water_material[row][col] = WATER_MATERIAL
                for dy in range(3):
                    for dx in range(3):
                        lv = water[dy, dx] if np.isfinite(water[dy, dx]) else level
                        terrain_edit._set_water_z(mpr, x0 + dx, y0 + dy, round(lv * 65535.0 / mpr.max_z))
    return H, W, path


def _exits(spec):
    return spec.get('exits') or ([spec['exit']] if spec.get('exit') else [])


def _free(spec, H, W, path, x, y, margin=2.0):
    """Можно ли поставить растение/камень: на карте, не в воде, не на тропе, не в точках старта и выхода."""
    h, w = H.shape
    ix, iy = int(round(x)), int(round(y))
    if not (3 <= ix < w - 3 and 3 <= iy < h - 3):
        return False
    c = max(1, int(margin) - 1)
    if path[max(0, iy - c):iy + c + 1, max(0, ix - c):ix + c + 1].any():
        return False
    water = W[iy, ix]
    if np.isfinite(water) and H[iy, ix] < water + 0.15:
        return False
    for key in ('deploy',):
        r = spec.get(key)
        if r and r[0] - margin - 3 <= x <= r[2] + margin + 3 and r[1] - margin - 3 <= y <= r[3] + margin + 3:
            return False
    for r in [r for e in _exits(spec) for r in (e.get('remove'), e.get('deploy'))]:
        if r and r[0] - margin <= x <= r[2] + margin and r[1] - margin <= y <= r[3] + margin:
            return False
    return True


def cliff_feet(H, rise=2.5, reach=4):
    """Клетки у подножия скал: рядом (reach) стена выше на rise и больше, а сама клетка пологая."""
    top = H.copy()
    for dy in range(-reach, reach + 1):
        for dx in range(-reach, reach + 1):
            top = np.maximum(top, np.roll(np.roll(H, dy, 0), dx, 1))
    gy, gx = np.gradient(H)
    ys, xs = np.nonzero((top - H > rise) & (np.hypot(gx, gy) < 1.2))
    return list(zip(xs.tolist(), ys.tolist()))


def _inside(x, y, poly):
    hit = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            hit = not hit
    return hit


def plan_objects(spec, H, W, path):
    """[(модель, x, y, поворот)] — одиночные объекты из spec и рассыпанные группы."""
    rng = random.Random(spec.get('seed', 1) + 7)
    out = [(o['model'], float(o['at'][0]), float(o['at'][1]), float(o.get('yaw', 0))) for o in spec.get('objects', [])]
    taken = [(x, y) for _m, x, y, _a in out]
    for group in spec.get('forests', []) + spec.get('scatter', []):
        models = group.get('kinds') or group.get('models') or [group['model']]
        spacing = group.get('spacing', 3.5)
        area = group.get('area')            # многоугольник вместо круга
        feet = cliff_feet(H) if group.get('foot') else None      # камни у подножия скал
        placed = tries = 0
        while placed < group['count'] and tries < group['count'] * 40:
            tries += 1
            if feet is not None:
                if not feet:
                    break
                x, y = feet[rng.randrange(len(feet))]
                x, y = x + rng.random() - 0.5, y + rng.random() - 0.5
            elif area:
                xs, ys = [p[0] for p in area], [p[1] for p in area]
                x, y = rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys))
                if not _inside(x, y, area):
                    continue
            else:
                a, r = rng.random() * 6.2832, math.sqrt(rng.random()) * group['r']
                x, y = group['at'][0] + r * math.cos(a), group['at'][1] + r * math.sin(a)
            if not _free(spec, H, W, path, x, y, group.get('clear', 2.0)):
                continue
            if any((x - px) ** 2 + (y - py) ** 2 < spacing ** 2 for px, py in taken):
                continue
            out.append((rng.choice(models), x, y, rng.random() * 360))
            taken.append((x, y))
            placed += 1
    return out


SKIN_FIELDS = ('ID_PARENTTEMPLATE', 'ID_OBJPRIMTXTR', 'ID_OBJSECTXTR', 'ID_OBJCOMPLECTION')


def donor_looks(maps_dir, models):
    """{модель: [(parent, prim, sec, complection)]} - как эти модели выглядят на летних картах Гипата (zone1..zone11).
    Нужно, потому что одна модель бывает и летней, и зимней (nafltr59: FirTree00 - ёлка, WinterFirTree00 - заснеженная)."""
    seen = {}
    for n in range(1, 11):                                  # только карты Гипата: 11+ - Ингос и Суслангер
        path = os.path.join(maps_dir, 'zone%d.mob' % n)
        if not os.path.isfile(path):
            continue
        for o in mob_scene.load_mob_document(path).objects:
            if o.template not in models or o.field is None:
                continue
            vals = []
            for name in SKIN_FIELDS:
                f = mob_parser.find_first(o.field.children, name)
                vals.append(None if f is None else f.value)
            if vals[0] and not vals[0].startswith('Winter'):
                seen.setdefault(o.template, []).append(tuple(vals))
    out = {}
    for model, looks in seen.items():
        parents = [x[0] for x in looks]
        main = max(set(parents), key=parents.count)        # самый частый вариант модели
        out[model] = [x for x in looks if x[0] == main]
    return out


def place_objects(mob_path, objects, maps_dir, seed=1):
    looks = donor_looks(maps_dir, {m for m, _x, _y, _a in objects})
    rng = random.Random(seed + 13)
    doc = mob_scene.load_mob_document(mob_path)
    for model, x, y, yaw in objects:
        o = mob_factory.create(doc, 'object', (x, y, 0.0), template=model)
        if model in looks:
            for name, value in zip(SKIN_FIELDS, rng.choice(looks[model])):
                if value is not None and mob_parser.find_first(o.field.children, name) is not None:
                    mob_parser.set_field(o.field, name, value)
        doc.rotate_object(o, yaw_deg=yaw)
    doc.save(mob_path)


def reachability(mob_path, start_rect, goal_rect):
    """Есть ли по графу путей пешего слоя проход из прямоугольника старта в прямоугольник выхода."""
    fields = mob_parser.parse_chunks(open(mob_path, 'rb').read())
    g = A.decode([f for f in fields if f.name == 'ID_AIGRAPH'][0].payload)
    layer = 2                                    # слой обычного пешего юнита

    def labels(r):
        out = set()
        for y in range(int(r[1] // 4), int(r[3] // 4) + 1):
            for x in range(int(r[0] // 4), int(r[2] // 4) + 1):
                if any(c != A.BLOCKED for c in g.node(layer, y, x)):
                    out.add(g.val[layer * g.h + y][x])
        return out
    return bool(labels(start_rect) & labels(goal_rect))


def generate(spec, game, base_dir='.'):
    """Создаёт зону в копии игры game. -> отчёт dict."""
    low = {n.lower(): os.path.join(game, n) for n in os.listdir(game)}
    maps, res = low['maps'], low['res']
    name, template = spec['name'], spec.get('template', 'zone1')
    nx, ny = spec['size']
    zone_factory.create_zone(maps, template, name, nx, ny, spec.get('base', 5.0),
                             textures_res=os.path.join(res, 'textures.res'))
    mpr_path = os.path.join(maps, name + '.mpr')
    mob = os.path.join(maps, name + '.mob')
    lmp = os.path.join(maps, name + '-lmp.mob')
    mpr = mpr_parser.parse(mpr_path)
    if spec.get('picture'):
        tex = os.path.join(res, 'textures.res')
        frame = zone_picture.Frame(spec, base_dir)
        mpr.max_z = spec['picture'].get('max_z', 32.0)
        land = zone_picture.landscape(spec, frame)
        n_atlas = int(spec['picture'].get('atlases', zone_picture.N_ATLAS))
        grid, types = zone_picture.textures(frame, tex, template, name, land[0], n_atlas=n_atlas, cliffs=bool(spec['picture'].get('cliffs')),
                                            shore=spec['picture'].get('water_level', 6.0),
                                            paths=zone_picture.path_mask(spec, frame),
                                            soft=spec['picture'].get('smooth_ground', 0.0),
                                            strength=float(spec['picture'].get('detail', 1.0)),
                                            blur=float(spec['picture'].get('blur', 0.0)))
        mpr.n_texture, mpr.n_tile = n_atlas, 64 * n_atlas
        mpr.tile_types = types + list(mpr.tile_types[len(types):])[:max(0, 64 * n_atlas - len(types))]
        spec = zone_picture.convert(spec, frame)
        H, W, path = build_mpr(spec, mpr, land, grid)
    else:
        H, W, path = build_mpr(spec, mpr)
    mpr_writer.write(mpr, mpr_path)
    objects = plan_objects(spec, H, W, path)
    place_objects(mob, objects, maps, spec.get('seed', 1))
    with open(mob, 'rb') as f:
        data = f.read()
    with open(lmp, 'wb') as f:
        f.write(data)
    ai_graph_export.install_new_graph(game, name, os.path.join(maps, template + '.mob'), [mob, lmp], nx, ny)
    for p in (mob + '.bak', lmp + '.bak'):
        if os.path.exists(p):
            os.remove(p)
    report = {'objects': len(objects), 'height_min': float(H.min()), 'height_max': float(H.max()),
              'water_cells': int(np.sum(np.isfinite(W) & (H < W)))}
    v = spec.get('valley')
    if v:
        (cx, cy), rx, ry = v['center'], v['rx'], v['ry']
        report['edge_margin'] = min(cx - rx, cy - ry, nx * 32 - cx - rx, ny * 32 - cy - ry)
        if report['edge_margin'] < EDGE_MARGIN:
            report['warning'] = 'долина ближе %d к краю карты: увеличьте size' % EDGE_MARGIN
    if _exits(spec) and spec.get('deploy'):
        each = [reachability(mob, spec['deploy'], e.get('remove') or e['deploy']) for e in _exits(spec)]
        report['exit_reachable'] = all(each)
        report['exits'] = each
        report['rects'] = {'deploy': spec['deploy'], 'exits': [[e.get('remove'), e['deploy']] for e in _exits(spec)]}
    return report


def load_spec(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)
