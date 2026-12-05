"""Перенос текстуры земли между зонами (на копии textures.res)."""
import os, shutil, pytest
from conftest import GAME


def _setup(tmp_path):
    for f in ('Maps/zone10.mpr', 'Maps/zone20.mpr', 'Maps/zone1.mpr', 'Res/textures.res'):
        if not os.path.isfile(os.path.join(GAME, f)):
            pytest.skip('no game data')
    (tmp_path / 'Maps').mkdir(); (tmp_path / 'Res').mkdir()
    for f in ('Maps/zone10.mpr', 'Maps/zone20.mpr', 'Maps/zone1.mpr', 'Res/textures.res'):
        shutil.copy(os.path.join(GAME, f), tmp_path / f)
    return tmp_path


def test_append_new_texture(tmp_path):
    import mpr_parser, mpr_writer, tile_transfer, terrain_edit
    d = _setup(tmp_path)
    src = mpr_parser.parse(str(d / 'Maps/zone10.mpr'))
    dst = mpr_parser.parse(str(d / 'Maps/zone20.mpr'))
    n0 = dst.n_texture
    slot = tile_transfer.transfer(src, 0, dst, d / 'Res/textures.res')
    assert slot == n0 and dst.n_texture == n0 + 1 and dst.n_tile == dst.n_texture * 64
    assert len(dst.tile_types) == dst.n_tile
    assert terrain_edit.tile_type(dst, slot, 5) == 13
    assert (d / 'Res/textures.res.bak').exists()
    assert tile_transfer.read_texture_bytes(d / 'Res/textures.res', 'zone20', slot) == \
        tile_transfer.read_texture_bytes(d / 'Res/textures.res', 'zone10', 0)
    mpr_writer.write(dst, str(d / 'Maps/zone20.mpr'))
    again = mpr_parser.parse(str(d / 'Maps/zone20.mpr'))
    assert again.n_texture == n0 + 1 and terrain_edit.tile_type(again, slot, 6) == 13


def test_full_zone_needs_replace(tmp_path):
    import mpr_parser, tile_transfer
    d = _setup(tmp_path)
    src = mpr_parser.parse(str(d / 'Maps/zone10.mpr'))
    dst = mpr_parser.parse(str(d / 'Maps/zone1.mpr'))
    with pytest.raises(ValueError):
        tile_transfer.transfer(src, 0, dst, d / 'Res/textures.res')
    assert tile_transfer.transfer(src, 0, dst, d / 'Res/textures.res', replace_slot=3) == 3
    assert dst.n_texture == 8 and dst.tile_types[3 * 64 + 5] == 13
