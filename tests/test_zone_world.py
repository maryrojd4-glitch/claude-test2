import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import briefing_zone
import globe_region
import zone_world

SEP = zone_world.SEPARATOR
MAP = '\r\n'.join(['#zone gz4g gipat game', '#exit 1', 'gz4g_gz6g 1', '', SEP, ''])
SPEC = {'name': 'gorge1', 'size': [12, 10], 'world': {'title': 'x', 'position': [0, 0, 0], 'exits': [
    {'edge': 'gorge1_gz4g', 'position': [1, 1, 1], 'to': 'gz4g', 'to_exit': 7,
     'deploy': [1, 2, 3, 4], 'remove': [5, 6, 7, 8]}, {'none': True}]}}
RECTS = [([0, 0, 1, 1], [2, 2, 3, 3]), (None, [6, 6, 7, 7])]


def _words(text, zone):
    return [l.strip() for l in briefing_zone.split_zone_block(text, zone)[2]
            if l.strip() and not l.startswith('##')]


def test_west_to_far_mountains_east_nowhere():
    t = zone_world.build_map_txt(MAP, SPEC, RECTS)
    road = _words(t, 'gorge1_gz4g')
    assert road[road.index('#exit 1') + 1] == 'gorge1 1'
    assert road[road.index('#exit 2') + 1] == 'gz4g 7'
    z = _words(t, 'gorge1')
    assert z[z.index('#exit 1') + 1] == 'gorge1_gz4g 1'
    east = z[z.index('#exit 2'):]
    assert east[1] == 'none 0' and '#remove' not in east
    g4 = _words(t, 'gz4g')
    assert g4[g4.index('#exit 7') + 1] == 'gorge1_gz4g 2'
    assert '\n' not in t.replace('\r\n', '')


def test_second_run_is_refused():
    t = zone_world.build_map_txt(MAP, SPEC, RECTS)
    try:
        zone_world.build_map_txt(t, SPEC, RECTS)
    except zone_world.WorldError:
        return
    raise AssertionError('повторная запись не отклонена')


def test_link_entry():
    lnk = struct.pack('<I', 1) + struct.pack('<I', 5) + b'down\0' + struct.pack('<I', 0)
    out = globe_region.add_link(lnk, '11', 'down')
    assert struct.unpack_from('<I', out)[0] == 2
    assert out.endswith(b'11\0' + struct.pack('<I', 5) + b'down\0')
