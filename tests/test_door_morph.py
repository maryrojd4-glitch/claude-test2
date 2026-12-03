"""Door models of the original game: render stst57 / stga6 closed, half open and open (morph slot 0 -> 2)."""
import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.mark.skipif(not os.path.isdir(GAME), reason='no game data')
def test_door_morph(qapp):
    import viewport
    os.makedirs(SHOTS, exist_ok=True)
    v = viewport.Viewport()
    v.resize(900, 650)
    v.show()
    v.load_mpr(os.path.join(GAME, 'Maps', 'zone1.mpr'))
    mob = os.path.join(GAME, 'Maps', 'zone1.mob')
    v.load_mob_objects(mob, real_path=mob)
    for _ in range(10):
        qapp.processEvents()
    report = []
    for k, (tpl, x, y) in enumerate((('stst57', 40.0, 100.0), ('stga6', 48.0, 100.0), ('stbr15', 56.0, 100.0))):
        v.target = [x, v.terrain.height_at_world(x, y), y]
        try:
            o = v.create_object('lever', {'template': tpl})
        except Exception as e:
            report.append('%s: create failed %r' % (tpl, e))
            continue
        moved = [i for i in v.obj_instances.get(id(o), []) if i.morphs]
        report.append('%s: %d parts, %d morphing' % (tpl, len(v.obj_instances.get(id(o), [])), len(moved)))
        for tag, t in (('closed', 0.0), ('half', 0.5), ('open', 1.0)):
            v.set_object_morph(o, 0.0, t, 0.0)
            v.target = [o.x, v.terrain.height_at_world(o.x, o.y) + 2.0, o.y]
            v.distance, v.pitch, v.yaw = 12, 20, 200
            v.update()
            for _ in range(5):
                qapp.processEvents()
            v.grabFramebuffer().save(os.path.join(SHOTS, 'door_%s_%s.png' % (tpl, tag)))
    open(os.path.join(SHOTS, 'door_report.txt'), 'w').write('\n'.join(report))
    print('\n'.join(report))
    assert any('morphing' in r and ' 0 morphing' not in r for r in report)
