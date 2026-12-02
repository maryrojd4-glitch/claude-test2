#!/usr/bin/env python3
"""
mob_parser.py -- Parser for Evil Islands MapEd .mob files.

Format (reverse-engineered + confirmed against mob_desc.txt, community
documentation extracted from the "Mob5" mob-viewer tool):

Each field is a TLV-ish chunk:
    TypeID      : uint32 LE  (identifies the field, see mob_types.py)
    TotalLength : uint32 LE  (total length of this chunk INCLUDING this
                              8-byte header)
    Payload     : TotalLength - 8 bytes

If the TypeID's registered kind is REC, the payload is itself a sequence
of further chunks (parsed recursively) -- i.e. it's a simple hierarchical
chunk format, similar in spirit to RIFF/IFF.

Usage:
    python mob_parser.py somefile.mob
"""
import struct
import sys
import os
import copy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mob_types import describe


class MobField:
    def __init__(self, type_id, kind, name, note, payload):
        self.type_id = type_id
        self.kind = kind
        self.name = name
        self.note = note
        self.payload = payload      # raw bytes
        self.children = None        # list[MobField], only for kind == 'REC'
        self.value = None           # decoded value, for non-REC kinds

    def __repr__(self):
        if self.kind == 'REC':
            return '{0}({1} children)'.format(self.name, len(self.children or []))
        return '{0}={1!r}'.format(self.name, self.value)


def _decode_unit_stats(payload):
    """
    Byte-exact decoder for ID_UNIT_STATS (172 bytes), reverse-engineered by
    cross-checking against the Mob5 tool's own decoded value list for a
    real Cyclops unit (see conversation history) -- every one of the 48
    values matched exactly, so this layout is empirically confirmed, not
    guessed. Field *names* below are best-effort interpretation based on
    position/magnitude/context (cross-referenced against client_server.lua's
    UnitServerStats) and are less certain than the byte layout itself.
    """
    if len(payload) != 172:
        # Unexpected size for this unit (e.g. a different unit type might
        # have a different layout) -- fall back to raw bytes rather than
        # risk misreading.
        return {'_raw': payload}

    vals = {}
    vals['stat_a_int'] = struct.unpack_from('<i', payload, 0)[0]
    vals['stat_b_int'] = struct.unpack_from('<i', payload, 4)[0]
    vals['stat_c_int'] = struct.unpack_from('<i', payload, 8)[0]
    vals['stat_d_int'] = struct.unpack_from('<i', payload, 12)[0]
    vals['unk_16'] = struct.unpack_from('<f', payload, 16)[0]
    vals['unk_20'] = struct.unpack_from('<f', payload, 20)[0]
    # 8 floats at 24-55: plausibly the natural-attack-weapon (naw*) block
    # from client_server.lua's UnitServerStats (nawRange, nawToHit,
    # nawToHitRandom, nawParry, nawWeight, nawDamageMin, nawDamageRandom,
    # nawActions) -- magnitudes fit (small fractions for to-hit/parry, a
    # damage-like value of 1.7) but this mapping is not independently
    # confirmed, unlike the byte offsets themselves.
    naw_names = ['naw_range', 'naw_to_hit', 'naw_to_hit_random', 'naw_parry',
                 'naw_weight', 'naw_damage_min', 'naw_damage_random', 'naw_actions']
    for i, name in enumerate(naw_names):
        vals[name] = struct.unpack_from('<f', payload, 24 + i * 4)[0]
    vals['unk_byte_56'] = payload[56]
    vals['unk_byte_57'] = payload[57]
    for i, off in enumerate(range(60, 112, 4)):
        vals['unk_float_{0}'.format(off)] = struct.unpack_from('<f', payload, off)[0]
    vals['stat_e_int_112'] = struct.unpack_from('<i', payload, 112)[0]
    for off in range(116, 164, 4):
        vals['unk_float_{0}'.format(off)] = struct.unpack_from('<f', payload, off)[0]
    # 6 trailing bytes -- magnitude (100 each here) and count (exactly 6)
    # strongly suggests SenseType (consts.lua has exactly 6 senses: Sight,
    # Infra, SenseLife, Hearing, Smell, Tracking).
    sense_names = ['sense_sight', 'sense_infra', 'sense_life', 'sense_hearing', 'sense_smell', 'sense_tracking']
    for i, name in enumerate(sense_names):
        vals[name] = payload[164 + i]
    return vals


def _decode_trap_areas(payload):
    """
    Byte-exact decoder for ID_MT_AREAS (0xBBAB0003, kind STR_S01 -- the
    kind label is a leftover from an earlier wrong guess that this was a
    fixed-count string array; it is NOT strings).

    CONFIRMED against all 13 real ID_MAGIC_TRAP instances across
    zone11.mob, zone13.mob, zone2.mob, zone3obr(-lmp).mob and zone8.mob:
    layout is
        count : uint32 LE
        count * (x : float, z : float, radius : float)   -- 12 bytes each
    i.e. a DWORD count followed by that many (x, z, radius) circles in
    the zone's horizontal plane (same x/z axes as the first/third
    components people usually read off ID_OBJPOSITION; the trap's own
    ID_OBJPOSITION sits close to one of these circles' center in every
    sample checked). `radius` came out as clean round-ish values (1.5,
    2.0, 2.5, 3.0, 4.0, 10.0, 15.0, 30.0 ...) in every sample, which is
    strong confirmation this is a radius and not some other float.
    Every sample round-trips byte-identically through encode(decode(x)).
    """
    if len(payload) < 4:
        return {'_raw': payload}
    count = struct.unpack_from('<I', payload, 0)[0]
    expected_len = 4 + count * 12
    if expected_len != len(payload):
        # Doesn't match the confirmed layout -- don't guess, keep raw.
        return {'_raw': payload}
    areas = []
    for i in range(count):
        x, z, radius = struct.unpack_from('<fff', payload, 4 + i * 12)
        areas.append({'x': x, 'z': z, 'radius': radius})
    return areas


def _decode_trap_targets(payload):
    """
    Byte-exact decoder for ID_MT_TARGETS (0xBBAB0004, kind STR_S02 --
    same leftover-label caveat as _decode_trap_areas).

    CONFIRMED against all 13 real ID_MAGIC_TRAP instances: layout is
        count : uint32 LE
        count * (x : float, z : float)                   -- 8 bytes each
    i.e. a DWORD count followed by that many (x, z) target points (no
    radius) in the same horizontal plane as the Areas circles -- in every
    sample with a target, its (x, z) sits near the corresponding area's
    center. Every sample round-trips byte-identically.
    """
    if len(payload) < 4:
        return {'_raw': payload}
    count = struct.unpack_from('<I', payload, 0)[0]
    expected_len = 4 + count * 8
    if expected_len != len(payload):
        return {'_raw': payload}
    targets = []
    for i in range(count):
        x, z = struct.unpack_from('<ff', payload, 4 + i * 8)
        targets.append({'x': x, 'z': z})
    return targets


def _encode_trap_areas(areas):
    """Inverse of _decode_trap_areas(). `areas` is a list of (x, z, radius)
    tuples or {'x':.., 'z':.., 'radius':..} dicts."""
    out = struct.pack('<I', len(areas))
    for a in areas:
        if isinstance(a, dict):
            x, z, radius = a['x'], a['z'], a['radius']
        else:
            x, z, radius = a
        out += struct.pack('<fff', x, z, radius)
    return out


def _encode_trap_targets(targets):
    """Inverse of _decode_trap_targets(). `targets` is a list of (x, z)
    tuples or {'x':.., 'z':..} dicts."""
    out = struct.pack('<I', len(targets))
    for t in targets:
        if isinstance(t, dict):
            x, z = t['x'], t['z']
        else:
            x, z = t
        out += struct.pack('<ff', x, z)
    return out


def _decode_payload(kind, payload, name=None):
    """Best-effort decode of a leaf field's payload based on its documented kind."""
    try:
        if kind == 'NULL':
            return None
        if kind == 'STRING':
            return payload.decode('cp1251', errors='replace')
        if kind == 'DWORD':
            return struct.unpack('<I', payload[:4])[0] if len(payload) >= 4 else payload
        if kind == 'BYTE':
            return payload[0] if payload else None
        if kind == 'FLOAT':
            return struct.unpack('<f', payload[:4])[0] if len(payload) >= 4 else payload
        if kind == 'PLOT':
            if len(payload) >= 12:
                return struct.unpack('<fff', payload[:12])
            return payload
        if kind == 'QUATERNION':
            if len(payload) >= 16:
                return struct.unpack('<ffff', payload[:16])
            return payload
        if kind == 'RECT':
            if len(payload) == 16:
                return struct.unpack('<ffff', payload)
            if len(payload) == 8:
                return struct.unpack('<iiii', payload) if len(payload) == 16 else struct.unpack('<hhhh', payload)
            return payload
        if kind == 'STR_S06':
            # ID_UNIT_STATS is the only known STR_S06 field; give it the
            # byte-exact decoder instead of the generic NUL-split fallback.
            return _decode_unit_stats(payload)
        if name == 'ID_MT_AREAS':
            return _decode_trap_areas(payload)
        if name == 'ID_MT_TARGETS':
            return _decode_trap_targets(payload)
        if kind in ('STR_SAR', 'STR_S01', 'STR_S02', 'STR_S08'):
            # Best-effort: try to split on NUL bytes into sub-strings.
            parts = payload.split(b'\x00')
            decoded = [p.decode('cp1251', errors='replace') for p in parts if p]
            return decoded if decoded else payload
        if kind in ('SCRIPT',):
            return payload.decode('cp1251', errors='replace')
        # SCRIPT_ENC, DIPLOMACY, BINARY, UNKNOWN: leave as raw bytes
        return payload
    except Exception:
        return payload


def parse_chunks(data, offset=0, end=None):
    """Parses a flat sequence of chunks from data[offset:end]. Returns a
    list of MobField (with .children populated recursively for RECs)."""
    if end is None:
        end = len(data)
    fields = []
    pos = offset
    while pos < end:
        if pos + 8 > end:
            # Trailing bytes too short to be a valid chunk header -- stop.
            break
        type_id, total_len = struct.unpack_from('<II', data, pos)
        if total_len < 8:
            # Corrupt/unexpected -- bail out of this level defensively.
            break
        payload_start = pos + 8
        payload_end = pos + total_len
        if payload_end > end:
            # Chunk claims to extend past its container -- bail out.
            break
        payload = data[payload_start:payload_end]

        kind, name, note = describe(type_id)
        field = MobField(type_id, kind, name, note, payload)
        if kind == 'REC':
            field.children = parse_chunks(payload, 0, len(payload))
        else:
            field.value = _decode_payload(kind, payload, name)
        fields.append(field)

        pos = payload_end
    return fields


def write_chunks(fields):
    """Inverse of parse_chunks(): serializes a list of MobField back into
    raw bytes. For REC fields, re-serializes .children; for leaf fields,
    writes back .payload verbatim (so a pure read-then-write round trip is
    byte-identical even for fields we don't semantically interpret)."""
    out = bytearray()
    for f in fields:
        if f.kind == 'REC':
            payload = write_chunks(f.children)
        else:
            payload = f.payload
        out += struct.pack('<II', f.type_id, 8 + len(payload))
        out += payload
    return bytes(out)



def find_all(fields, name):
    """Returns every MobField (at any depth) with the given name."""
    results = []
    for f in fields:
        if f.name == name:
            results.append(f)
        if f.children:
            results.extend(find_all(f.children, name))
    return results


def find_first(fields, name):
    for f in fields:
        if f.name == name:
            return f
        if f.children:
            r = find_first(f.children, name)
            if r is not None:
                return r
    return None


def _encode_by_kind(kind, value):
    if kind == 'STRING':
        return value.encode('cp1251')
    if kind == 'DWORD':
        return struct.pack('<I', value)
    if kind == 'BYTE':
        return bytes([value])
    if kind == 'FLOAT':
        return struct.pack('<f', value)
    if kind == 'PLOT':
        return struct.pack('<fff', *value)
    if kind == 'QUATERNION':
        return struct.pack('<ffff', *value)
    raise ValueError('no encoder for kind {0}'.format(kind))


def make_field(type_id, value=None, children=None):
    """Constructs a brand-new MobField for type_id (looked up via
    mob_types.describe), either as a REC with the given children list, or
    as a leaf field with `value` encoded according to its documented
    kind. Used to build chunks (guard points, action points, ...) that
    have no existing instance to clone from in a given template file."""
    kind, name, note = describe(type_id)
    field = MobField(type_id, kind, name, note, b'')
    if kind == 'REC':
        field.children = children if children is not None else []
    else:
        if value is not None:
            field.payload = _encode_by_kind(kind, value)
            field.value = value
    return field


def set_field(obj_field, name, new_value):
    """Finds a direct or nested child field by name within obj_field and
    overwrites its payload+value with new_value, re-encoded per its kind.
    Raises KeyError if the name isn't found anywhere under obj_field."""
    target = find_first([obj_field], name) if obj_field.name != name else obj_field
    if target is None:
        raise KeyError('field {0} not found under {1}'.format(name, obj_field.name))
    target.payload = _encode_by_kind(target.kind, new_value)
    target.value = new_value
    return target


def _set_multistring(obj_field, name, strings):
    """Overwrites an equipment / sound-file list (u32 count, then per entry
    u32 type, u32 text length + 8, text -- verified byte-exact on all of the
    game's 39765 unit lists and the sound lists; see unit_behavior)."""
    import unit_behavior
    target = find_first([obj_field], name) if obj_field.name != name else obj_field
    if target is None:
        raise KeyError('field {0} not found under {1}'.format(name, obj_field.name))
    strings = list(strings)
    target.payload = unit_behavior.encode_multi(unit_behavior.MULTI_TYPES[name], strings)
    target.value = strings


def _set_trap_areas(trap_field, areas):
    """Overwrites ID_MT_AREAS with `areas` (list of (x, z, radius) tuples
    or {'x':,'z':,'radius':} dicts). See _decode_trap_areas()/
    _encode_trap_areas() for the confirmed binary layout. Raises KeyError
    if ID_MT_AREAS isn't found under trap_field."""
    target = find_first([trap_field], 'ID_MT_AREAS')
    if target is None:
        raise KeyError('field ID_MT_AREAS not found under {0}'.format(trap_field.name))
    areas = list(areas)
    target.payload = _encode_trap_areas(areas)
    target.value = _decode_trap_areas(target.payload)
    return target


def _set_trap_targets(trap_field, targets):
    """Overwrites ID_MT_TARGETS with `targets` (list of (x, z) tuples or
    {'x':,'z':} dicts). See _decode_trap_targets()/_encode_trap_targets()
    for the confirmed binary layout. Raises KeyError if ID_MT_TARGETS
    isn't found under trap_field."""
    target = find_first([trap_field], 'ID_MT_TARGETS')
    if target is None:
        raise KeyError('field ID_MT_TARGETS not found under {0}'.format(trap_field.name))
    targets = list(targets)
    target.payload = _encode_trap_targets(targets)
    target.value = _decode_trap_targets(target.payload)
    return target


def clone_object(template_object_field):
    """Deep-copies an ID_OBJECT (or ID_UNIT, etc) MobField subtree so it
    can be edited independently and appended elsewhere without disturbing
    the original."""
    return copy.deepcopy(template_object_field)


def add_unit_object(section_field, template_object, unit_prototype, obj_name,
                     position, rotation=(1.0, 0.0, 0.0, 0.0),
                     complection=(0.5, 0.5, 0.5), primary_texture=None,
                     secondary_texture=None, comments='none'):
    """
    Clones `template_object` (an existing ID_UNIT MobField, taken from
    find_first(fields, 'ID_UNIT') or similar) and appends a modified copy
    into `section_field` (an ID_OBJECTSECTION MobField), representing a
    new unit placed on the zone.

    CONFIRMED AGAINST REAL ZONE FILES: a unit is its OWN top-level chunk
    directly under ID_OBJECTSECTION -- it carries the common "Object"
    fields (ID_NID, ID_OBJNAME, ID_OBJPOSITION, ID_OBJROTATION, ...)
    itself, as direct children alongside ID_UNIT_PROTOTYPE/ID_UNIT_LOGIC/
    etc. There is no separate wrapping ID_OBJECT container around it (an
    earlier version of this docstring wrongly described one -- the plain
    ID_OBJECT chunk type, 0x0000B001, is used only for static scenery
    props with no unit/lever/trap/torch behavior of their own).

    rotation default (1.0, 0.0, 0.0, 0.0) = identity quaternion in W,X,Y,Z
    order, confirmed against the VGG Mobs/Scripts Editor's own field
    documentation (Obj_RU.html) -- an earlier version of this function
    defaulted to (0,0,0,1), which was wrong.

    A fresh, collision-free ID_NID is assigned automatically (max existing
    NID in section_field, plus 1).

    Returns the new ID_UNIT MobField (already appended to section_field).
    """
    new_obj = clone_object(template_object)

    existing_nids = [f.value for f in find_all(section_field.children, 'ID_NID')]
    new_nid = (max(existing_nids) if existing_nids else 0) + 1

    set_field(new_obj, 'ID_NID', new_nid)
    set_field(new_obj, 'ID_OBJNAME', obj_name)
    set_field(new_obj, 'ID_OBJPOSITION', position)
    set_field(new_obj, 'ID_OBJROTATION', rotation)
    set_field(new_obj, 'ID_OBJCOMPLECTION', complection)
    set_field(new_obj, 'ID_OBJCOMMENTS', comments)

    unit_field = new_obj if new_obj.name == 'ID_UNIT' else find_first([new_obj], 'ID_UNIT')
    if unit_field is not None:
        set_field(unit_field, 'ID_UNIT_PROTOTYPE', unit_prototype)

    if primary_texture is not None:
        set_field(new_obj, 'ID_OBJPRIMTXTR', primary_texture)
    if secondary_texture is not None:
        set_field(new_obj, 'ID_OBJSECTXTR', secondary_texture)

    section_field.children.append(new_obj)
    return new_obj


def configure_unit_equipment(unit_field, armors=None, weapons=None, spells=None,
                              quick_items=None, quest_items=None):
    """
    Sets a unit's equipped-items MultiString fields (each one item/spell
    per line, same string syntax used by MapEd and the forum docs):
      armors       -- list of 'item_name.material[enchant]' strings.
      weapons      -- same format as armors.
      spells       -- list of 'prototype{rune;rune;...}' strings.
      quick_items  -- same format as armors (wands/scrolls).
      quest_items  -- list of quest-item names (one per line, no format
                      decoration).
    Only the fields given are changed. Returns unit_field.
    """
    if armors is not None:
        _set_multistring(unit_field, 'ID_UNIT_ARMORS', armors)
    if weapons is not None:
        _set_multistring(unit_field, 'ID_UNIT_WEAPONS', weapons)
    if spells is not None:
        _set_multistring(unit_field, 'ID_UNIT_SPELLS', spells)
    if quick_items is not None:
        _set_multistring(unit_field, 'ID_UNIT_QUICK_ITEMS', quick_items)
    if quest_items is not None:
        _set_multistring(unit_field, 'ID_UNIT_QUEST_ITEMS', quest_items)
    return unit_field


def add_object(section_field, template_object, obj_name, position,
                rotation=(1.0, 0.0, 0.0, 0.0), complection=(1.0, 1.0, 1.0),
                model_name=None, primary_texture=None, secondary_texture=None,
                player=None, comments='none'):
    """
    General-purpose counterpart to add_unit_object() for every OTHER
    object type that is its OWN top-level chunk directly under
    ID_OBJECTSECTION and carries the common Object fields (ID_NID,
    ID_OBJNAME, ID_OBJPOSITION, ...) itself -- static props (plain
    ID_OBJECT, 0x0000B001, with no special sub-field), Levers (ID_LEVER),
    Traps (ID_MAGIC_TRAP) and Torches (ID_TORCH). Confirmed against real
    zone files: none of these are wrapped in anything else. Units get
    their own helper (add_unit_object) because of the extra AI-logic
    substructure; Lights/Sounds/Particles get their own helpers below
    because their common fields use different names (ID_LIGHT_NAME
    instead of ID_OBJNAME, etc) rather than because of any wrapping.

    Clones template_object (the ID_OBJECT/ID_LEVER/ID_MAGIC_TRAP/ID_TORCH
    field itself), assigns a fresh collision-free ID_NID, repositions/
    renames/rescales it, and returns the new MobField (already appended
    to section_field, same type_id/name as template_object). For a lever/
    trap/torch, pass the returned field straight to
    configure_lever()/configure_trap()/configure_torch() to set behavior
    -- no need to reach into it first, it already IS the right node.

    model_name sets ID_OBJTEMPLATE (the model/resource filename from
    Figures.res, e.g. 'fence00') -- only pass this if changing which
    model the clone uses; leave it out to keep the template's own model.
    """
    new_obj = clone_object(template_object)

    existing_nids = [f.value for f in find_all(section_field.children, 'ID_NID')]
    new_nid = (max(existing_nids) if existing_nids else 0) + 1

    set_field(new_obj, 'ID_NID', new_nid)
    set_field(new_obj, 'ID_OBJNAME', obj_name)
    set_field(new_obj, 'ID_OBJPOSITION', position)
    set_field(new_obj, 'ID_OBJROTATION', rotation)
    set_field(new_obj, 'ID_OBJCOMPLECTION', complection)
    set_field(new_obj, 'ID_OBJCOMMENTS', comments)

    if model_name is not None:
        set_field(new_obj, 'ID_OBJTEMPLATE', model_name)
    if primary_texture is not None:
        set_field(new_obj, 'ID_OBJPRIMTXTR', primary_texture)
    if secondary_texture is not None:
        set_field(new_obj, 'ID_OBJSECTXTR', secondary_texture)
    if player is not None:
        set_field(new_obj, 'ID_OBJ_PLAYER', player)

    section_field.children.append(new_obj)
    return new_obj


def configure_lever(lever_field, cur_state=None, total_states=None,
                     cycled=None, door=None, calc_graph=None, science=None):
    """
    Sets behavior fields on an ID_LEVER field (the MobField returned by
    add_object() when cloning a lever template). Per the VGG Mobs/Scripts Editor's own
    field docs (Obj_RU.html, section "3. Rychagi (0xBBAC0000)"):
      cur_state     -- current state (0=off, 1=on, ...). Read it in
                       scripts with GetLeverState().
      total_states  -- how many distinct states this lever can have.
      cycled        -- 1=can be toggled repeatedly, 0=single-use.
      door          -- 1=this lever operates a door (the engine then
                       approaches it from the front/back faces defined
                       in Res/database.res/levers.ldb), 0=an ordinary
                       lever.
      calc_graph    -- 1=recalculate the AI pathing graph whenever this
                       lever is toggled. REQUIRED (=1) for doors and
                       anything else that blocks a path.
      science       -- (flags, quest_item_id, skill) -- requirements to
                       operate the lever, encoded as 3 raw uint32s. The
                       exact byte layout is less certain than the other
                       fields here (recorded as BINARY, not independently
                       confirmed field-by-field against real data), so
                       only pass this if you specifically need it.
    Only the fields given are changed. Returns lever_field.
    """
    if cur_state is not None:
        set_field(lever_field, 'ID_LEVER_CUR_STATE', cur_state)
    if total_states is not None:
        set_field(lever_field, 'ID_LEVER_TOTAL_STATE', total_states)
    if cycled is not None:
        set_field(lever_field, 'ID_LEVER_IS_CYCLED', cycled)
    if door is not None:
        set_field(lever_field, 'ID_LEVER_IS_DOOR', door)
    if calc_graph is not None:
        set_field(lever_field, 'ID_LEVER_RECALC_GRAPH', calc_graph)
    if science is not None:
        target = find_first([lever_field], 'ID_LEVER_SCIENCE_STATS_NEW')
        if target is not None:
            target.payload = struct.pack('<3I', *science)
            target.value = tuple(science)
    return lever_field


def configure_trap(trap_field, diplomacy=None, spell=None, cast_interval=None,
                    areas=None, targets=None):
    """
    Sets behavior fields on an ID_MAGIC_TRAP field (the MobField returned
    by add_object() when cloning a trap template).
      diplomacy      -- diplomacy group the trap attacks; -1 (0xFFFFFFFF)
                        = attacks everyone.
      spell          -- spell/effect string triggered, e.g.
                        'prototype{rune;rune;...}' (same syntax as a
                        unit's equipped spells).
      cast_interval  -- stored at ID_MT_CAST_INTERVAL (signature
                        0xBBAB0005), confirmed as a DWORD in every real
                        file this toolkit has round-tripped. NOTE: the
                        VGG editor's own docs describe that same
                        signature as a Byte 'Reloading' flag instead,
                        and separately list a trap 'CastOnce' field whose
                        given signature (0xBBAB0005... written as
                        0xBBAC0005 in that table) is actually the
                        Lever's CastOnce id -- almost certainly a
                        copy-paste slip in that documentation. Until real
                        trap samples settle which is right, 'Reloading'
                        and 'CastOnce' are intentionally NOT exposed here
                        to avoid writing a wrongly-sized or
                        wrongly-targeted payload; cast_interval keeps the
                        meaning this toolkit has actually verified.
      areas          -- the trap's trigger zone(s): a list of (x, z,
                        radius) tuples (or {'x':,'z':,'radius':} dicts).
                        A trap may have more than one circle (real
                        samples had 1 or 2); whoever enters ANY of them
                        triggers the trap. x/z are the same horizontal
                        plane as the trap's own ID_OBJPOSITION. CONFIRMED
                        byte-exact (DWORD count + count*(x,z,radius)
                        floats) against all 13 real ID_MAGIC_TRAP
                        instances in the shipped maps -- see
                        _decode_trap_areas()/_encode_trap_areas().
      targets        -- optional aim point(s) the trap's effect is
                        centered/cast on: a list of (x, z) tuples (or
                        {'x':,'z':} dicts), usually zero or one entry in
                        real samples. CONFIRMED byte-exact (DWORD count +
                        count*(x,z) floats) -- see
                        _decode_trap_targets()/_encode_trap_targets().
    Only the fields given are changed. Returns trap_field.
    """
    if diplomacy is not None:
        set_field(trap_field, 'ID_MT_DIPLOMACY', diplomacy)
    if spell is not None:
        set_field(trap_field, 'ID_MT_SPELL', spell)
    if cast_interval is not None:
        set_field(trap_field, 'ID_MT_CAST_INTERVAL', cast_interval)
    if areas is not None:
        _set_trap_areas(trap_field, areas)
    if targets is not None:
        _set_trap_targets(trap_field, targets)
    return trap_field


def configure_torch(torch_field, power=None, light_point=None, sound=None):
    """
    Sets behavior fields on an ID_TORCH field (the MobField returned by
    add_object() when cloning a torch template).
      power        -- light intensity (float); positive=light,
                      negative=darkness.
      light_point  -- (x, y, z) offset of the light-emission point from
                      the object's own position.
      sound        -- path to a looping sound file (e.g.
                      'nature\\fire\\small.wav'); '' = no sound.
    Only the fields given are changed. Returns torch_field.
    """
    if power is not None:
        set_field(torch_field, 'ID_TORCH_STRENGHT', power)
    if light_point is not None:
        set_field(torch_field, 'ID_TORCH_PTLINK', light_point)
    if sound is not None:
        set_field(torch_field, 'ID_TORCH_SOUND', sound)
    return torch_field


def add_light_object(section_field, template_light, name, position, comments='none'):
    """
    Clones template_light (an ID_LIGHT MobField, e.g. from
    find_first(fields, 'ID_LIGHT')) and appends a repositioned/renamed
    copy to section_field. Lights are pure light sources with no physical
    model, and unlike units/levers/traps/torches/static props they are
    NOT wrapped in an ID_OBJECT -- they're their own top-level chunk type
    with their own ID/position/name/comments fields. Use configure_light()
    afterward to set color/radius/shadow. Returns the new ID_LIGHT field
    (already appended).
    """
    new_light = clone_object(template_light)
    existing_ids = [f.value for f in find_all(section_field.children, 'ID_LIGHT_ID')]
    new_id = (max(existing_ids) if existing_ids else 0) + 1

    set_field(new_light, 'ID_LIGHT_ID', new_id)
    set_field(new_light, 'ID_LIGHT_NAME', name)
    set_field(new_light, 'ID_LIGHT_POSITION', position)
    set_field(new_light, 'ID_LIGHT_COMMENTS', comments)

    section_field.children.append(new_light)
    return new_light


def configure_light(light_field, color=None, radius=None, shadow=None):
    """
    Sets behavior fields on an ID_LIGHT field.
      color   -- (R, G, B) each 0.0-1.0. Example presets from the VGG
                 docs: warm firelight (1.0, 0.6, 0.2), cold moonlight
                 (0.5, 0.6, 1.0), green poison (0.2, 1.0, 0.2).
      radius  -- light radius (float); positive=light, negative=darkness.
      shadow  -- 1=casts shadows, 0=no shadows.
    Only the fields given are changed. Returns light_field.
    """
    if color is not None:
        set_field(light_field, 'ID_LIGHT_COLOR', color)
    if radius is not None:
        set_field(light_field, 'ID_LIGHT_RANGE', radius)
    if shadow is not None:
        set_field(light_field, 'ID_LIGHT_SHADOW', shadow)
    return light_field


def add_sound_object(section_field, template_sound, name, position, comments='none'):
    """
    Clones template_sound (an ID_SOUND MobField) and appends a
    repositioned/renamed copy. Like Lights, Sounds are their own
    top-level chunk type, not wrapped in an ID_OBJECT. Use
    configure_sound() afterward to set file(s)/radii/timing/flags.
    Returns the new ID_SOUND field (already appended).
    """
    new_sound = clone_object(template_sound)
    existing_ids = [f.value for f in find_all(section_field.children, 'ID_SOUND_ID')]
    new_id = (max(existing_ids) if existing_ids else 0) + 1

    set_field(new_sound, 'ID_SOUND_ID', new_id)
    set_field(new_sound, 'ID_SOUND_NAME', name)
    set_field(new_sound, 'ID_SOUND_POSITION', position)
    set_field(new_sound, 'ID_SOUND_COMMENTS', comments)

    section_field.children.append(new_sound)
    return new_sound


def configure_sound(sound_field, filenames=None, radius1=None, radius2=None,
                     min_delay=None, max_delay=None, ambient=None, music=None):
    """
    Sets behavior fields on an ID_SOUND field.
      filenames  -- list of sound file paths (one or more -- several
                    files means the game picks one to play each time).
      radius1    -- inner radius (float), full volume within it.
      radius2    -- outer radius (float), volume fades to zero by here.
      min_delay  -- minimum delay between plays, in game ticks (15/sec).
      max_delay  -- maximum delay between plays, in game ticks.
      ambient    -- 1=background/ambient sound, 0=triggered sound.
      music      -- 1=music track, 0=sound effect.
    Only the fields given are changed. Returns sound_field.
    """
    if filenames is not None:
        _set_multistring(sound_field, 'ID_SOUND_RESNAME', filenames)
    if radius1 is not None:
        set_field(sound_field, 'ID_SOUND_RANGE', radius1)
    if radius2 is not None:
        set_field(sound_field, 'ID_SOUND_RANGE2', radius2)
    if min_delay is not None:
        set_field(sound_field, 'ID_SOUND_MIN', min_delay)
    if max_delay is not None:
        set_field(sound_field, 'ID_SOUND_MAX', max_delay)
    if ambient is not None:
        set_field(sound_field, 'ID_SOUND_AMBIENT', ambient)
    if music is not None:
        set_field(sound_field, 'ID_SOUND_IS_MUSIC', music)
    return sound_field


def add_particle_object(section_field, template_particle, name, position, comments='none'):
    """
    Clones template_particle (an ID_PARTICL MobField) and appends a
    repositioned/renamed copy. Particles are their own top-level chunk
    type, not wrapped in an ID_OBJECT. Use configure_particle()
    afterward to set type/scale. Returns the new ID_PARTICL field
    (already appended).
    """
    new_particle = clone_object(template_particle)
    existing_ids = [f.value for f in find_all(section_field.children, 'ID_PARTICL_ID')]
    new_id = (max(existing_ids) if existing_ids else 0) + 1

    set_field(new_particle, 'ID_PARTICL_ID', new_id)
    set_field(new_particle, 'ID_PARTICL_NAME', name)
    set_field(new_particle, 'ID_PARTICL_POSITION', position)
    set_field(new_particle, 'ID_PARTICL_COMMENTS', comments)

    section_field.children.append(new_particle)
    return new_particle


def configure_particle(particle_field, type_code=None, scale=None):
    """
    Sets behavior fields on an ID_PARTICL field.
      type_code  -- particle-effect type code. Known effect names from
                    the VGG docs (exact numeric codes not yet confirmed):
                    transform, portalstar, portal, mushroom, nuke,
                    geyser, poisonfog, smoke, fire, lightningblast,
                    fireblast, campfire, fireball, firearrow, teleport.
      scale      -- emitter scale factor (float).
    Only the fields given are changed. Returns particle_field.
    """
    if type_code is not None:
        set_field(particle_field, 'ID_PARTICL_TYPE', type_code)
    if scale is not None:
        set_field(particle_field, 'ID_PARTICL_SCALE', scale)
    return particle_field


def get_logic_slots(unit_field):
    """Returns the list of ID_UNIT_LOGIC MobFields that are DIRECT
    children of unit_field (an ID_UNIT field, e.g. find_first([new_obj],
    'ID_UNIT')). A unit has up to 5 logic slots; this deliberately does
    NOT search recursively, so it can't accidentally return a different
    unit's slots if unit_field is nested under something larger."""
    return [f for f in (unit_field.children or []) if f.name == 'ID_UNIT_LOGIC']


def configure_unit_logic(logic_field, used=None, model=None, radius=None,
                          point=None, wait=None, alarm_cond=None,
                          call_for_help=None, cyclic=None, aggr_mode=None,
                          active=None, alarm_numb=None):
    """
    Sets AI-behavior fields on a single ID_UNIT_LOGIC slot (one of up to 5
    per unit -- obtain one with get_logic_slots(unit_field)[slot_index]).
    Every parameter is optional; only the ones given are changed, every
    other field already present in the slot is left exactly as it was
    in the template.

    Field meanings (per the VGG Mobs/Scripts Editor's own documentation,
    Obj_RU.html, section "9. Logiki yunitov (0xBBBC0000)"):
      used          -- 1 = this logic slot is active/in use, 0 = unused.
      model         -- AI behavior code: 0=point (stands still, faces one
                       direction), 1=guard (patrols a circle around
                       `point`, turning to face random spots), 2=patrol
                       (follows guard points in order), 3=sentry (stands
                       still, turns to look at random spots), 4=player
                       (control handed to the player/script module),
                       5=alarm_guard (like guard, but moves to the alarm
                       location when one is raised).
      radius        -- guard/sentry radius (float) around `point`.
      point         -- (x, y, z) center coordinates for guard/sentry.
      wait          -- time to wait at each guard point, in game ticks.
      alarm_cond    -- alarm-trigger condition: 0=on seeing an enemy,
                       1=when attacked, 2=when suspicion was raised.
      call_for_help -- radius (float) within which allied units are
                       called to help.
      cyclic        -- 1=last patrol point loops back to the first,
                       0=patrol reverses direction at the last point.
      aggr_mode     -- 0=always aggressive, 1=revenge only (attacks only
                       if attacked first), 2=afraid of enemies,
                       3=afraid of enemies and of the player.
      active        -- 1=always active, 0=active only while within
                       ~50m of the player's current party.
      alarm_numb    -- which alarm-variable number this slot reacts to.

    Returns logic_field (same object, mutated in place).
    """
    if used is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_USE', used)
    if model is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_MODEL', model)
    if radius is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_GUARD_R', radius)
    if point is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_GUARD_PT', point)
    if wait is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_WAIT', wait)
    if alarm_cond is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_ALARM_CONDITION', alarm_cond)
    if call_for_help is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_HELP', call_for_help)
    if cyclic is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_CYCLIC', cyclic)
    if aggr_mode is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_AGRESSION_MODE', aggr_mode)
    if active is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_ALWAYS_ACTIVE', active)
    if alarm_numb is not None:
        set_field(logic_field, 'ID_UNIT_LOGIC_NALARM', alarm_numb)
    return logic_field


def set_guard_points(logic_field, points, actions_per_point=None):
    """
    Replaces every ID_GUARD_PT child of logic_field (one AI logic slot)
    with a fresh set built from `points` -- a list of (x, y, z) tuples,
    in patrol/guard order. Used for model=1 (guard), 2 (patrol) and
    5 (alarm_guard) behavior, whose waypoints live here rather than in
    `point` (which is used by guard/sentry as a single center instead).

    actions_per_point, if given, must be the same length as `points`.
    Each element is a list of action tuples:
        (look_point_xyz, wait_ticks, turn_speed, flags)
    added as ID_ACTION_PT children under that guard point -- what the
    unit does once it arrives there (see VGG docs, "Guard Point Actions
    (0xBBBE0000)"): look_point_xyz is an (x, y, z) the unit faces,
    wait_ticks is how long to hold the action (15 ticks = 1 second),
    turn_speed is the turn/move speed, and flags is a bitmask (0=normal,
    1=rest at this point; the rest are documented as little-used).
    Pass None (or an empty list) for a point that has no actions.

    Every other field already in logic_field (Used, Model, Radius, ...)
    is left untouched. Returns logic_field.
    """
    logic_field.children = [f for f in logic_field.children if f.name != 'ID_GUARD_PT']

    for i, pos in enumerate(points):
        gp = make_field(0xBBBD0000, children=[])
        gp.children.append(make_field(0xBBBD0001, value=tuple(pos)))

        actions = None
        if actions_per_point and i < len(actions_per_point):
            actions = actions_per_point[i]
        for look_pt, wait_ticks, turn_speed, flags in (actions or []):
            ap = make_field(0xBBBE0000, children=[])
            ap.children.append(make_field(0xBBBE0001, value=tuple(look_pt)))
            ap.children.append(make_field(0xBBBE0002, value=wait_ticks))
            ap.children.append(make_field(0xBBBE0003, value=turn_speed))
            ap.children.append(make_field(0xBBBE0004, value=flags))
            gp.children.append(ap)

        logic_field.children.append(gp)

    return logic_field


def parse_mob_file(path):
    data = open(path, 'rb').read()
    return parse_chunks(data), data


def print_tree(fields, indent=0):
    for f in fields:
        pad = '  ' * indent
        if f.kind == 'REC':
            print('{0}{1} [{2:#010x}] REC'.format(pad, f.name, f.type_id))
            print_tree(f.children, indent + 1)
        elif f.kind == 'UNKNOWN':
            print('{0}{1} [{2:#010x}] UNKNOWN len={3}'.format(pad, f.name, f.type_id, len(f.payload)))
        else:
            val = f.value
            if isinstance(val, (bytes, bytearray)) and len(val) > 24:
                val = val[:24] + b'...(%d bytes)' % len(val)
            print('{0}{1} [{2:#010x}] {3} = {4!r}'.format(pad, f.name, f.type_id, f.kind, val))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print('Usage: python mob_parser.py somefile.mob')
        sys.exit(1)
    fields, data = parse_mob_file(sys.argv[1])
    print('File size: {0} bytes'.format(len(data)))
    print_tree(fields)
