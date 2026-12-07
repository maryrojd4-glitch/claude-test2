"""Где дракончик: рендер шаблона unmodg (текстуры dragon00/01/02) в оригинальных зонах."""
import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)
CASES = (('zone1', 'DgunDragon'), ('zone4', 'Dgun Dragon 00'), ('zone20', 'DgunNewDragon00'), ('zone4', 'DgunDragon02'))


@pytest.mark.parametrize('zone,name', CASES)
def test_dragon(zone, name):
    app = QApplication.instance() or QApplication([])
    p = os.path.join(GAME, 'Maps', zone + '.mpr')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    import viewport, mob_scene
    v = viewport.Viewport(); v.resize(600, 450); v.show()
    v.load_mpr(p)
    mobp = os.path.join(GAME, 'Maps', zone + '.mob')
    v.load_mob_objects(mobp)
    doc = mob_scene.load_mob_document(mobp)
    o = next(o for o in doc.objects if (o.name or '').startswith(name))
    v.target = [o.x, v.terrain.height_at_world(o.x, o.y) + 2.0, o.y]
    v.distance, v.pitch, v.yaw = 10, 15, 30
    for _ in range(10):
        app.processEvents()
    v.grabFramebuffer().save(os.path.join(SHOTS, 'dragon_%s.png' % name.replace(' ', '_')))
