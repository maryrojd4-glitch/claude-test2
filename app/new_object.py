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
