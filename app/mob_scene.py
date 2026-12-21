"""
Reads a .mob zone file and resolves each placed object/unit to real 3D
model parts from figures.res, ready to hand to the viewport as
FigureInstances.

Confirmed from real data this session, cross-checked against the
open-evil-islands engine source AND its doc/formats/{lnk,bon}.txt (a
from-scratch reverse-engineering writeup bundled with that project --
not just the C++ code):

  - ID_OBJECT (scenery) and ID_UNIT (NPCs/monsters) entries both carry
    ID_OBJTEMPLATE (a short name like "stbr8" or "unmoel0") and
    ID_OBJPOSITION (x, y, z floats) -- same field names, same meaning,
    confirmed on real ID_UNIT chunks this session (they are their own
    top-level chunk under ID_OBJECTSECTION, not wrapped in ID_OBJECT).
  - That template name matches a file in figures.res directly as
    "<template>.fig" for a single-part object (e.g. "ingm2witchhouse"),
    OR as "<template>.mod" for a multi-part object (trees, buildings
    with separate pieces, and every skeletal unit/NPC) -- a .mod is
    itself a nested .res archive (same container format as
    textures.res/figures.res).
  - A multi-part .mod ALWAYS also contains one entry named exactly
    like the template itself, and that entry is not a mesh: it is the
    object's .lnk file (body-part hierarchy), confirmed byte-for-byte
    against doc/formats/lnk.txt: uint32 link_count, then that many
    (child_name, parent_name) pairs, each a (uint32 length, bytes)
    string: uint32 link_count; link_count * (len1,name1,len2,name2).
    The hierarchy's root is the one link whose parent_name is empty.
    (An earlier pass at this file mis-read this as a "variant link"
    table naming alternative crown meshes for a tree -- the byte
    layout guess was right, the INTERPRETATION was wrong: it's a
    real skeleton/attachment hierarchy, confirmed once a full
    humanoid unit -- unmoel0, 13 parts, matching doc/formats/lnk.txt's
    own troll example almost structurally -- showed the same pattern
    at a much bigger, unambiguous scale.)
  - Each part's position relative to its PARENT (not the world) comes
    from a separate "<template>.bon" resource -- also a nested .res
    archive, one entry per part name, each a packed float32 array of
    8 vec3 "bind pose" offsets (one per complection variant; we use
    variant 0, "main", same as fig_parser.flatten_mesh's default).
    Confirmed non-trivial/non-zero real offsets on unmoel0 (e.g. "hd"
    relative to its parent "bd" is roughly (0, -0.23, 0.45) -- clearly
    a real translation, not noise), and confirmed they chain correctly
    by eye (see mod_maker's README for the verification render).
  - A placed instance's ID_OBJBODYPARTS, when non-empty, is a
    VISIBILITY FILTER over the hierarchy's part names -- confirmed
    against figentity.cpp's ce_figentity_create_renderlayers: all
    parts are hidden by default EXCEPT the ones named in the list.
    When ID_OBJBODYPARTS is empty, every part in the hierarchy is
    shown. This resolves what looked, in an earlier pass at this file,
    like "picking one of several alternative crown meshes" for a tree
    -- it's really a general part-visibility mechanism that happens to
    be used that way for some trees.

NOT YET CONFIRMED / honestly flagged:
  - Which of ID_OBJPOSITION's 3 components is "height" vs. the two
    ground-plane coordinates, and whether it lines up 1:1 with the
    .mpr sector grid's own (x, y) with no offset. We use the ordering
    consistent with how .fig models themselves are documented
    (Z-up: ground X/Y, then height), i.e. position = (world_x,
    world_y, height). This matched the world's plan extents well in
    testing, but the exact height convention (absolute vs. an offset
    from the terrain surface) was NOT independently confirmed against
    a live render. Flag any object that looks like it's floating or
    buried when you check it in the 3D window.
  - Object yaw: extracted from the rotation quaternion assuming it
    rotates around the same "height" axis as above. Multi-axis tilt
    is ignored (set to 0) for this first pass.
  - Units are drawn in a fixed BIND pose (the one encoded directly in
    .bon) -- no animation, no idle/walk cycles (that needs .anm, not
    wired in yet), and no actual bone ROTATION, only translation: each
    part is offset from its parent by the .bon vector but not rotated,
    which is fine for mostly-upright humanoid-ish poses (confirmed
    visually, see README) but will look wrong for any creature whose
    bind pose isn't close to "everything pointing the same way as its
    parent" (e.g. bent limbs, wings, tails).
"""
import io
import math
import struct

import mob_parser
import safesave
from resfile import ResFile


class SceneObject:
    __slots__ = ('template', 'name', 'x', 'y', 'z', 'yaw_deg', 'body_parts',
                 'primary_texture', 'secondary_texture', 'kind', 'field', 'nid',
                 'color', 'radius', 'radius2', 'areas')

    def __init__(self, template, name, x, y, z, yaw_deg, body_parts,
                 primary_texture='', secondary_texture='', kind='object',
                 field=None, nid=None, color=None, radius=None, radius2=None,
                 areas=None):
        # Marker-only extras (light/sound/particle/trap): display colour,
        # radius / outer radius (light range, sound radii, particle scale)
        # and, for magic traps, the list of ground circles {x, z, radius}.
        self.color, self.radius, self.radius2, self.areas = color, radius, radius2, areas
        self.template = template
        self.name = name
        self.x, self.y, self.z = x, y, z
        self.yaw_deg = yaw_deg
        self.body_parts = body_parts
        # ID_OBJPRIMTXTR / ID_OBJSECTXTR (.mob) -- real texture names
        # (no extension) for this placed instance. Confirmed against the
        # open-evil-islands engine source (figentity.cpp): a .fig mesh's
        # own texture_number field (1 or 2) just selects primary vs.
        # secondary from THIS pair, the actual name always comes from
        # the placed object, not from the model file itself.
        self.primary_texture = primary_texture
        self.secondary_texture = secondary_texture
        # 'object' (ID_OBJECT, plain scenery) or 'unit' (ID_UNIT, an
        # NPC/monster/creature) -- same placement fields either way,
        # kept only so the viewport/status text can tell them apart.
        self.kind = kind
        # Back-reference to the live mob_parser.MobField (ID_OBJECT or
        # ID_UNIT) this was built from, and its ID_NID -- set only when
        # built via load_mob_document(), which keeps the whole parsed
        # tree around for editing + saving. None for the lighter-weight
        # parse_zone_objects() (read-only use, e.g. the texture-coverage
        # self-tests) which doesn't need it.
        self.field = field
        self.nid = nid


def _quat_to_yaw_deg(quat):
    """Поворот объекта вокруг вертикали (в градусах, против часовой стрелки при взгляде сверху).
    В .mob кватернион хранится как W, X, Y, Z (подтверждено: единица = 1,0,0,0; у реальных объектов
    ненулевые только 1-й и 4-й компоненты; документация Kyr4l: «units turn about Z: w and z»)."""
    if not quat or len(quat) != 4:
        return 0.0
    w, x, y, z = quat
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _quat_mul(a, b):
    """Произведение кватернионов (w, x, y, z)."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def rotated_quat(quat, delta_deg):
    """Кватернион после дополнительного поворота на delta_deg вокруг вертикали (наклон, если был, сохраняется)."""
    q = tuple(quat) if quat and len(quat) == 4 else (1.0, 0.0, 0.0, 0.0)
    h = math.radians(delta_deg) / 2.0
    r = _quat_mul((math.cos(h), 0.0, 0.0, math.sin(h)), q)
    n = math.sqrt(sum(c * c for c in r)) or 1.0
    return tuple(c / n for c in r)


ROTATABLE_KINDS = ('object', 'unit', 'lever', 'torch')


def _clean_body_parts(raw_list):
    """ID_OBJBODYPARTS (STR_SAR) decoding currently leaks some non-string
    control bytes for short/garbled entries; keep only plausible
    identifier-like strings (letters, length > 2) rather than guessing
    further."""
    out = []
    if not raw_list:
        return out
    for s in raw_list:
        if isinstance(s, str) and len(s) > 2 and s.isprintable() and any(c.isalpha() for c in s):
            out.append(s)
    return out


def _find_objsection(fields):
    dbfile = mob_parser.find_first(fields, 'ID_OBJECTDBFILE') or (fields[0] if fields else None)
    if dbfile is None or not dbfile.children:
        return None
    return mob_parser.find_first(dbfile.children, 'ID_OBJECTSECTION')


# Chunk kinds that are NOT placed 3D models but points / areas in the zone.
MARKER_KINDS = ('light', 'sound', 'particle', 'trap')

# kind -> (id field, name field, position field, z_is_absolute)
# z is an OFFSET above the ground for objects/units/levers/torches and an
# ABSOLUTE world height for lights/sounds/particles -- checked against the
# real terrain of the game's own zones (z of objects has ~0 correlation with
# ground height, z of lights/sounds/particles 0.55-0.67 and sits 1-2 above it).
# Magic traps: their own z is ambiguous in the data, so it is treated as an
# offset like other objects and only the ground areas are drawn.
KIND_FIELDS = {
    'object':   ('ID_NID', 'ID_OBJNAME', 'ID_OBJPOSITION', False),
    'unit':     ('ID_NID', 'ID_OBJNAME', 'ID_OBJPOSITION', False),
    'lever':    ('ID_NID', 'ID_OBJNAME', 'ID_OBJPOSITION', False),
    'torch':    ('ID_NID', 'ID_OBJNAME', 'ID_OBJPOSITION', False),
    'trap':     ('ID_NID', 'ID_OBJNAME', 'ID_OBJPOSITION', False),
    'light':    ('ID_LIGHT_ID', 'ID_LIGHT_NAME', 'ID_LIGHT_POSITION', True),
    'sound':    ('ID_SOUND_ID', 'ID_SOUND_NAME', 'ID_SOUND_POSITION', True),
    'particle': ('ID_PARTICL_ID', 'ID_PARTICL_NAME', 'ID_PARTICL_POSITION', True),
}
_MARKER_CHUNKS = [('ID_LIGHT', 'light'), ('ID_SOUND', 'sound'), ('ID_PARTICL', 'particle'),
                  ('ID_MAGIC_TRAP', 'trap')]


def _extract_markers(objsection, keep_field_ref):
    out = []
    for chunk_name, kind in _MARKER_CHUNKS:
        id_f, name_f, pos_f, _abs = KIND_FIELDS[kind]
        for obj in mob_parser.find_all(objsection.children, chunk_name):
            pos = mob_parser.find_first(obj.children, pos_f)
            if pos is None or not pos.value:
                continue
            nm = mob_parser.find_first(obj.children, name_f)
            idf = mob_parser.find_first(obj.children, id_f)
            color = radius = radius2 = areas = None
            if kind == 'light':
                c = mob_parser.find_first(obj.children, 'ID_LIGHT_COLOR')
                r = mob_parser.find_first(obj.children, 'ID_LIGHT_RANGE')
                color = tuple(c.value) if c is not None and c.value else (1.0, 1.0, 1.0)
                radius = r.value if r is not None else None
            elif kind == 'sound':
                r = mob_parser.find_first(obj.children, 'ID_SOUND_RANGE')
                r2 = mob_parser.find_first(obj.children, 'ID_SOUND_RANGE2')
                radius = r.value if r is not None else None
                radius2 = r2.value if r2 is not None else None
            elif kind == 'particle':
                r = mob_parser.find_first(obj.children, 'ID_PARTICL_SCALE')
                radius = r.value if r is not None else None
            elif kind == 'trap':
                a = mob_parser.find_first(obj.children, 'ID_MT_AREAS')
                areas = list(a.value) if a is not None and a.value else []
            x, y, z = pos.value
            out.append(SceneObject(
                template='', name=(nm.value if nm else ''), x=x, y=y, z=z,
                yaw_deg=0.0, body_parts=[], kind=kind,
                field=(obj if keep_field_ref else None),
                nid=(idf.value if idf else None),
                color=color, radius=radius, radius2=radius2, areas=areas))
    return out


def _extract_scene_objects(objsection, include_units=True, keep_field_ref=False):
    """Shared by parse_zone_objects() (read-only, used by this module's
    own scale self-tests) and load_mob_document() (keeps a .field
    back-reference on every SceneObject, for in-place editing)."""
    wanted_chunks = [('ID_OBJECT', 'object'), ('ID_LEVER', 'lever'), ('ID_TORCH', 'torch')]
    if include_units:
        wanted_chunks.append(('ID_UNIT', 'unit'))

    out = []
    for chunk_name, kind in wanted_chunks:
        for obj in mob_parser.find_all(objsection.children, chunk_name):
            tmpl_f = mob_parser.find_first(obj.children, 'ID_OBJTEMPLATE')
            pos_f = mob_parser.find_first(obj.children, 'ID_OBJPOSITION')
            rot_f = mob_parser.find_first(obj.children, 'ID_OBJROTATION')
            name_f = mob_parser.find_first(obj.children, 'ID_OBJNAME')
            bp_f = mob_parser.find_first(obj.children, 'ID_OBJBODYPARTS')
            prim_f = mob_parser.find_first(obj.children, 'ID_OBJPRIMTXTR')
            sec_f = mob_parser.find_first(obj.children, 'ID_OBJSECTXTR')
            nid_f = mob_parser.find_first(obj.children, 'ID_NID')

            if tmpl_f is None or pos_f is None or not tmpl_f.value or not pos_f.value:
                continue

            x, y, z = pos_f.value
            yaw = _quat_to_yaw_deg(rot_f.value if rot_f else None)
            body_parts = _clean_body_parts(bp_f.value if bp_f else None)

            out.append(SceneObject(
                template=tmpl_f.value,
                name=(name_f.value if name_f else ''),
                x=x, y=y, z=z,
                yaw_deg=yaw,
                body_parts=body_parts,
                primary_texture=(prim_f.value if prim_f and prim_f.value else ''),
                secondary_texture=(sec_f.value if sec_f and sec_f.value else ''),
                kind=kind,
                field=(obj if keep_field_ref else None),
                nid=(nid_f.value if nid_f else None),
            ))
    if include_units:
        out.extend(_extract_markers(objsection, keep_field_ref))
    return out


def parse_zone_objects(mob_path, include_units=True):
    """Returns a list of SceneObject for every ID_OBJECT (plain scenery)
    and, when include_units is true, every ID_UNIT (NPC/monster) in the
    zone. Lights, sounds, particles, levers/traps etc. are still skipped
    -- those aren't placed real-geometry models. Read-only: the parsed
    field tree is discarded, so these SceneObjects can't be used to edit
    or save the file -- use load_mob_document() for that."""
    with open(mob_path, 'rb') as f:
        data = f.read()
    fields = mob_parser.parse_chunks(data)
    objsection = _find_objsection(fields)
    if objsection is None:
        return []
    return _extract_scene_objects(objsection, include_units)


def format_marker_params(o):
    """Editable parameters of a light/sound/particle as one line of text."""
    if o.kind == 'light':
        c = o.color or (1.0, 1.0, 1.0)
        return '%g %g %g  %g' % (c[0], c[1], c[2], o.radius if o.radius is not None else 0.0)
    if o.kind == 'sound':
        return '%g %g' % (o.radius or 0.0, o.radius2 or 0.0)
    return '%g' % (o.radius if o.radius is not None else 0.0)


def parse_marker_params(kind, text):
    """Inverse of format_marker_params. light: 'R G B radius' (colour 0..1,
    negative radius = darkness); sound: 'inner outer'; particle: 'scale'."""
    v = [float(x) for x in text.replace(',', ' ').split()]
    if kind == 'light':
        if len(v) != 4 or any(not 0.0 <= c <= 1.0 for c in v[:3]):
            raise ValueError('нужно 4 числа: R G B (каждое 0..1) и радиус')
        return {'color': tuple(v[:3]), 'radius': v[3]}
    if kind == 'sound':
        if len(v) != 2 or v[0] < 0 or v[1] < v[0]:
            raise ValueError('нужно 2 числа: внутренний и внешний радиус (внешний не меньше внутреннего)')
        return {'radius': v[0], 'radius2': v[1]}
    if kind == 'particle':
        if len(v) != 1 or v[0] <= 0:
            raise ValueError('нужно одно положительное число — масштаб')
        return {'radius': v[0]}
    raise ValueError('у этого объекта нет редактируемых параметров')


class MobDocument:
    """A loaded .mob zone file kept around for in-place editing: the
    full parsed field tree (so we can write it back byte-for-byte except
    for what we deliberately changed, same guarantee as mob_parser's
    existing write_chunks()), plus the ID_OBJECTSECTION node new objects
    get appended to, plus the live SceneObject list (each with a .field
    back-reference into the tree)."""

    def __init__(self, path, fields, objsection, objects):
        self.path = path
        self.fields = fields
        self.objsection = objsection
        self.objects = objects  # list[SceneObject], mutated in place by the viewport
        self.dirty = False      # unsaved edits exist

    def remove_object(self, scene_obj):
        if scene_obj.field in self.objsection.children:
            self.objsection.children.remove(scene_obj.field)
        if scene_obj in self.objects:
            self.objects.remove(scene_obj)
        self.dirty = True

    def duplicate_object(self, scene_obj, dx=2.0, dy=2.0, dz=0.0):
        """Clones scene_obj's underlying field with a fresh collision-free
        id (ID_NID for objects/units/levers/torches/traps; the kind's own id
        field for lights/sounds/particles), offsets its position by
        (dx, dy, dz), appends it to the section and returns the new
        SceneObject (also appended to self.objects)."""
        self.dirty = True
        id_f, name_f, pos_f, _abs = KIND_FIELDS[scene_obj.kind]
        new_field = mob_parser.clone_object(scene_obj.field)

        existing = [f.value for f in mob_parser.find_all(self.objsection.children, id_f)
                    if isinstance(f.value, int)]
        new_id = (max(existing) if existing else 0) + 1
        mob_parser.set_field(new_field, id_f, new_id)

        new_x, new_y, new_z = scene_obj.x + dx, scene_obj.y + dy, scene_obj.z + dz
        mob_parser.set_field(new_field, pos_f, (new_x, new_y, new_z))

        new_name = (scene_obj.name or scene_obj.template or scene_obj.kind) + '_copy%d' % new_id
        try:
            mob_parser.set_field(new_field, name_f, new_name)
        except KeyError:
            new_name = scene_obj.name

        self.objsection.children.append(new_field)

        new_obj = SceneObject(
            template=scene_obj.template,
            name=new_name,
            x=new_x, y=new_y, z=new_z,
            yaw_deg=scene_obj.yaw_deg,
            body_parts=list(scene_obj.body_parts),
            primary_texture=scene_obj.primary_texture,
            secondary_texture=scene_obj.secondary_texture,
            kind=scene_obj.kind,
            field=new_field,
            nid=new_id,
            color=scene_obj.color, radius=scene_obj.radius, radius2=scene_obj.radius2,
            areas=(list(scene_obj.areas) if scene_obj.areas is not None else None),
        )
        self.objects.append(new_obj)
        return new_obj

    def move_object(self, scene_obj, x, y, z):
        self.dirty = True
        scene_obj.x, scene_obj.y, scene_obj.z = x, y, z
        mob_parser.set_field(scene_obj.field, KIND_FIELDS[scene_obj.kind][2], (x, y, z))

    def rotate_object(self, scene_obj, delta_deg=None, yaw_deg=None):
        """Поворачивает объект вокруг вертикали: на delta_deg или до абсолютного yaw_deg.
        Пишет ID_OBJROTATION в дерево полей; возвращает новый yaw. Только для объектов/существ/рычагов/факелов."""
        if scene_obj.kind not in ROTATABLE_KINDS or scene_obj.field is None:
            raise ValueError('этот тип объекта не поворачивается')
        rot_f = mob_parser.find_first(scene_obj.field.children, 'ID_OBJROTATION')
        old = tuple(rot_f.value) if rot_f is not None and rot_f.value else (1.0, 0.0, 0.0, 0.0)
        if delta_deg is None:
            delta_deg = (yaw_deg or 0.0) - _quat_to_yaw_deg(old)
        q = rotated_quat(old, delta_deg)
        if rot_f is None:       # у объекта нет поля поворота: добавляем сразу после позиции
            kids = scene_obj.field.children
            pos = mob_parser.find_first(kids, 'ID_OBJPOSITION')
            kids.insert(kids.index(pos) + 1 if pos in kids else len(kids), mob_parser.make_field(0x0000B00A, q))
        else:
            mob_parser.set_field(scene_obj.field, 'ID_OBJROTATION', q)
        scene_obj.yaw_deg = _quat_to_yaw_deg(q)
        self.dirty = True
        return scene_obj.yaw_deg

    def set_marker_param(self, scene_obj, **params):
        """Edits light/sound/particle parameters in the real field tree and
        on the SceneObject. Supported: light: color=(r,g,b), radius;
        sound: radius, radius2; particle: scale (as radius)."""
        self.dirty = True
        k = scene_obj.kind
        f = scene_obj.field
        if k == 'light':
            if 'color' in params:
                mob_parser.configure_light(f, color=tuple(params['color']))
                scene_obj.color = tuple(params['color'])
            if 'radius' in params:
                mob_parser.configure_light(f, radius=float(params['radius']))
                scene_obj.radius = float(params['radius'])
        elif k == 'sound':
            if 'radius' in params:
                mob_parser.configure_sound(f, radius1=float(params['radius']))
                scene_obj.radius = float(params['radius'])
            if 'radius2' in params:
                mob_parser.configure_sound(f, radius2=float(params['radius2']))
                scene_obj.radius2 = float(params['radius2'])
        elif k == 'particle':
            if 'radius' in params:
                mob_parser.configure_particle(f, scale=float(params['radius']))
                scene_obj.radius = float(params['radius'])

    def serialize(self):
        return mob_parser.write_chunks(self.fields)

    def autosave(self):
        """Writes <path>.autosave (the real file is untouched)."""
        safesave.write_autosave(self.path, self.serialize())

    def save(self, path=None):
        """Serializes the whole tree back to bytes (mob_parser.
        write_chunks -- round-trips every field we didn't touch
        byte-for-byte) and writes it atomically to `path` (default: the
        path this was loaded from). Overwriting an existing file for the
        first time keeps the untouched original as <file>.bak."""
        out_path = path or self.path
        data = self.serialize()
        safesave.backup_once(out_path)
        safesave.atomic_write(out_path, data)
        safesave.clear_autosave(self.path)
        self.path = out_path
        safesave.clear_autosave(out_path)
        self.dirty = False
        return out_path


def load_mob_document(mob_path, include_units=True, real_path=None):
    """Like parse_zone_objects(), but returns a MobDocument that keeps
    the full field tree around so the viewport can move/duplicate/
    delete placed objects and save the result back to a real .mob file."""
    with open(mob_path, 'rb') as f:
        data = f.read()
    fields = mob_parser.parse_chunks(data)
    objsection = _find_objsection(fields)
    if objsection is None:
        doc = MobDocument(real_path or mob_path, fields, None, [])
    else:
        objects = _extract_scene_objects(objsection, include_units, keep_field_ref=True)
        doc = MobDocument(real_path or mob_path, fields, objsection, objects)
    if real_path and real_path != mob_path:
        doc.dirty = True        # loaded from an autosave: differs from the real file
    return doc


def _lower_variants(name):
    """.res lookups are lower-ascii-cased; also the template string may
    carry its own case."""
    return name if name.islower() else name.lower()


def _parse_lnk(data):
    """Parse a .lnk body-part hierarchy record (confirmed byte-for-byte
    against doc/formats/lnk.txt -- see module docstring). Returns
    (root_name, {child_name: parent_name}); parent_name is '' for the
    root. Returns (None, {}) if the bytes don't look like a valid lnk
    record (defensive -- real data always parsed cleanly in testing)."""
    parent_of = {}
    root = None
    try:
        count = struct.unpack_from('<i', data, 0)[0]
        pos = 4
        for _ in range(count):
            ln1 = struct.unpack_from('<i', data, pos)[0]
            pos += 4
            child = data[pos:pos + ln1].split(b'\x00', 1)[0].decode('ascii', 'replace')
            pos += ln1
            ln2 = struct.unpack_from('<i', data, pos)[0]
            pos += 4
            parent = data[pos:pos + ln2].split(b'\x00', 1)[0].decode('ascii', 'replace')
            pos += ln2
            parent_of[child] = parent
            if not parent and root is None:
                root = child
    except (struct.error, IndexError):
        return None, {}
    return root, parent_of


def _parse_bon_offsets(bon_container_data):
    """.bon container (nested .res archive, one entry per part name,
    each a packed float32 array of 8 vec3 "bind pose" offsets -- one
    per complection variant, see doc/formats/bon.txt). Returns
    {part_name: (x, y, z)} using variant 0 ("main"), same convention as
    fig_parser.flatten_mesh's default complection."""
    offsets = {}
    try:
        bon_res = ResFile(io.BytesIO(bon_container_data))
    except Exception:
        return offsets
    for name in bon_res.get_filename_list():
        try:
            with bon_res.open(name) as f:
                data = f.read()
            if len(data) >= 12:
                x, y, z = struct.unpack_from('<fff', data, 0)
                offsets[name] = (x, y, z)
        except Exception:
            continue
    return offsets


def resolve_model_hierarchy(template, figures_res):
    """Skeleton of a multi-part model for animation: returns
    (parent_of, own_offsets, part_names) where parent_of = {part: parent or ''},
    own_offsets = {part: (x,y,z)} bone offset RELATIVE TO ITS PARENT (from
    <template>.bon, variant 0) and part_names = the real mesh parts, or None for
    single-mesh models / when nothing is found. Same lookup as
    resolve_model_parts, minus the accumulation and the mesh loading."""
    names = figures_res.get_filename_list()
    lower_lookup = {_lower_variants(n): n for n in names}
    mod_name = _lower_variants(template) + '.mod'
    if mod_name not in lower_lookup:
        return None
    with figures_res.open(lower_lookup[mod_name]) as f:
        mod_data = f.read()
    try:
        inner = ResFile(io.BytesIO(mod_data))
    except Exception:
        return None
    inner_names = inner.get_filename_list()
    inner_lower = {n.lower(): n for n in inner_names}
    lnk_entry = inner_lower.get(template.lower())
    if lnk_entry is None:
        return None
    with inner.open(lnk_entry) as f:
        lnk_data = f.read()
    if lnk_data[:4] == b'FIG8':
        return None
    _root, parent_of = _parse_lnk(lnk_data)
    if not parent_of:
        return None
    parts = []
    for n in inner_names:
        if n == lnk_entry:
            continue
        with inner.open(n) as f:
            if f.read(4) == b'FIG8':
                parts.append(n)
    bon_name = _lower_variants(template) + '.bon'
    own = {}
    if bon_name in lower_lookup:
        with figures_res.open(lower_lookup[bon_name]) as f:
            own = _parse_bon_offsets(f.read())
    return parent_of, own, parts


def resolve_model_parts(template, figures_res: ResFile, body_parts=None):
    """Returns a list of (fig_bytes, part_name, offset_xyz) for every
    VISIBLE part of `template`, or None if nothing matching was found.

    A simple object resolves to exactly one part at offset (0,0,0): try
    "<template>.fig" directly.

    A multi-part object ("<template>.mod", a nested .res archive) always
    also contains one entry named exactly like the template -- that is
    its .lnk hierarchy (see module docstring), not a mesh. Every OTHER
    entry in the .mod is a real part mesh. Each part's offset from its
    PARENT comes from "<template>.bon" (another nested .res archive,
    looked up at the top level of figures_res); offsets are accumulated
    up the hierarchy to get each part's position relative to the
    template's own root, which is where the placed object's position/
    rotation then gets applied (by the caller, same as any single-mesh
    object).

    `body_parts`, when non-empty (from the placed instance's own
    ID_OBJBODYPARTS), is a VISIBILITY FILTER: only those named parts are
    returned (but every part's offset is still computed, since a hidden
    part can be the parent of a visible one). When empty, every part in
    the hierarchy is returned.
    """
    names = figures_res.get_filename_list()
    lower_lookup = {_lower_variants(n): n for n in names}

    fig_name = _lower_variants(template) + '.fig'
    if fig_name in lower_lookup:
        with figures_res.open(lower_lookup[fig_name]) as f:
            return [(f.read(), template, (0.0, 0.0, 0.0))]

    mod_name = _lower_variants(template) + '.mod'
    if mod_name not in lower_lookup:
        return None

    with figures_res.open(lower_lookup[mod_name]) as f:
        mod_data = f.read()
    try:
        inner = ResFile(io.BytesIO(mod_data))
    except Exception:
        return None
    inner_names = inner.get_filename_list()
    if not inner_names:
        return None
    inner_lower = {n.lower(): n for n in inner_names}

    def _read(part_name):
        with inner.open(part_name) as f:
            return f.read()

    def _is_fig8(data):
        return data[:4] == b'FIG8'

    lnk_entry = inner_lower.get(template.lower())
    root = None
    parent_of = {}
    if lnk_entry is not None:
        lnk_data = _read(lnk_entry)
        if not _is_fig8(lnk_data):
            root, parent_of = _parse_lnk(lnk_data)

    mesh_names = [n for n in inner_names if n != lnk_entry]
    mesh_data = {}
    for n in mesh_names:
        d = _read(n)
        if _is_fig8(d):
            mesh_data[n] = d
    if not mesh_data:
        return None

    # Bone offsets (relative to parent), looked up at the TOP level of
    # figures_res, not inside the .mod -- confirmed via figproto.cpp.
    bon_name = _lower_variants(template) + '.bon'
    bon_offsets = {}
    if bon_name in lower_lookup:
        with figures_res.open(lower_lookup[bon_name]) as f:
            bon_offsets = _parse_bon_offsets(f.read())

    world_offset = {}

    def _accumulate(part_name, seen):
        if part_name in world_offset:
            return world_offset[part_name]
        if part_name in seen:
            # Cyclic/malformed hierarchy -- bail out to (0,0,0) rather
            # than recursing forever; not seen on any real data tested.
            return (0.0, 0.0, 0.0)
        seen = seen | {part_name}
        own = bon_offsets.get(part_name, (0.0, 0.0, 0.0))
        parent = parent_of.get(part_name, '')
        if parent:
            px, py, pz = _accumulate(parent, seen)
            result = (px + own[0], py + own[1], pz + own[2])
        else:
            result = own
        world_offset[part_name] = result
        return result

    for n in mesh_data:
        _accumulate(n, frozenset())

    if body_parts:
        wanted = {b.lower() for b in body_parts}
        visible = [n for n in mesh_data if n.lower() in wanted]
        if not visible:
            # None of the requested names matched a real part -- fall
            # back to showing everything rather than nothing.
            visible = list(mesh_data)
    else:
        visible = list(mesh_data)

    return [(mesh_data[n], n, world_offset.get(n, (0.0, 0.0, 0.0))) for n in visible]
