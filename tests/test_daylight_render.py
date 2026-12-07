import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


def test_daylight_shots():
    app = QApplication.instance() or QApplication([])
    p = os.path.join(GAME, 'Maps', 'zone1.mpr')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    import viewport
    v = viewport.Viewport(); v.resize(700, 450); v.show()
    v.load_mpr(p)
    mpr = v.terrain.mpr
    x, y = mpr.world_w * 0.4, mpr.world_h * 0.5
    v.target = [x, v.terrain.height_at_world(x, y), y]
    v.distance, v.pitch, v.yaw = 90, 30, 40
    means = {}
    for hour in (7, 12, 19, 0):
        v.set_time_of_day(hour)
        for _ in range(6):
            app.processEvents()
        im = v.grabFramebuffer()
        im.save(os.path.join(SHOTS, 'daylight_%02d.png' % hour))
        c = im.pixelColor(350, 40)
        means[hour] = c.red() + c.green() + c.blue()
    assert means[12] > means[0] * 2
    v.set_time_of_day(None)
