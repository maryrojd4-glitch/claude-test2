"""Step 27 demo: the Flowers001 flower is built into a COPY of the game, placed next to the ruins on zone1 and rendered."""
import os, sys, shutil, subprocess, glob, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME, ROOT

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
OUT = os.environ.get('FLOWER_OUT', '/tmp/flower_mod')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope='session')
def built():
    if not os.path.isdir(GAME):
        pytest.skip('no game data')
    shutil.rmtree(OUT, ignore_errors=True)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'add_flower.py'), GAME, OUT,
                        os.path.join(ROOT, 'assets', 'Flowers001')], capture_output=True, text=True)
    print(r.stdout, r.stderr)
    assert r.returncode == 0, r.stderr
    # a game-shaped folder: modified files + the rest of Res/ and the zone1 terrain
    for f in glob.glob(os.path.join(GAME, 'Res', '*')):
        dst = os.path.join(OUT, 'Res', os.path.basename(f))
        if not os.path.exists(dst):
            os.symlink(f, dst)
    for f in glob.glob(os.path.join(GAME, 'Maps', 'zone1.*')):
        dst = os.path.join(OUT, 'Maps', os.path.basename(f))
        if not os.path.exists(dst):
            os.symlink(f, dst)
    return OUT


def test_flower_in_zone1(qapp, built):
    import viewport, mob_scene
    v = viewport.Viewport()
    v.resize(900, 650)
    v.show()
    mpr = os.path.join(built, 'Maps', 'zone1.mpr')
    mob = os.path.join(built, 'Maps', 'zone1.mob')
    v.load_mpr(mpr)
    v.load_mob_objects(mob, real_path=mob)
    for _ in range(10):
        qapp.processEvents()
    objs = [o for o in v.mob_doc.objects if o.template == 'flor001']
    assert len(objs) == 1, 'flower not in the object list'
    flower = objs[0]
    print('flower:', flower.template, flower.x, flower.y, flower.z, flower.primary_texture)
    inst = list(v.obj_instances.get(id(flower), []) or v.obj_instances.get(flower, []) or
                [f for f in v.figures if getattr(f, 'scene_obj', None) is flower])
    print('obj_instances keys sample:', [type(k).__name__ for k in list(v.obj_instances)[:2]])
    print('figure instances for the flower:', len(inst), [(i.x, i.y, i.z) for i in inst[:2]])
    assert inst, 'no 3D instance was created for the flower (model not resolved)'
    i = inst[0]
    for tag, dist, pitch, yaw in (('close', 2.2, 25, 30), ('mid', 9.0, 35, 40), ('ruins', 24.0, 40, 200)):
        v.target = [i.x, i.y + 0.3, i.z]
        v.distance, v.pitch, v.yaw = dist, pitch, yaw
        v.update()
        for _ in range(6):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, 'flower_%s.png' % tag))
