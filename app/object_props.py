"""
Properties of levers, torches, magic traps and the common fields of any
object (name, diplomacy group, "used in scripts", quest info, comment).

Layouts verified on the game's own data (408 levers, 133 torches, 13 traps):
  trap areas   u32 count, then (x, y, radius) float32 triples (y = world y; the
               parser's 'z' key is the second ground coordinate)
  trap targets u32 count, then (x, y) float32 pairs
Both re-encode byte-for-byte on every trap in the game.
"""
import struct

import mob_parser

COMMON = {'name': 'ID_OBJNAME', 'player': 'ID_OBJ_PLAYER', 'in_script': 'ID_OBJ_USE_IN_SCRIPT',
          'quest_info': 'ID_OBJ_QUEST_INFO', 'comments': 'ID_OBJCOMMENTS'}
LEVER = {'cur_state': 'ID_LEVER_CUR_STATE', 'total_state': 'ID_LEVER_TOTAL_STATE',
         'cycled': 'ID_LEVER_IS_CYCLED', 'door': 'ID_LEVER_IS_DOOR', 'recalc_graph': 'ID_LEVER_RECALC_GRAPH'}
TORCH = {'strength': 'ID_TORCH_STRENGHT', 'link': 'ID_TORCH_PTLINK', 'sound': 'ID_TORCH_SOUND'}
TRAP = {'diplomacy': 'ID_MT_DIPLOMACY', 'spell': 'ID_MT_SPELL', 'interval': 'ID_MT_CAST_INTERVAL',
        'once': 'ID_LEVER_CAST_ONCE'}
NO_GROUP = 0xFFFFFFFF          # diplomacy "attacks everyone"


def decode_areas(payload):
    (n,) = struct.unpack_from('<I', payload, 0)
    return [struct.unpack_from('<3f', payload, 4 + 12 * i) for i in range(n)]


def encode_areas(areas):
    return struct.pack('<I', len(areas)) + b''.join(struct.pack('<3f', *map(float, a)) for a in areas)


def decode_targets(payload):
    (n,) = struct.unpack_from('<I', payload, 0)
    return [struct.unpack_from('<2f', payload, 4 + 8 * i) for i in range(n)]


def encode_targets(ts):
    return struct.pack('<I', len(ts)) + b''.join(struct.pack('<2f', *map(float, t)) for t in ts)


def _get(rec, name):
    return mob_parser.find_first(rec.children, name).value


def read(rec, kind):
    d = {k: _get(rec, f) for k, f in COMMON.items()}
    if kind == 'lever':
        d.update({k: _get(rec, f) for k, f in LEVER.items()})
    elif kind == 'torch':
        d.update({k: _get(rec, f) for k, f in TORCH.items()})
    elif kind == 'trap':
        d.update({k: _get(rec, f) for k, f in TRAP.items()})
        d['areas'] = decode_areas(mob_parser.find_first(rec.children, 'ID_MT_AREAS').payload)
        d['targets'] = decode_targets(mob_parser.find_first(rec.children, 'ID_MT_TARGETS').payload)
    return d


def _raw(rec, name, payload):
    f = mob_parser.find_first(rec.children, name)
    f.payload = payload
    f.value = mob_parser._decode_payload(f.kind, payload, f.name)


def write(rec, kind, **v):
    """Writes the given keys (see read()); validates first, so nothing changes on error."""
    if 'name' in v and not v['name'].strip():
        raise ValueError('имя не может быть пустым')
    if 'player' in v and not 0 <= v['player'] <= 255:
        raise ValueError('группа дипломатии 0..255')
    if kind == 'lever':
        tot = v.get('total_state', _get(rec, 'ID_LEVER_TOTAL_STATE'))
        cur = v.get('cur_state', _get(rec, 'ID_LEVER_CUR_STATE'))
        if not 1 <= tot <= 255 or not 0 <= cur < tot:
            raise ValueError('состояний от 1 до 255, текущее — от 0 до (число состояний − 1)')
    if kind == 'trap':
        if 'interval' in v and v['interval'] < 1:
            raise ValueError('интервал заклинания — не меньше 1 тика')
        if 'spell' in v and not v['spell'].strip():
            raise ValueError('нужно заклинание, например lightning{e2;e2}')
        if 'areas' in v and (not v['areas'] or any(a[2] <= 0 for a in v['areas'])):
            raise ValueError('нужна хотя бы одна зона с положительным радиусом')
    fields = dict(COMMON)
    if kind == 'lever':
        fields.update(LEVER)
    elif kind == 'torch':
        fields.update(TORCH)
    elif kind == 'trap':
        fields.update(TRAP)
    for k, val in v.items():
        if k == 'areas':
            _raw(rec, 'ID_MT_AREAS', encode_areas(val))
        elif k == 'targets':
            _raw(rec, 'ID_MT_TARGETS', encode_targets(val))
        else:
            mob_parser.set_field(rec, fields[k], tuple(val) if k == 'link' else val)
