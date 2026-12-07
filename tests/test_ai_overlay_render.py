"""Наложение AI-графа на карту: оригинал, сгенерированный и различия, слой 3 зоны bz10k (скриншоты)."""
import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_overlay_modes(qapp):
    p = os.path.join(GAME, 'Maps', 'bz10k.mpr')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    import viewport
    from ai_graph_dialog import AiGraphDialog
    v = viewport.Viewport(); v.resize(1000, 700); v.show()
    v.load_mpr(p)
    v.load_mob_objects(os.path.join(GAME, 'Maps', 'bz10k.mob'))
    d = AiGraphDialog(v)
    d.layer.setCurrentIndex(3)
    mpr = v.terrain.mpr
    x, y = mpr.world_w / 2.0, mpr.world_h / 2.0
    v.target = [x, v.terrain.height_at_world(x, y), y]
    v.distance, v.pitch, v.yaw = 70, 70, 0

    def shot(name):
        v.update()
        for _ in range(8):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, name))

    d.mode.setCurrentIndex(0); shot('aigraph_orig.png')
    from ai_overlay import from_built
    import ai_graph_export as E
    _l, h, w, _d = d.orig.shape
    d.gen = from_built(E.build_graph(GAME, 'bz10k', w, h, layers=[3]), h, w)
    d.mode.setCurrentIndex(2); shot('aigraph_diff.png')
    d.mode.setCurrentIndex(1); shot('aigraph_gen.png')
    assert d.gen.shape == d.orig.shape
    d.close()
    assert v._ai_overlay is None
