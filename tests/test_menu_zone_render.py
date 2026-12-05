"""Зона главного меню (zonemainmenunew): рельеф + объекты, скриншоты с нескольких сторон."""
import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_menu_zone(qapp):
    p = os.path.join(GAME, 'Maps', 'zonemainmenunew.mpr')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    import viewport
    v = viewport.Viewport(); v.resize(1000, 700); v.show()
    v.load_mpr(p)
    v.load_mob_objects(os.path.join(GAME, 'Maps', 'zonemainmenunew.mob'))
    mpr = v.terrain.mpr
    for _ in range(10):
        qapp.processEvents()
    x, y = mpr.world_w / 2.0, mpr.world_h / 2.0
    for i, (dist, pitch, yaw) in enumerate(((110, 55, 20), (60, 25, 110), (60, 25, 200), (200, 80, 0))):
        v.target = [x, v.terrain.height_at_world(x, y), y]
        v.distance, v.pitch, v.yaw = dist, pitch, yaw
        v.update()
        for _ in range(6):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, 'menuzone_%d.png' % i))
    assert v.terrain is not None
