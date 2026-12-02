"""
Behaviour of a unit (ID_UNIT record): the 5 AI logic slots with their patrol /
guard points, the equipment lists, diplomacy group and script flags.

Facts verified against the game's own 3680 units (all 99 .mob files):
  * every unit has exactly 5 ID_UNIT_LOGIC slots, each with the same 11 fields;
    patrol points (ID_GUARD_PT) follow them, ABSOLUTE world height (median
    difference to the ground 0.0).
  * equipment lists (armors, weapons, spells, quest items) share one layout:
    u32 count, then per entry  u32 type, u32 (text length + 8), text (cp1251).
    All 39765 such fields in the game re-encode byte-for-byte.
    entry type: armors 0xBBBB0009, weapons 0xBBBB0008, spells 0xBBBB0007,
    quest items 0xBBBB0005; sound files 0x0000CC0A.
"""
import struct

import mob_parser

MULTI_TYPES = {
    'ID_UNIT_ARMORS': 0xBBBB0009,
    'ID_UNIT_WEAPONS': 0xBBBB0008,
    'ID_UNIT_SPELLS': 0xBBBB0007,
    'ID_UNIT_QUEST_ITEMS': 0xBBBB0005,
    'ID_SOUND_RESNAME': 0x0000CC0A,
}
EQUIPMENT_FIELDS = [('ID_UNIT_ARMORS', 'Броня (имя.материал)'), ('ID_UNIT_WEAPONS', 'Оружие (имя.материал)'),
                    ('ID_UNIT_SPELLS', 'Заклинания (имя{руны})'), ('ID_UNIT_QUEST_ITEMS', 'Квестовые предметы')]

MODEL_NAMES = {0: 'стоит на месте', 1: 'охрана (круг)', 2: 'патруль по точкам', 3: 'часовой',
               4: 'управляется игроком/скриптом', 5: 'охрана с тревогой'}
AGGR_NAMES = {0: 'всегда атакует', 1: 'только месть', 2: 'боится врагов', 3: 'боится всех'}
ALARM_NAMES = {0: 'увидел врага', 1: 'атакован', 2: 'подозрение'}

# slot field -> (record field name, python type)
SLOT_FIELDS = {
    'used': ('ID_UNIT_LOGIC_USE', int), 'model': ('ID_UNIT_LOGIC_MODEL', int),
    'radius': ('ID_UNIT_LOGIC_GUARD_R', float), 'point': ('ID_UNIT_LOGIC_GUARD_PT', tuple),
    'wait': ('ID_UNIT_LOGIC_WAIT', float), 'alarm_cond': ('ID_UNIT_LOGIC_ALARM_CONDITION', int),
    'help': ('ID_UNIT_LOGIC_HELP', float), 'cyclic': ('ID_UNIT_LOGIC_CYCLIC', int),
    'aggr': ('ID_UNIT_LOGIC_AGRESSION_MODE', int), 'active': ('ID_UNIT_LOGIC_ALWAYS_ACTIVE', int),
    'nalarm': ('ID_UNIT_LOGIC_NALARM', int),
}


# ---- equipment lists ---------------------------------------------------------

def decode_multi(payload):
    """-> [(entry_type, text)]"""
    (n,) = struct.unpack_from('<I', payload, 0)
    pos, out = 4, []
    for _ in range(n):
        t, ln = struct.unpack_from('<II', payload, pos)
        out.append((t, payload[pos + 8:pos + ln].decode('cp1251')))
        pos += ln
    return out


def encode_multi(entry_type, items):
    out = struct.pack('<I', len(items))
    for s in items:
        b = s.encode('cp1251')
        out += struct.pack('<II', entry_type, len(b) + 8) + b
    return out


def get_items(rec, name):
    f = mob_parser.find_first(rec.children, name)
    return [s for _t, s in decode_multi(f.payload)] if f is not None else []


def set_items(rec, name, items):
    items = [s.strip() for s in items if s.strip()]
    f = mob_parser.find_first(rec.children, name)
    if f is None:
        raise KeyError(name)
    f.payload = encode_multi(MULTI_TYPES[name], items)
    f.value = items


# ---- logic slots ---------------------------------------------------------------

def slots(unit):
    return mob_parser.get_logic_slots(unit)


def read_slot(slot):
    d = {}
    for key, (fname, _t) in SLOT_FIELDS.items():
        f = mob_parser.find_first(slot.children, fname)
        d[key] = f.value if f is not None else None
    d['points'] = [tuple(mob_parser.find_first(g.children, 'ID_GUARD_PT_POSITION').value)
                   for g in slot.children if g.name == 'ID_GUARD_PT']
    return d


def write_slot(slot, **vals):
    """Sets the given slot fields (keys of SLOT_FIELDS) and, if `points` is given,
    the patrol points. Raises ValueError on an out-of-range value."""
    if 'model' in vals and vals['model'] not in MODEL_NAMES:
        raise ValueError('режим поведения 0..5')
    if 'aggr' in vals and vals['aggr'] not in AGGR_NAMES:
        raise ValueError('агрессивность 0..3')
    if 'alarm_cond' in vals and vals['alarm_cond'] not in ALARM_NAMES:
        raise ValueError('условие тревоги 0..2')
    for k in ('radius', 'help'):
        if k in vals and vals[k] < 0:
            raise ValueError('%s не может быть отрицательным' % k)
    for k in ('used', 'cyclic', 'active'):
        if k in vals and vals[k] not in (0, 1):
            raise ValueError('%s: 0 или 1' % k)
    for k in ('nalarm',):
        if k in vals and not 0 <= vals[k] <= 255:
            raise ValueError('номер тревоги 0..255')
    for key, v in vals.items():
        if key == 'points':
            continue
        fname = SLOT_FIELDS[key][0]
        mob_parser.set_field(slot, fname, tuple(float(x) for x in v) if key == 'point' else v)
    if 'points' in vals:
        set_points(slot, vals['points'])


def set_points(slot, points):
    """Replaces the slot's patrol points keeping each existing point's own
    actions (what the unit does on arrival) when the point keeps its index."""
    old = [g for g in slot.children if g.name == 'ID_GUARD_PT']
    new = []
    for i, p in enumerate(points):
        p = tuple(float(x) for x in p)
        if i < len(old):
            mob_parser.set_field(old[i], 'ID_GUARD_PT_POSITION', p)
            new.append(old[i])
        else:
            g = mob_parser.make_field(0xBBBD0000, children=[])
            g.children.append(mob_parser.make_field(0xBBBD0001, value=p))
            new.append(g)
    slot.children = [c for c in slot.children if c.name != 'ID_GUARD_PT'] + new


# ---- unit-level -------------------------------------------------------------------

UNIT_FIELDS = {'player': 'ID_OBJ_PLAYER', 'in_script': 'ID_OBJ_USE_IN_SCRIPT',
               'comments': 'ID_OBJCOMMENTS', 'quest_info': 'ID_OBJ_QUEST_INFO'}


def read_unit(unit):
    d = {k: mob_parser.find_first(unit.children, f).value for k, f in UNIT_FIELDS.items()}
    d['equipment'] = {n: get_items(unit, n) for n, _l in EQUIPMENT_FIELDS}
    d['slots'] = [read_slot(s) for s in slots(unit)]
    return d


def write_unit(unit, player=None, in_script=None, comments=None, quest_info=None, equipment=None):
    if player is not None:
        if not 0 <= player <= 255:
            raise ValueError('группа дипломатии 0..255')
        mob_parser.set_field(unit, 'ID_OBJ_PLAYER', player)
    if in_script is not None:
        mob_parser.set_field(unit, 'ID_OBJ_USE_IN_SCRIPT', 1 if in_script else 0)
    if comments is not None:
        mob_parser.set_field(unit, 'ID_OBJCOMMENTS', comments)
    if quest_info is not None:
        mob_parser.set_field(unit, 'ID_OBJ_QUEST_INFO', quest_info)
    for name, items in (equipment or {}).items():
        set_items(unit, name, items)
