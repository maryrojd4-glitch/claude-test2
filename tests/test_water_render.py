"""Водный слой: существующая вода карты и вода, добавленная кистью, в просмотре."""
import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_water_render(qapp):
    if not os.path.isfile(os.path.join(GAME, 'Maps', 'zone1.mpr')):
        pytest.skip('no game data')
    import viewport, terrain_edit
    v = viewport.Viewport(); v.resize(1000, 700); v.show()
    v.load_mpr(os.path.join(GAME, 'Maps', 'zone1.mpr'))
    mpr = v.terrain.mpr
    for _ in range(8):
        qapp.processEvents()
    wet = next(k for k, s in mpr.sectors.items() if s.has_water and sum(1 for r in s.water_material for m in r if m >= 0) > 150)
    cx, cy = wet[0] * 32 + 16, wet[1] * 32 + 16

    def shot(tag, x, y, dist=45, pitch=40, yaw=30):
        v.target = [x, v.terrain.height_at_world(x, y), y]
        v.distance, v.pitch, v.yaw = dist, pitch, yaw
        v.update()
        for _ in range(6):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, 'water_%s.png' % tag))
    shot('existing', cx, cy)
    dry = next(k for k, s in mpr.sectors.items() if not s.has_water)
    dx, dy = dry[0] * 32 + 16, dry[1] * 32 + 16
    shot('dry_before', dx, dy)
    mat = terrain_edit.water_materials(mpr)[0][0]
    v.set_water(v.terrain.height_at_world(dx, dy) + 1.5, mat)
    touched = terrain_edit.add_water(mpr, dx, dy, 9, v.terrain.height_at_world(dx, dy) + 1.5, mat)
    v.terrain.rebuild(touched)
    shot('dry_after', dx, dy)
    assert any(v.terrain.sectors_draw[k].get('water') for k in touched)
