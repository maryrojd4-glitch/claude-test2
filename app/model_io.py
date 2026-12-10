"""
Step 24: export a game model to Wavefront .obj (for Blender) and import an
edited .obj back into figures.res.

Export uses the same verified readers as the viewport (mob_scene.resolve_model_parts
+ fig_parser). Coordinates are written exactly as in the game (Z up, which is also
Blender's up axis); every model part is its own `o <part>` group at its place in the
assembled model. V is flipped (vt = 1 - v) so that real textures look right in Blender.
Textures are written as PNG next to the .obj when the texture names are known.

Import rebuilds the geometry of each group with the eiconv figure writer (round-trip
checked against real figures) and writes a COPY of figures.res (or replaces it with a
.bak of the original on first overwrite). Parts that are not in the .obj stay untouched.
Only the base shape is rebuilt: the unit-strength morph variants become copies of it.
"""
import io
import os
import struct
import tempfile
import zlib

import fig_parser
import mob_scene
import mmp_parser
import safesave
from resfile import ResFile

from eiconv.figure import CFigure
from eiconv_build import build_figure


# ---------------------------------------------------------------- PNG / textures
def _png_bytes(w, h, rgba):
    def chunk(tag, data):
        c = struct.pack('>I', len(data)) + tag + data
        return c + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    raw = bytearray()
    stride = w * 4
    for y in range(h):
        raw.append(0)
        raw += rgba[y * stride:(y + 1) * stride]
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)) +
            chunk(b'IDAT', zlib.compress(bytes(raw), 6)) + chunk(b'IEND', b''))


def _export_texture(textures_res_path, name, out_dir):
    """Writes <name>.png; returns file name or None."""
    if not textures_res_path or not name:
        return None
    res = ResFile(str(textures_res_path))
    try:
        lookup = {n.lower(): n for n in res.get_filename_list()}
        key = name.lower() + '.mmp'
        if key not in lookup:
            return None
        with res.open(lookup[key]) as f:
            data = f.read()
    finally:
        res.close()
    try:
        w, h, rgba = mmp_parser.parse(data).rgba_mip0()
    except Exception:
        return None
    fn = name + '.png'
    with open(os.path.join(out_dir, fn), 'wb') as f:
        f.write(_png_bytes(w, h, rgba))
    return fn


# ---------------------------------------------------------------- listing
def list_models(figures_res_path):
    """Sorted template names that can be exported: assembled (.mod) and single (.fig)."""
    res = ResFile(str(figures_res_path))
    try:
        names = res.get_filename_list()
    finally:
        res.close()
    out = set()
    for n in names:
        low = n.lower()
        if low.endswith('.mod') or low.endswith('.fig'):
            out.add(n[:-4])
    return sorted(out, key=str.lower)


# ---------------------------------------------------------------- export
def export_obj(figures_res_path, template, obj_path, textures_res_path=None,
               primary=None, secondary=None):
    """Returns {'parts': n, 'triangles': n, 'files': [paths]}. Raises ValueError."""
    res = ResFile(str(figures_res_path))
    try:
        parts = mob_scene.resolve_model_parts(template, res)
    finally:
        res.close()
    if not parts:
        raise ValueError('Модель "%s" не найдена в figures.res' % template)
    out_dir = os.path.dirname(os.path.abspath(obj_path))
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(obj_path))[0]

    if primary is None and secondary is None:
        try:
            import mob_catalog
            ent = mob_catalog.OBJECTS.get(template.lower()) or mob_catalog.OBJECTS.get(template)
            if ent:
                primary, secondary = ent.get('prim'), ent.get('sec')
        except Exception:
            pass
    tex = {1: primary, 2: secondary}
    tex_files = {}
    for k, nm in tex.items():
        tex_files[k] = _export_texture(textures_res_path, nm, out_dir) if nm else None

    files = [obj_path]
    vbase = 1
    tris_total = 0
    nparts = 0
    lines = ['# Evil Islands model "%s" exported by Mod Maker (step 24)' % template,
             '# Z up, game units; one "o" group per model part; vt = (u, 1 - v)',
             'mtllib %s.mtl' % base]
    used_mats = set()
    for fb, pname, off in parts:
        try:
            fig = fig_parser.parse(fb, pname)
        except Exception:
            continue
        pos, nor, uvs, tris = fig_parser.flatten_mesh(fig)
        if not tris:
            continue
        mat = 'ei_tex%d' % (2 if fig.texture_number == 2 else 1)
        used_mats.add(mat)
        lines.append('o %s' % pname)
        lines.append('usemtl %s' % mat)
        for p in pos:
            lines.append('v %.6f %.6f %.6f' % (p[0] + off[0], p[1] + off[1], p[2] + off[2]))
        for u in uvs:
            lines.append('vt %.6f %.6f' % (u[0], 1.0 - u[1]))
        for n in nor:
            lines.append('vn %.5f %.5f %.5f' % n)
        for a, b, c in tris:
            a += vbase; b += vbase; c += vbase
            lines.append('f %d/%d/%d %d/%d/%d %d/%d/%d' % (a, a, a, b, b, b, c, c, c))
        vbase += len(pos)
        tris_total += len(tris)
        nparts += 1
    if not nparts:
        raise ValueError('В модели нет геометрии')
    with open(obj_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    mtl = os.path.join(out_dir, base + '.mtl')
    with open(mtl, 'w', encoding='utf-8') as f:
        for mat in sorted(used_mats):
            k = int(mat[-1])
            f.write('newmtl %s\nKd 1 1 1\n' % mat)
            f.write('map_Kd %s\n\n' % (tex_files.get(k) or 'texture%d.png' % k))
    files.append(mtl)
    files += [os.path.join(out_dir, t) for t in tex_files.values() if t]
    return {'parts': nparts, 'triangles': tris_total, 'files': files}


# ---------------------------------------------------------------- import
def read_obj_groups(obj_path):
    """{group_name: (positions, uvs, faces)} with indices local to the group;
    uvs are returned in game convention (v flipped back)."""
    P, T = [], []
    groups = {}
    cur = 'default'

    def grp(name):
        return groups.setdefault(name, [[], []])   # name -> [faces, order]

    with open(obj_path, 'r', encoding='utf-8') as f:
        for line in f:
            s = line.strip()
            if s.startswith('v '):
                t = s.split()
                P.append((float(t[1]), float(t[2]), float(t[3])))
            elif s.startswith('vt '):
                t = s.split()
                T.append((float(t[1]), 1.0 - float(t[2])))
            elif s.startswith('o ') or s.startswith('g '):
                cur = s[2:].strip() or 'default'
            elif s.startswith('f '):
                corners = []
                for tok in s.split()[1:]:
                    pc = tok.split('/')
                    vi = int(pc[0]); vi = vi - 1 if vi > 0 else len(P) + vi
                    if len(pc) < 2 or pc[1] == '':
                        raise ValueError('У граней должны быть UV-координаты (vt)')
                    ti = int(pc[1]); ti = ti - 1 if ti > 0 else len(T) + ti
                    corners.append((vi, ti))
                for i in range(1, len(corners) - 1):
                    grp(cur)[0].append([corners[0], corners[i], corners[i + 1]])
    out = {}
    for name, (faces, _) in groups.items():
        if not faces:
            continue
        vmap, tmap, pos, uvs, nf = {}, {}, [], [], []
        for face in faces:
            nface = []
            for vi, ti in face:
                if vi not in vmap:
                    vmap[vi] = len(pos); pos.append(P[vi])
                if ti not in tmap:
                    tmap[ti] = len(uvs); uvs.append(T[ti])
                nface.append((vmap[vi], tmap[ti]))
            nf.append(nface)
        out[name] = (pos, uvs, nf)
    return out


def fix_header_bounds(data):
    """Заголовок FIG8: центр, min, max (относительно центра), радиус по каждому из 8 морфов.

    В играх: center = середина ограничивающей коробки, min = -полуразмер, max = +полуразмер,
    radius = длина вектора полуразмера (проверено на деревьях, дверях и домах игры). Экспортёр
    писал min/max как абсолютные координаты -- рамки столкновений и выбора курсором
    сдвигались на center (дверь-рычаг не получала курсор)."""
    import struct
    fig = fig_parser.parse(data)
    out = bytearray(data)
    base = 4 + 9 * 4
    for i in range(8):
        vs = fig.verts[i] or fig.verts[0]
        vs = vs[:fig.header[5]] if fig.header[5] else vs     # без добавленных (0,0,0): вершины дополняются до кратных 4
        lo = [min(v[k] for v in vs) for k in range(3)]
        hi = [max(v[k] for v in vs) for k in range(3)]
        c = [(lo[k] + hi[k]) / 2 for k in range(3)]
        h = [(hi[k] - lo[k]) / 2 for k in range(3)]
        struct.pack_into('<3f', out, base + i * 12, *c)
        struct.pack_into('<3f', out, base + 96 + i * 12, *[-v for v in h])
        struct.pack_into('<3f', out, base + 192 + i * 12, *h)
        struct.pack_into('<f', out, base + 288 + i * 4, (h[0] ** 2 + h[1] ** 2 + h[2] ** 2) ** 0.5)
    return bytes(out)


def _fig_bytes(fig, category):
    fd, tmp = tempfile.mkstemp(suffix='.fig')
    os.close(fd)
    try:
        fig.export_fig(tmp, category_name=category)
        with open(tmp, 'rb') as f:
            return fix_header_bounds(f.read())
    finally:
        os.remove(tmp)


def _build_part(group, orig_bytes, part_name, offset):
    pos, uvs, faces = group
    pos = [(p[0] - offset[0], p[1] - offset[1], p[2] - offset[2]) for p in pos]
    orig = fig_parser.parse(orig_bytes, part_name)
    fig = build_figure(pos, uvs, faces, orig.header[7], orig.header[8], part_name)
    # category name that matches no item group: the UVs stay exactly as stored in the
    # game file (same values fig_parser/the viewer read), so export and import agree
    return _fig_bytes(fig, '_raw_uv_')


def import_obj(obj_path, figures_res_path, template, out_path=None):
    """Replaces the parts found in the .obj. Returns {'replaced': [...], 'untouched': [...],
    'unknown_groups': [...], 'path': out}. The result is written to out_path (default: the
    figures.res itself, first overwrite keeps a .bak)."""
    groups = read_obj_groups(obj_path)
    if not groups:
        raise ValueError('В .obj нет граней')
    res = ResFile(str(figures_res_path))
    try:
        entries = {}
        order = res.get_filename_list()
        for n in order:
            with res.open(n) as f:
                entries[n] = f.read()
        parts = mob_scene.resolve_model_parts(template, res)
    finally:
        res.close()
    if not parts:
        raise ValueError('Модель "%s" не найдена' % template)
    lower = {n.lower(): n for n in order}
    by_part = {p[1].lower(): p for p in parts}

    replaced, unknown = [], []
    new_parts = {}
    for gname, g in groups.items():
        p = by_part.get(gname.lower())
        if p is None and len(parts) == 1 and len(groups) == 1:
            p = parts[0]
        if p is None:
            unknown.append(gname)
            continue
        new_parts[p[1]] = _build_part(g, p[0], p[1], p[2])
        replaced.append(p[1])
    if not replaced:
        raise ValueError('Ни одна группа .obj не совпала с частями модели. Группы: %s. '
                         'Части: %s' % (', '.join(groups), ', '.join(p[1] for p in parts[:12])))

    fig_name = lower.get(template.lower() + '.fig')
    if fig_name:
        entries[fig_name] = new_parts[parts[0][1]]
    else:
        mod_name = lower[template.lower() + '.mod']
        inner_src = ResFile(io.BytesIO(entries[mod_name]))
        inner_names = inner_src.get_filename_list()
        inner_data = {}
        for n in inner_names:
            with inner_src.open(n) as f:
                inner_data[n] = f.read()
        buf = io.BytesIO()
        w = ResFile(buf, 'w')
        for n in inner_names:
            with w.open(n, 'w') as f:
                f.write(new_parts.get(n, inner_data[n]))
        w.close()
        entries[mod_name] = buf.getvalue()

    out = out_path or str(figures_res_path)
    tmp = out + '.tmp'
    with ResFile(tmp, 'w') as r:
        for n in order:
            with r.open(n, 'w') as f:
                f.write(entries[n])
    if os.path.abspath(out) == os.path.abspath(str(figures_res_path)):
        safesave.backup_once(out)
    os.replace(tmp, out)
    return {'replaced': replaced, 'untouched': [p[1] for p in parts if p[1] not in new_parts],
            'unknown_groups': unknown, 'path': out}
