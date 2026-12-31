"""Свой участок на 3D-острове глобальной карты (Res/figures.res).

Точка зоны на карте - это кусок самого острова: часть модели ingm1 («ingm111» и т. п.), значение "figure"
в map.txt. Участок вырезается из верхней поверхности острова (ingm1down) кругом и чуть приподнимается,
поэтому рельеф и картинка (те же UV) совпадают с островом, а при наведении игра подсвечивает его целиком."""
import os
import struct

import fig_parser
import model_io
import safesave
from eiconv_build import build_figure
from resfile import ResFile


class RegionError(Exception):
    pass


def top_triangles(fig):
    """Треугольники верхней стороны острова: [(3 точки, 3 uv)] - без дна и боков."""
    pos, _n, uvs, tris = fig_parser.flatten_mesh(fig)
    out = []
    for t in tris:
        p, u = [pos[i] for i in t], [uvs[i] for i in t]
        if min(v[2] for v in p) > 0.05:
            out.append((p, u))
    return out


def cut_disc(tris, center, radius, lift):
    """Треугольники, чей центр попал в круг, приподнятые на lift. -> (positions, uvs, faces)."""
    pos, uvs, faces, pmap, tmap = [], [], [], {}, {}
    for p, u in tris:
        cx, cy = sum(v[0] for v in p) / 3, sum(v[1] for v in p) / 3
        if (cx - center[0]) ** 2 + (cy - center[1]) ** 2 > radius ** 2:
            continue
        face = []
        for v, t in zip(p, u):
            v = (v[0], v[1], v[2] + lift)
            kp, kt = tuple(round(c, 4) for c in v), tuple(round(c, 5) for c in t)
            if kp not in pmap:
                pmap[kp] = len(pos); pos.append(v)
            if kt not in tmap:
                tmap[kt] = len(uvs); uvs.append(t)
            face.append((pmap[kp], tmap[kt]))
        faces.append(face)
    return pos, uvs, faces


def add_link(lnk, child, parent):
    """.lnk: число записей, затем пары строк (имя, родитель) с длиной; у корня длина родителя 0."""
    def s(text):
        raw = text.encode('ascii') + b'\0'
        return struct.pack('<I', len(raw)) + raw
    count = struct.unpack_from('<I', lnk)[0]
    return struct.pack('<I', count + 1) + lnk[4:] + s(child) + s(parent)


def add_region(figures_res, center, radius, part='11', model='ingm1', lift=0.012):
    """Добавляет участок model+part в figures.res (оригинал остаётся в .bak). -> (имя, центр участка на острове)."""
    figures_res = str(figures_res)
    name = model + part
    with ResFile(figures_res) as r:
        order = list(r.get_filename_list())
        entries = {}
        for n in order:
            with r.open(n) as f:
                entries[n] = f.read()
    low = {n.lower(): n for n in order}
    if name + '.fig' in low:
        raise RegionError('участок %s уже есть в figures.res' % name)
    down = fig_parser.parse(entries[low[model + 'down.fig']], 'down')
    pos, uvs, faces = cut_disc(top_triangles(down), center, radius, lift)
    if len(faces) < 6:
        raise RegionError('в этом месте острова слишком мало поверхности')
    like = fig_parser.parse(entries[low[model + '05.fig']], 'like')
    fig = build_figure(pos, uvs, faces, like.header[7], like.header[8], name)
    entries[name + '.fig'] = model_io._fig_bytes(fig, '_raw_uv_')
    entries[name + '.bon'] = entries[low[model + '05.bon']]
    entries[low[model + '.lnk']] = add_link(entries[low[model + '.lnk']], part, 'down')
    tmp = figures_res + '.tmp'
    with ResFile(tmp, 'w') as w:
        for n in order + [name + '.fig', name + '.bon']:
            with w.open(n, 'w') as f:
                f.write(entries[n])
    safesave.backup_once(figures_res)
    os.replace(tmp, figures_res)
    mid = [sum(v[k] for v in pos) / len(pos) for k in range(3)]
    return name, mid
