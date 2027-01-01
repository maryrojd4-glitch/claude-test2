import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import briefing_zone
import globe_region
import zone_world

SEP = zone_world.SEPARATOR
MAP = '\r\n'.join(['#zone gz4g gipat game', '#exit 1', 'gz4g_gz6g 1', '', SEP, ''])
SPEC = {'name': 'zone22', 'size': [12, 10], 'world': {'id': 'gz22g', 'title': 'x', 'position': [0, 0, 0], 'exits': [
    {'edge': 'gz4g_gz22g', 'position': [1, 1, 1], 'to': 'gz4g', 'to_exit': 7,
     'deploy': [1, 2, 3, 4], 'remove': [5, 6, 7, 8]}, {'none': True}]}}
RECTS = [([0, 0, 1, 1], [2, 2, 3, 3]), (None, [6, 6, 7, 7])]


def _words(text, zone):
    return [l.strip() for l in briefing_zone.split_zone_block(text, zone)[2]
            if l.strip() and not l.startswith('##')]


def test_west_to_far_mountains_east_nowhere():
    t = zone_world.build_map_txt(MAP, SPEC, RECTS)
    road = _words(t, 'gz4g_gz22g')
    assert road[road.index('#exit 1') + 1] == 'gz22g 1'
    assert road[road.index('#exit 2') + 1] == 'gz4g 7'
    z = _words(t, 'gz22g')
    assert z[z.index('#exit 1') + 1] == 'gz4g_gz22g 1'
    east = z[z.index('#exit 2'):]
    assert east[1] == 'none 0' and '#remove' not in east
    g4 = _words(t, 'gz4g')
    assert g4[g4.index('#exit 7') + 1] == 'gz4g_gz22g 2'
    assert '\n' not in t.replace('\r\n', '')


def test_second_run_is_refused():
    t = zone_world.build_map_txt(MAP, SPEC, RECTS)
    try:
        zone_world.build_map_txt(t, SPEC, RECTS)
    except zone_world.WorldError:
        return
    raise AssertionError('повторная запись не отклонена')


def test_next_zone_opens_the_dead_end():
    t = zone_world.build_map_txt(MAP, SPEC, RECTS)
    nxt = {'name': 'zone23', 'size': [12, 10], 'world': {'id': 'gz23g', 'title': 'y', 'position': [0, 0, 0], 'exits': [
        {'edge': 'gz22g_gz23g', 'position': [1, 1, 1], 'to': 'gz22g', 'to_exit': 2,
         'deploy': [1, 2, 3, 4], 'remove': [5, 6, 7, 8]}]}}
    t = zone_world.build_map_txt(t, nxt, [([0, 0, 1, 1], [2, 2, 3, 3])])
    z = _words(t, 'gz22g')
    east = z[z.index('#exit 2'):]
    assert east[1] == 'gz22g_gz23g 2' and '#remove' in east and z.count('#exit 2') == 1
    assert z[z.index('#exit 1') + 1] == 'gz4g_gz22g 1'


def test_link_entry():
    lnk = struct.pack('<I', 1) + struct.pack('<I', 5) + b'down\0' + struct.pack('<I', 0)
    out = globe_region.add_link(lnk, '11', 'down')
    assert struct.unpack_from('<I', out)[0] == 2
    assert out.endswith(b'11\0' + struct.pack('<I', 5) + b'down\0')


def test_region_follows_outline():
    square = [((0, 0, 1), (1, 0, 1), (0, 1, 1)), ((1, 0, 1), (1, 1, 1), (0, 1, 1))]
    tris = globe_region.subdivide([(list(t), [(0, 0)] * 3) for t in square])
    pos, _uv, faces = globe_region.cut(tris, [(0, 0), (0.5, 0), (0.5, 1), (0, 1)], 0.5)
    assert faces and max(v[0] for v in pos) <= 0.75 and pos[0][2] == 1.5
