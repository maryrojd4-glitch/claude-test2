"""Кисть плиток в окне: палитра, покраска лавой/болотом, скриншоты."""
import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_tile_brush(qapp):
    if not os.path.isfile(os.path.join(GAME, 'Maps', 'zone10.mpr')):
        pytest.skip('no game data')
    import viewport, terrain_edit, tile_dialog
    v = viewport.Viewport(); v.resize(1000, 700); v.show()
    v.load_mpr(os.path.join(GAME, 'Maps', 'zone10.mpr'))
    assert v.terrain.sources, 'текстуры земли не загрузились'
    mpr = v.terrain.mpr
    for _ in range(8):
        qapp.processEvents()
    d = tile_dialog.TileDialog(v)
    d.kind.setCurrentIndex(d.kind.findData(13))
    assert d.grid.count() >= 3          # лава есть в палитре
    d.grid.setCurrentRow(0); d._go()
    assert v.terrain_mode == 'paint'
    tex, idx, rot = v.paint_tile_spec
    assert terrain_edit.tile_type(mpr, tex, idx) == 13
    x, y = mpr.world_w / 2.0, mpr.world_h / 2.0

    def shot(tag):
        v.target = [x, v.terrain.height_at_world(x, y), y]
        v.distance, v.pitch, v.yaw = 40, 45, 30
        v.update()
        for _ in range(6):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, 'tile_%s.png' % tag))
    shot('before')
    v.brush_radius = 8
    touched = terrain_edit.paint_tiles(mpr, x, y, 8, tex, idx, rot)
    import terrain_texture
    for k in touched:
        v.terrain.set_image(k, terrain_texture.bake_sector(v.terrain.sources, mpr, k))
    v.terrain.rebuild(touched)
    shot('lava')
    d.grab().save(os.path.join(SHOTS, 'tile_dialog.png'))
    assert touched
