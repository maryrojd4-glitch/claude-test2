"""Кисть плиток: тип по таблице (текстура*64+индекс), покраска, сохранение и чтение."""
import os, pytest
from conftest import GAME


def _zone(name):
    p = os.path.join(GAME, 'Maps', name + '.mpr')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    import mpr_parser
    return mpr_parser.parse(p)


def test_type_lookup_blocks_of_64():
    import terrain_edit
    m = _zone('zone10')
    assert terrain_edit.tile_type(m, 0, 5) == 13   # Lava
    assert terrain_edit.tile_type(m, 0, 0) == 0
    z1 = _zone('zone1')
    assert terrain_edit.tile_type(z1, 0, 8) == 14  # Swamp


def test_paint_tiles_roundtrip(tmp_path):
    import terrain_edit, mpr_writer, mpr_parser
    m = _zone('zone1')
    touched = terrain_edit.paint_tiles(m, 40.0, 40.0, 5.0, 0, 8, 1)
    assert touched
    n = sum(1 for s in m.sectors.values() for r in s.land_tiles for t in r
            if (t.texture, t.index, t.rotation) == (0, 8, 1))
    assert n >= 12
    out = tmp_path / 'z.mpr'
    mpr_writer.write(m, str(out))
    m2 = mpr_parser.parse(str(out))
    n2 = sum(1 for s in m2.sectors.values() for r in s.land_tiles for t in r
             if (t.texture, t.index, t.rotation) == (0, 8, 1))
    assert n2 == n
