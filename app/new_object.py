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
def place_in_mob(mob_path, template, texture, x, y, z=0.0, yaw_deg=0.0, base_template='naflbu6',
                 out_path=None, name=None, complection=(0.5, 0.5, 0.5)):
    """Adds one ID_OBJECT (copied from an existing `base_template` instance, so all the fields are the usual ones)."""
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
        raise ValueError('В .mob нет объекта-образца "%s"' % base_template)
    ids = [f.value for f in mob_parser.find_all(sec.children, 'ID_NID') if isinstance(f.value, int)]
    new_id = (max(ids) if ids else 0) + 1
    new = mob_parser.clone_object(base)
    mob_parser.set_field(new, 'ID_NID', new_id)
    mob_parser.set_field(new, 'ID_OBJNAME', name or ('%s-%d' % (template, new_id)))
    mob_parser.set_field(new, 'ID_OBJTEMPLATE', template)
    mob_parser.set_field(new, 'ID_OBJPRIMTXTR', texture)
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
