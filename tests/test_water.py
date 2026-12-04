import io, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import pytest
import mpr_parser as P, mpr_writer as W, terrain_edit as T

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


@pytest.mark.skipif(not os.path.isfile(GAME + '/Maps/zone1.mpr'), reason='нет данных игры')
def test_water_add_remove_roundtrip():
    m = P.parse(GAME + '/Maps/zone1.mpr')
    mats = T.water_materials(m); assert mats
    # сухое место: сектор без воды
    dry = next(k for k, s in m.sectors.items() if not s.has_water)
    cx, cy = dry[0] * 32 + 16, dry[1] * 32 + 16
    t = T.add_water(m, cx, cy, 5, 3.0, mats[0][0])
    assert dry in t and m.sectors[dry].has_water
    s = m.sectors[dry]; n = sum(1 for r in s.water_material for v in r if v >= 0); assert n >= 12
    z = round(3.0 * 65535 / m.max_z)
    assert s.water_vertices[16][16].z == z
    out = tempfile.mktemp(suffix='.mpr'); W.write(m, out)
    m2 = P.parse(out)
    assert m2.sectors[dry].has_water and sum(1 for r in m2.sectors[dry].water_material for v in r if v >= 0) == n
    T.remove_water(m2, cx, cy, 5)
    assert not m2.sectors[dry].has_water
    W.write(m2, out); P.parse(out)
    with pytest.raises(ValueError):
        T.add_water(m, cx, cy, 5, 3.0, 3 if mats[0][0] != 3 else 99)
