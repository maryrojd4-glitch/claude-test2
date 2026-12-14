"""Step 27: a NEW object from an .obj file: model -> figures.res, texture -> textures.res, instance -> .mob.

Everything the game needs for a placed scenery object (checked on the real files):
  figures.res : <template>.mod (nested archive: one part + the .lnk hierarchy named like the template)
                <template>.bon (nested archive: one 96-byte bind-pose entry per part)
  textures.res: <name>.mmp
  .mob        : an ID_OBJECT chunk whose ID_OBJTEMPLATE = template and ID_OBJPRIMTXTR = texture name
                (static objects have no database row; z is an offset above the terrain)
Nothing is written in place: every function takes an out path (default = overwrite with a .bak kept once).
"""
import io
import os
import struct

import mob_parser
import mob_scene
import safesave
from resfile import ResFile
from eiconv_build import build_figure
import model_io

PART_NAME = 'crown'     # CROWN* parts are foliage: they do not block the AI graph, like bushes
HEADER7, HEADER8 = 18, 8   # values of the existing flora parts (naflbu*, nafltr*)


# ------------------------------------------------------------------ obj reading
def read_obj_mesh(path):
    """Whole .obj as ONE mesh: (positions, vts, triangles[(v,vt),...]) - indices are 0-based."""
    pos, vts, tris = [], [], []
    for line in open(path, encoding='utf-8', errors='replace'):
        p = line.split()
        if not p:
            continue
        if p[0] == 'v':
            pos.append(tuple(float(x) for x in p[1:4]))
        elif p[0] == 'vt':
            vts.append((float(p[1]), float(p[2])))
        elif p[0] == 'f':
            corners = []
            for c in p[1:]:
                a = c.split('/')
                vi = int(a[0])
                vi = vi - 1 if vi > 0 else len(pos) + vi
                if len(a) > 1 and a[1]:
                    ti = int(a[1])
                    ti = ti - 1 if ti > 0 else len(vts) + ti
                else:
                    ti = 0
                corners.append((vi, ti))
            for k in range(1, len(corners) - 1):
                tris.append([corners[0], corners[k], corners[k + 1]])
    if not pos or not tris:
        raise ValueError('В .obj нет геометрии')
    if not vts:
        vts = [(0.0, 0.0)]
    return pos, vts, tris


def prepare_mesh(pos, vts, tris, scale=1.0, y_up=True, height=None, crop=None):
    """Blender (Y up) -> game (Z up): (x, y, z) -> (x, -z, y), the origin moved to the lowest point.
    `height` (metres) overrides scale. `crop` = (u0, f0, u1, f1) in image fractions from the top-left: the UVs
    are re-mapped to a texture cropped to that box. Game v = fraction from the image top = 1 - obj vt."""
    if y_up:
        pos = [(x, -z, y) for x, y, z in pos]
    zmin = min(p[2] for p in pos)
    zmax = max(p[2] for p in pos)
    if height:
        scale = height / max(zmax - zmin, 1e-9)
    pos = [(x * scale, y * scale, (z - zmin) * scale) for x, y, z in pos]
    uv = [(u, 1.0 - v) for u, v in vts]
    if crop:
        u0, f0, u1, f1 = crop
        uv = [((u - u0) / (u1 - u0), (f - f0) / (f1 - f0)) for u, f in uv]
    return pos, uv, tris


def uv_box(vts, tris, margin=0.004):
    used = {t for tri in tris for _, t in tri}
    us = [vts[i][0] for i in used]
    fs = [1.0 - vts[i][1] for i in used]
    return (max(0.0, min(us) - margin), max(0.0, min(fs) - margin),
            min(1.0, max(us) + margin), min(1.0, max(fs) + margin))


# ------------------------------------------------------------------ figures.res
def _nested(entries):
    buf = io.BytesIO()
    w = ResFile(buf, 'w')
    for name, data in entries:
        with w.open(name, 'w') as f:
            f.write(data)
    w.close()
    return buf.getvalue()


def make_model_entries(template, pos, uv, tris, part=PART_NAME):
    """Returns [(entry_name, bytes)] to add to figures.res."""
    fig = build_figure(pos, uv, tris, HEADER7, HEADER8, part)
    fig_bytes = model_io._fig_bytes(fig, '_raw_uv_')
    pb = part.encode('ascii') + b'\0'
    lnk = struct.pack('<II', 1, len(pb)) + pb + struct.pack('<I', 0)
    bon = bytes(96)
    return [(template + '.mod', _nested([(part, fig_bytes), (template, lnk)])),
            (template + '.bon', _nested([(part, bon)]))]


def _rewrite_res(path, out, replace):
    """Copies archive `path` to `out`, replacing/adding entries given in `replace` (name -> bytes, order kept)."""
    res = ResFile(str(path))
    try:
        order = list(res.get_filename_list())
        data = {}
        for n in order:
            with res.open(n) as f:
                data[n] = f.read()
    finally:
        res.close()
    low = {n.lower(): n for n in order}
    for name, b in replace.items():
        key = low.get(name.lower())
        if key is None:
            order.append(name)
            low[name.lower()] = name
            key = name
        data[key] = b
    tmp = out + '.tmp'
    with ResFile(tmp, 'w') as r:
        for n in order:
            with r.open(n, 'w') as f:
                f.write(data[n])
    if os.path.abspath(out) == os.path.abspath(str(path)):
        safesave.backup_once(out)
    os.replace(tmp, out)


def add_model(figures_res_path, template, entries, out_path=None):
    _rewrite_res(figures_res_path, out_path or str(figures_res_path), dict(entries))


def add_texture(textures_res_path, name, mmp_bytes, out_path=None):
    _rewrite_res(textures_res_path, out_path or str(textures_res_path), {name + '.mmp': mmp_bytes})


# ------------------------------------------------------------------ .mob
def place_in_mob(mob_path, template, texture, x, y, z=0.0, yaw_deg=0.0, base_template='stst15',
                 out_path=None, name=None, complection=(0.5, 0.5, 0.5)):
    """Adds one ID_OBJECT (copied from an existing `base_template` instance, so all the fields are the usual ones).
    The sample MUST be a "structure" (ID_OBJTYPE 54, like stst15): a plant sample (type 53, naflbu*) makes the game look
    for a wind-animation skeleton of the new model and fail with "no skeleton". If the named sample is not in the map,
    any other structure from it is used."""
    import math
    fields, _raw = mob_parser.parse_mob_file(mob_path)
    sec = mob_scene._find_objsection(fields)
    base = None
    for o in mob_parser.find_all(sec.children, 'ID_OBJECT'):
        t = mob_parser.find_first(o.children, 'ID_OBJTEMPLATE')
        if t and t.value == base_template:
            base = o
            break
    if base is None:
        for o in mob_parser.find_all(sec.children, 'ID_OBJECT'):
            ty = mob_parser.find_first(o.children, 'ID_OBJTYPE')
            if ty is not None and ty.value == 54:
                base = o
                break
    if base is None:
        raise ValueError('В .mob нет объекта-образца "%s" и вообще ни одного строения (тип 54)' % base_template)
    ids = [f.value for f in mob_parser.find_all(sec.children, 'ID_NID') if isinstance(f.value, int)]
    new_id = (max(ids) if ids else 0) + 1
    new = mob_parser.clone_object(base)
    mob_parser.set_field(new, 'ID_NID', new_id)
    mob_parser.set_field(new, 'ID_OBJNAME', name or ('%s-%d' % (template, new_id)))
    mob_parser.set_field(new, 'ID_OBJTEMPLATE', template)
    mob_parser.set_field(new, 'ID_OBJPRIMTXTR', texture)
    if mob_parser.find_first(new.children, 'ID_OBJSECTXTR') is not None:
        mob_parser.set_field(new, 'ID_OBJSECTXTR', texture)
    mob_parser.set_field(new, 'ID_OBJPOSITION', (float(x), float(y), float(z)))
    half = math.radians(yaw_deg) / 2.0
    mob_parser.set_field(new, 'ID_OBJROTATION', (math.cos(half), 0.0, 0.0, math.sin(half)))
    mob_parser.set_field(new, 'ID_OBJCOMPLECTION', tuple(float(c) for c in complection))
    sec.children.append(new)
    data = mob_parser.write_chunks(fields)
    out = out_path or mob_path
    if os.path.abspath(out) == os.path.abspath(mob_path):
        safesave.backup_once(out)
    with open(out + '.tmp', 'wb') as f:
        f.write(data)
    os.replace(out + '.tmp', out)
    return new_id


# ------------------------------------------------------------------ one-call pipeline (dialog, CLI, tests)
import re

NAME_RE = re.compile(r'^[a-z][a-z0-9_]{0,15}$')


def find_texture(obj_path):
    """The texture the .obj's .mtl points at (map_Kd): looked up by file name next to the .obj, in ../Texture etc."""
    d = os.path.dirname(os.path.abspath(obj_path))
    mtls = []
    for line in open(obj_path, encoding='utf-8', errors='replace'):
        if line.startswith('mtllib'):
            mtls.append(line.split(None, 1)[1].strip())
            break
    if not mtls:
        mtls = [os.path.splitext(os.path.basename(obj_path))[0] + '.mtl']
    for m in mtls:
        mp = os.path.join(d, m)
        if not os.path.isfile(mp):
            continue
        for line in open(mp, encoding='utf-8', errors='replace'):
            if line.lower().startswith('map_kd'):
                name = line.split(None, 1)[1].strip().replace('\\', '/').split('/')[-1]
                for cand in (d, os.path.join(d, 'Texture'), os.path.join(d, 'textures'),
                             os.path.join(d, '..', 'Texture'), os.path.join(d, '..', 'textures')):
                    p = os.path.join(cand, name)
                    if os.path.isfile(p):
                        return os.path.normpath(p)
    return None


def _pow2(n, cap=1024, lo=4):
    p = lo
    while p < n and p < cap:
        p *= 2
    return p


def prepare_texture(png_path, vts, tris):
    """Returns (PIL image ready for write_mmp, crop or None). The part of the picture that the UVs use is cut out
    (photo collages are common) and scaled to power-of-two sizes <= 1024; UVs outside 0..1 (tiling) keep the full image."""
    from PIL import Image
    img = Image.open(png_path).convert('RGBA')
    W, H = img.size
    used = {t for tri in tris for _, t in tri}
    us = [vts[i][0] for i in used]
    vs = [vts[i][1] for i in used]
    tiled = min(us) < -0.001 or max(us) > 1.001 or min(vs) < -0.001 or max(vs) > 1.001
    if tiled:
        return img.resize((_pow2(W), _pow2(H)), Image.LANCZOS), None
    u0, f0, u1, f1 = uv_box(vts, tris)
    px = (int(u0 * W), int(f0 * H), min(W, int(u1 * W) + 1), min(H, int(f1 * H) + 1))
    crop = (px[0] / W, px[1] / H, px[2] / W, px[3] / H)
    out = img.crop(px).resize((_pow2(px[2] - px[0]), _pow2(px[3] - px[1])), Image.LANCZOS)
    return out, crop


def add_new_object(figures_res, textures_res, obj_path, template, height=0.7, y_up=True, png_path=None,
                   out_figures=None, out_textures=None):
    """Builds the model (+ texture) and writes them into figures.res / textures.res (or the out_* copies).
    Returns a summary dict; 'texture' is the name to use as ID_OBJPRIMTXTR ('default0' if there is no picture)."""
    import mmp_writer
    if not NAME_RE.match(template):
        raise ValueError('Имя шаблона: латиница в нижнем регистре, цифры и _, до 16 знаков, первая — буква.')
    res = ResFile(str(figures_res))
    try:
        existing = {n.lower() for n in res.get_filename_list()}
    finally:
        res.close()
    if template + '.mod' in existing or template + '.fig' in existing:
        raise ValueError('Модель «%s» уже есть в figures.res — выбери другое имя.' % template)
    pos, vts, tris = read_obj_mesh(obj_path)
    png = png_path or find_texture(obj_path)
    tex_name, crop, tex_size = 'default0', None, None
    mmp = None
    if png:
        img, crop = prepare_texture(png, vts, tris)
        mmp = mmp_writer.write_mmp(img)
        tex_name, tex_size = template, img.size
    pos, uv, tris = prepare_mesh(pos, vts, tris, height=height, y_up=y_up, crop=crop)
    entries = make_model_entries(template, pos, uv, tris)
    add_model(figures_res, template, entries, out_figures)
    if mmp is not None:
        add_texture(textures_res, template, mmp, out_textures)
    size = tuple(max(p[i] for p in pos) - min(p[i] for p in pos) for i in range(3))
    return {'template': template, 'texture': tex_name, 'vertices': len({tuple(p) for p in pos}),
            'triangles': len(tris), 'size': size, 'tex_size': tex_size, 'cropped': crop is not None}


def register_in_catalog(template, texture, parent='Bush00', objtype=53):
    """Lets "Создать объект" / mob_factory build instances of the new model (their fields are copied from the
    existing flora entries: same type, parent template and empty body-part filter)."""
    import mob_catalog
    mob_catalog.OBJECTS[template] = {'bodyparts': '00000000', 'kind': 'object', 'objtype': objtype,
                                     'parent': parent, 'prim': texture, 'sec': 'default0', 'uses': 0}


# ------------------------------------------------------------------ multi-part building from one big .obj
def _srgb(c):
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def read_mtl_colors(mtl_path):
    """{material: (r, g, b) 0..255 sRGB} from the Kd values (Blender writes them linear)."""
    out, cur = {}, None
    for line in open(mtl_path, encoding='utf-8', errors='replace'):
        p = line.split()
        if not p:
            continue
        if p[0] == 'newmtl':
            cur = line.split(None, 1)[1].strip()
            out[cur] = (200, 200, 200)
        elif p[0] == 'Kd' and cur:
            out[cur] = tuple(int(round(_srgb(float(x)) * 255)) for x in p[1:4])
    return out


def palette_texture(colors, cols=8, tile=(32, 16)):
    """One flat colour tile per material -> (PIL image, {material: (u, v_from_top)} tile centres)."""
    from PIL import Image
    names = sorted(colors)
    rows = max(1, -(-len(names) // cols))
    w, h = cols * tile[0], rows * tile[1]
    h = 1 << (h - 1).bit_length()
    h = max(h, 4)
    img = Image.new('RGBA', (w, h), (128, 128, 128, 255))
    centres = {}
    for i, n in enumerate(names):
        c, r = i % cols, i // cols
        img.paste(colors[n] + (255,), (c * tile[0], r * tile[1], (c + 1) * tile[0], (r + 1) * tile[1]))
        # game V = fraction from the image TOP (measured on real models, see viewport.py)
        centres[n] = ((c + 0.5) * tile[0] / w, (r + 0.5) * tile[1] / h)
    return img, centres


def read_obj_parts(path, groups, material_uv):
    """Streams a big .obj and returns {object_name: (positions, uvs, tris)} only for the objects in `groups`
    (set of names). Every face gets the UV of its material tile (flat colour). Positions are local per object."""
    pos = []
    cur = None
    mat = None
    parts = {}
    for line in open(path, encoding='utf-8', errors='replace'):
        c = line[:2]
        if c == 'v ':
            p = line.split()
            pos.append((float(p[1]), float(p[2]), float(p[3])))
        elif c == 'o ':
            cur = line[2:].strip()
            if cur in groups:
                parts[cur] = {'pos': [], 'map': {}, 'uvs': [], 'uvmap': {}, 'tris': []}
        elif line.startswith('usemtl'):
            mat = line.split(None, 1)[1].strip()
        elif c == 'f ' and cur in parts:
            d = parts[cur]
            corners = []
            for tok in line.split()[1:]:
                vi = int(tok.split('/')[0])
                vi = vi - 1 if vi > 0 else len(pos) + vi
                li = d['map'].get(vi)
                if li is None:
                    li = d['map'][vi] = len(d['pos'])
                    d['pos'].append(pos[vi])
                corners.append(li)
            ui = d['uvmap'].get(mat)
            if ui is None:
                ui = d['uvmap'][mat] = len(d['uvs'])
                d['uvs'].append(material_uv.get(mat, (0.01, 0.01)))
            for k in range(1, len(corners) - 1):
                d['tris'].append([(corners[0], ui), (corners[k], ui), (corners[k + 1], ui)])
    return {n: (d['pos'], d['uvs'], d['tris']) for n, d in parts.items()}


def read_obj_parts_meta(path, groups):
    """Как read_obj_parts, но без UV: {object: (positions, tris[(a, b, c)], [(object, material)] на каждый треугольник)}."""
    pos, cur, mat, parts = [], None, None, {}
    for line in open(path, encoding='utf-8', errors='replace'):
        c = line[:2]
        if c == 'v ':
            p = line.split()
            pos.append((float(p[1]), float(p[2]), float(p[3])))
        elif c == 'o ':
            cur = line[2:].strip()
            if cur in groups:
                parts[cur] = {'pos': [], 'map': {}, 'tris': [], 'meta': []}
        elif line.startswith('usemtl'):
            mat = line.split(None, 1)[1].strip()
        elif c == 'f ' and cur in parts:
            d = parts[cur]
            corners = []
            for tok in line.split()[1:]:
                vi = int(tok.split('/')[0])
                vi = vi - 1 if vi > 0 else len(pos) + vi
                li = d['map'].get(vi)
                if li is None:
                    li = d['map'][vi] = len(d['pos'])
                    d['pos'].append(pos[vi])
                corners.append(li)
            for k in range(1, len(corners) - 1):
                d['tris'].append((corners[0], corners[k], corners[k + 1]))
                d['meta'].append((cur, mat))
    return {n: (d['pos'], d['tris'], d['meta']) for n, d in parts.items()}


def make_model_entries_multi(template, parts, root, open_parts=None):
    """parts: {part_name: (pos, uv, tris)} already in game coordinates. `root` becomes the hierarchy root,
    all others hang off it (the layout of the game's own static buildings: base + wallNN/door/...)."""
    entries = []
    for name, (pos, uv, tris) in parts.items():
        fig = build_figure(pos, uv, tris, HEADER7, HEADER8, name,
                           open_positions=(open_parts or {}).get(name))
        entries.append((name, model_io._fig_bytes(fig, '_raw_uv_')))
    order = [root] + sorted(n for n in parts if n != root)
    lnk = struct.pack('<I', len(order) - 1) if False else struct.pack('<I', len(order) - 1)
    for n in order[1:]:
        a, b = n.encode('ascii') + b'\0', root.encode('ascii') + b'\0'
        lnk += struct.pack('<I', len(a)) + a + struct.pack('<I', len(b)) + b
    # the game's lists put the root first with an empty parent
    ra = root.encode('ascii') + b'\0'
    lnk = struct.pack('<I', len(order)) + struct.pack('<I', len(ra)) + ra + struct.pack('<I', 0) + lnk[4:]
    entries.append((template, lnk))
    bon = [(n, bytes(96)) for n in parts]
    return [(template + '.mod', _nested(entries)), (template + '.bon', _nested(bon))]


def transform_parts(parts, height, y_up=True, center=True):
    """Blender (Y up) -> game (Z up), one common scale so that the whole building is `height` m tall, the lowest
    point at z = 0 and (optionally) the footprint centred on x = y = 0."""
    conv = {}
    for n, (pos, uv, tris) in parts.items():
        conv[n] = [((x, -z, y) if y_up else (x, y, z)) for x, y, z in pos]
    allp = [p for ps in conv.values() for p in ps]
    lo = [min(p[i] for p in allp) for i in range(3)]
    hi = [max(p[i] for p in allp) for i in range(3)]
    s = height / max(hi[2] - lo[2], 1e-9)
    cx, cy = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2) if center else (0.0, 0.0)
    out = {}
    for n, (pos, uv, tris) in parts.items():
        out[n] = ([((x - cx) * s, (y - cy) * s, (z - lo[2]) * s) for x, y, z in conv[n]],
                  [(u, v) for u, v in uv], tris)
    return out, s, tuple((hi[i] - lo[i]) * s for i in range(3))


# ------------------------------------------------------------------ doors
def swing_door(door_pos, hut_centre=(0.0, 0.0), angle_deg=90.0, outward=True):
    """Opens a door leaf (game coordinates, z up) by rotating it about a vertical hinge axis at one of its vertical edges.
    The door is assumed to be a thin slab: the thin horizontal axis is its normal, the other one its width.
    The hinge is on one vertical edge (the one with the iron straps on the hut's door) (away from `hut_centre`). Returns (open_positions, info)."""
    import math
    xs = [p[0] for p in door_pos]
    ys = [p[1] for p in door_pos]
    ext = (max(xs) - min(xs), max(ys) - min(ys))
    thin = 0 if ext[0] < ext[1] else 1
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    n_out = [0.0, 0.0]
    n_out[thin] = 1.0 if (cx, cy)[thin] >= hut_centre[thin] else -1.0
    # looking at the door from outside = looking along -n_out; right = look x up, left = -right
    lx, ly = -n_out[0], -n_out[1]
    right = (ly, -lx)
    left = right      # as it turns out in the viewer the hinge straps of the hut door sit on this side
    wid = 1 - thin
    side = 1.0 if left[wid] > 0 else -1.0
    hx = (max(xs) if side > 0 else min(xs)) if wid == 0 else (min(xs) + max(xs)) / 2
    hy = (max(ys) if side > 0 else min(ys)) if wid == 1 else (min(ys) + max(ys)) / 2
    free = (-left[0], -left[1])                   # from the hinge towards the free edge
    best = None
    for sgn in (1, -1):
        a = math.radians(angle_deg) * sgn
        fx, fy = free[0] * math.cos(a) - free[1] * math.sin(a), free[0] * math.sin(a) + free[1] * math.cos(a)
        score = (fx * n_out[0] + fy * n_out[1]) * (1 if outward else -1)
        if best is None or score > best[0]:
            best = (score, a)
    a = best[1]
    c, s = math.cos(a), math.sin(a)
    out = [((hx + (x - hx) * c - (y - hy) * s), (hy + (x - hx) * s + (y - hy) * c), z) for x, y, z in door_pos]
    info = {'hinge': (hx, hy), 'normal_out': tuple(n_out), 'centre': (cx, cy), 'angle_deg': math.degrees(a),
            'width': ext[wid], 'thickness': ext[thin], 'z': (min(p[2] for p in door_pos), max(p[2] for p in door_pos))}
    return out, info


def add_lever_row(database_res, out_path, template, clone_from='stst57', place1=None, place2=None, no_places=False):
    """Adds a levers.ldb row for `template`, cloned from the row of an original lever (switch time, sound, material...).
    place1/place2 = (x, y) spots in the lever's own frame where the character stands to use it."""
    import copy, struct, eidb_schema
    from resfile import ResFile
    res = ResFile(str(database_res))
    with res.open('levers.ldb') as f:
        raw = f.read()
    res.close()
    t = eidb_schema.TypedDb('levers.ldb', raw)
    blk = t.file.block(1)
    src = None
    for i in range(len(blk.rows)):
        if t.get(1, i, 0) == clone_from:
            src = i
        if t.get(1, i, 0) == template:
            raise ValueError('в levers.ldb уже есть «%s»' % template)
    if src is None:
        raise ValueError('в levers.ldb нет образца «%s»' % clone_from)
    blk.rows.append(copy.deepcopy(blk.rows[src]))
    n = len(blk.rows) - 1
    t.set(1, n, 0, template)
    if no_places:
        # как у рычагов без точек подхода (stst58, stst95, мосты): число точек 0, байты точек - как в их строке
        other = None
        for i in range(len(blk.rows)):
            if t.get(1, i, 0) == 'stst58':
                other = i
        t.set(1, n, 2, 0)
        if other is not None:
            t.set(1, n, 1, t.get(1, other, 1))
        _rewrite_res(database_res, out_path, {'levers.ldb': t.to_bytes()})
        return n
    if place1 is not None or place2 is not None:
        old = t.get(1, n, 1)
        old = bytes.fromhex(old) if isinstance(old, str) else bytes(old)
        a = struct.unpack('<ffff', old[:16])
        p1 = place1 or (a[0], a[1])
        p2 = place2 or (a[2], a[3])
        t.set(1, n, 1, struct.pack('<ffff', p1[0], p1[1], p2[0], p2[1]).hex())
    _rewrite_res(database_res, out_path, {'levers.ldb': t.to_bytes()})
    return n


def place_lever_in_mob(mob_path, template, texture, src_mob, src_template='stst57', x=0.0, y=0.0, z=0.0, yaw_deg=0.0,
                       out_path=None, name=None, keep_original=False, complection=(0.0, 0.0, 0.5),
                       science=(1, 0, 0), require_door=True):
    """keep_original=True: the stock door instance is kept as it is (template, texture, parent id), only position/rotation change.
    Adds one ID_LEVER (a door) copied from an original door instance found in `src_mob` (door flags, 2 states,
    recalc-AI-graph) and re-pointed at the new model."""
    import math
    sfields, _ = mob_parser.parse_mob_file(src_mob)
    ssec = mob_scene._find_objsection(sfields)
    base = None
    for o in mob_parser.find_all(ssec.children, 'ID_LEVER'):
        g = lambda k: (lambda f: f.value if f else None)(mob_parser.find_first(o.children, k))
        if g('ID_OBJTEMPLATE') == src_template and (g('ID_LEVER_IS_DOOR') == 1 or not require_door):
            base = o
            break
    if base is None:
        raise ValueError('в %s нет двери «%s»' % (src_mob, src_template))
    fields, _raw = mob_parser.parse_mob_file(mob_path)
    sec = mob_scene._find_objsection(fields)
    ids = [f.value for f in mob_parser.find_all(sec.children, 'ID_NID') if isinstance(f.value, int)]
    new_id = (max(ids) if ids else 0) + 1
    new = mob_parser.clone_object(base)
    mob_parser.set_field(new, 'ID_NID', new_id)
    mob_parser.set_field(new, 'ID_OBJNAME', name or ('%s-%d' % (template, new_id)))
    if not keep_original:
        mob_parser.set_field(new, 'ID_OBJTEMPLATE', template)
        mob_parser.set_field(new, 'ID_PARENTTEMPLATE', template)
        mob_parser.set_field(new, 'ID_OBJPRIMTXTR', texture)
        mob_parser.set_field(new, 'ID_OBJSECTXTR', '')
        mob_parser.set_field(new, 'ID_OBJ_PARENT_ID', 0)
    mob_parser.set_field(new, 'ID_OBJPOSITION', (float(x), float(y), float(z)))
    half = math.radians(yaw_deg) / 2.0
    mob_parser.set_field(new, 'ID_OBJROTATION', (math.cos(half), 0.0, 0.0, math.sin(half)))
    mob_parser.set_field(new, 'ID_OBJCOMPLECTION', tuple(float(v) for v in complection))
    mob_parser.set_field(new, 'ID_LEVER_CUR_STATE', 0)
    # ID_LEVER_SCIENCE_STATS_NEW: (1,0,0) = игрок может пользоваться кликом; (8,N,0) = нужна наука N; (0,0,0) = только скрипт.
    # Копия двери из bz11k имела (0,0,0) -> дверь не реагировала на клик (причина «не открывается ни в одном варианте»).
    if science is not None:
        mob_parser.configure_lever(new, science=science)
    sec.children.append(new)
    data = mob_parser.write_chunks(fields)
    out = out_path or mob_path
    if os.path.abspath(out) == os.path.abspath(mob_path):
        safesave.backup_once(out)
    with open(out + '.tmp', 'wb') as f:
        f.write(data)
    os.replace(out + '.tmp', out)
    return new_id
