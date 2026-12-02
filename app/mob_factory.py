"""
Builds NEW zone records (light, sound, particle, decoration, lever, torch,
unit) from scratch -- no template object needed in the zone.

How it stays faithful: across the game's own 99 .mob files every kind of record
has ONE fixed field order (verified), so mob_defaults.DEFAULTS holds the
most-common value of every field in that order, and mob_catalog holds, per
model template / unit prototype, the textures and parent template the game
itself places it with. A new record = defaults + the caller's values.

Position convention (see mob_scene.KIND_FIELDS): lights / sounds / particles
take an ABSOLUTE world height as z; everything else takes an offset above the
ground.
"""
import struct

import mob_catalog
import mob_types
from mob_types import describe
import mob_defaults
import mob_parser
import mob_scene

_SOUND_FILE_TYPE = 0x0000CC0A      # ID_SOUND_RESNAME's own type id, repeated per entry


def _build_tree(spec):
    out = []
    for type_id, content in spec:
        kind, name, note = describe(type_id)
        if isinstance(content, list):
            f = mob_parser.MobField(type_id, kind, name, note, b'')
            f.children = _build_tree(content)
        else:
            payload = bytes.fromhex(content)
            f = mob_parser.MobField(type_id, kind, name, note, payload)
            f.value = mob_parser._decode_payload(kind, payload, name)
        out.append(f)
    return out


_TOP = {'object': 'ID_OBJECT', 'unit': 'ID_UNIT', 'lever': 'ID_LEVER', 'torch': 'ID_TORCH',
        'light': 'ID_LIGHT', 'sound': 'ID_SOUND', 'particle': 'ID_PARTICL', 'trap': 'ID_MAGIC_TRAP'}


def _top_type_id(kind):
    for tid, (_k, nm, _n) in mob_types.MOB_TYPES.items():
        if nm == _TOP[kind]:
            return tid
    raise KeyError(_TOP[kind])


def _build_tree_top(kind):
    tid = _top_type_id(kind)
    k, name, note = describe(tid)
    rec = mob_parser.MobField(tid, k, name, note, b'')
    rec.children = _build_tree(mob_defaults.DEFAULTS[kind])
    return rec


def _set_raw(rec, name, payload):
    f = mob_parser.find_first(rec.children, name)
    if f is None:
        raise KeyError(name)
    f.payload = payload
    f.value = mob_parser._decode_payload(f.kind, payload, f.name)


def encode_sound_files(files):
    out = struct.pack('<I', len(files))
    for s in files:
        b = s.encode('cp1251')
        out += struct.pack('<II', _SOUND_FILE_TYPE, 8 + len(b)) + b
    return out


def decode_sound_files(payload):
    (n,) = struct.unpack_from('<I', payload, 0)
    pos, files = 4, []
    for _ in range(n):
        _t, ln = struct.unpack_from('<II', payload, pos)
        files.append(payload[pos + 8:pos + ln].decode('cp1251'))
        pos += ln
    return files


def _next_id(doc, id_field):
    existing = [f.value for f in mob_parser.find_all(doc.objsection.children, id_field)
                if isinstance(f.value, int)]
    return (max(existing) if existing else 0) + 1


def _register(doc, rec, kind):
    """Appends rec to the zone and returns the SceneObject for it."""
    doc.dirty = True
    doc.objsection.children.append(rec)
    probe = mob_parser.MobField(0, 'REC', 'PROBE', '', b'')
    probe.children = [rec]
    obj = mob_scene._extract_scene_objects(probe, include_units=True, keep_field_ref=True)[0]
    doc.objects.append(obj)
    return obj


def create(doc, kind, pos, **opts):
    """Creates a new record of `kind` at pos=(x, y, z) in `doc` (a
    mob_scene.MobDocument) and returns its SceneObject.

    kind 'light':    color=(r,g,b) 0..1, radius, shadow=1
         'sound':    files=[...], radius, radius2, ambient=0, music=0
         'particle': type_code, scale
         'object' / 'lever' / 'torch': template=<model name> (textures, parent
                     template and body-part filter come from mob_catalog)
         'unit':     prototype=<unit prototype name from the database>
    Raises ValueError for an unknown template/prototype."""
    id_f, name_f, pos_f, _abs = mob_scene.KIND_FIELDS[kind]
    rec = _build_tree_top(kind)
    new_id = _next_id(doc, id_f)
    mob_parser.set_field(rec, id_f, new_id)
    mob_parser.set_field(rec, pos_f, tuple(float(v) for v in pos))

    if kind == 'light':
        mob_parser.set_field(rec, name_f, 'Light-%d' % new_id)
        mob_parser.configure_light(rec, color=tuple(opts.get('color', (1.0, 1.0, 1.0))),
                                   radius=float(opts.get('radius', 10.0)), shadow=opts.get('shadow', 1))
    elif kind == 'sound':
        mob_parser.set_field(rec, name_f, 'Sound-%d' % new_id)
        files = opts.get('files') or []
        if not files:
            raise ValueError('у звука должен быть хотя бы один файл')
        _set_raw(rec, 'ID_SOUND_RESNAME', encode_sound_files(files))  # same layout as unit_behavior.encode_multi
        r1, r2 = float(opts.get('radius', 10.0)), float(opts.get('radius2', 25.0))
        mob_parser.configure_sound(rec, radius1=r1, radius2=r2, ambient=opts.get('ambient', 0),
                                   music=opts.get('music', 0))
    elif kind == 'particle':
        mob_parser.set_field(rec, name_f, 'Particles source-%d' % new_id)
        mob_parser.configure_particle(rec, type_code=opts.get('type_code'), scale=float(opts.get('scale', opts.get('radius', 1.0))))
    elif kind in ('object', 'lever', 'torch'):
        tpl = opts.get('template')
        info = mob_catalog.OBJECTS.get(tpl)
        if info is None:
            raise ValueError('модель «%s» не встречается в зонах игры — нечем заполнить текстуры' % tpl)
        if info.get('kind') != kind:
            raise ValueError('«%s» в игре это %s, а не %s' % (tpl, info.get('kind'), kind))
        mob_parser.set_field(rec, 'ID_OBJTEMPLATE', tpl)
        mob_parser.set_field(rec, name_f, '%s-%d' % (tpl, new_id))
        mob_parser.set_field(rec, 'ID_OBJPRIMTXTR', info['prim'])
        mob_parser.set_field(rec, 'ID_OBJSECTXTR', info['sec'])
        mob_parser.set_field(rec, 'ID_PARENTTEMPLATE', info['parent'])
        _set_raw(rec, 'ID_OBJBODYPARTS', bytes.fromhex(info['bodyparts']))
        mob_parser.set_field(rec, 'ID_OBJTYPE', info['objtype'])
    elif kind == 'unit':
        proto = opts.get('prototype')
        info = mob_catalog.UNITS.get(proto)
        if info is None:
            raise ValueError('прототип «%s» не встречается в зонах игры — не известна его модель' % proto)
        mob_parser.set_field(rec, 'ID_UNIT_PROTOTYPE', proto)
        mob_parser.set_field(rec, 'ID_OBJTEMPLATE', info['template'])
        mob_parser.set_field(rec, name_f, '%s-%d' % (proto, new_id))
        mob_parser.set_field(rec, 'ID_OBJPRIMTXTR', info['prim'])
        mob_parser.set_field(rec, 'ID_OBJSECTXTR', info['sec'])
        mob_parser.set_field(rec, 'ID_PARENTTEMPLATE', info['parent'])
        _set_raw(rec, 'ID_OBJBODYPARTS', bytes.fromhex(info['bodyparts']))
        mob_parser.set_field(rec, 'ID_OBJTYPE', info['objtype'])
        mob_parser.set_field(rec, 'ID_OBJ_PLAYER', info['player'])
    else:
        raise ValueError('создание «%s» не поддерживается' % kind)
    return _register(doc, rec, kind)
