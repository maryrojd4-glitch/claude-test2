"""Hunter's hut is built into a COPY of the game, placed next to the ruins on zone1 and rendered."""
import os, sys, shutil, subprocess, glob, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME, ROOT

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
OUT = os.environ.get('HUT_OUT', '/tmp/hut_mod')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope='session')
def built():
    if not os.path.isdir(GAME) or not os.path.isdir(os.environ.get('HUT_DIR', '/tmp/hut')):
        pytest.skip('no game data')
    shutil.rmtree(OUT, ignore_errors=True)
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'add_hut.py'), GAME, OUT,
                        os.environ.get('HUT_DIR', '/tmp/hut')], capture_output=True, text=True)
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


def test_hut_in_zone1(qapp, built):
    import viewport
    v = viewport.Viewport()
    v.resize(1000, 700)
    v.show()
    v.load_mpr(os.path.join(built, 'Maps', 'zone1.mpr'))
    mob = os.path.join(built, 'Maps', 'zone1.mob')
    v.load_mob_objects(mob, real_path=mob)
    for _ in range(10):
        qapp.processEvents()
    objs = [o for o in v.mob_doc.objects if o.template == 'hunthut']
    assert len(objs) == 1
    inst = [f for f in v.figures if getattr(f, 'scene_obj', None) is objs[0]] or list(v.obj_instances.get(id(objs[0]), []) or v.obj_instances.get(objs[0], []))
    assert inst, 'no 3D instance for the hut'
    i = inst[0]
    shots = [('front', 18, 20, 0), ('right', 18, 20, 90), ('back', 18, 20, 180), ('left', 18, 20, 270),
             ('top', 20, 70, 30), ('ruins', 40, 35, 220), ('close_door', 9, 10, 0)]
    for tag, dist, pitch, yaw in shots:
        v.target = [i.x, i.y + 2.5, i.z]
        v.distance, v.pitch, v.yaw = dist, pitch, yaw
        v.update()
        for _ in range(6):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, 'hut_%s.png' % tag))

    for tmpl in ('stwali1', 'stwame1', 'stbuho7'):
        o = [x for x in v.mob_doc.objects if x.template == tmpl]
        if not o:
            continue
        v.target = [o[0].x, v.terrain.height_at_world(o[0].x, o[0].y) + 1.5, o[0].y]
        v.distance, v.pitch, v.yaw = 12, 25, 40
        v.update()
        for _ in range(6):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, 'obj_%s.png' % tmpl))

    doors = [x for x in v.mob_doc.objects if x.template == 'hunthdoor']
    assert len(doors) == 1 and doors[0].kind == 'lever'
    d = doors[0]
    insts = v.obj_instances.get(id(d), [])
    assert insts and insts[0].morphs, 'door has no morph variants'
    for tag, wx, wy in (('closed', 0, 0), ('half', 0, 0.5), ('open_y', 0, 1), ('open_x', 1, 0)):
        v.set_object_morph(d, wx, wy, 0.0)
        v.target = [d.x + 1.7, v.terrain.height_at_world(d.x, d.y) + 1.5, d.y - 2.4]
        v.distance, v.pitch, v.yaw = 6, 15, 180
        v.update()
        for _ in range(6):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, 'hutdoor_%s.png' % tag))

    # the transition rectangles of the briefing-zone link, drawn on the map
    import briefing_zone as B
    B.clone_briefing_zone(GAME, built, 'bz10k', 'bz21k', 'T', dict(
        outer='gz1g', outer_exit=3, deploy=(68.5, 129, 74.5, 135), remove=(69, 138.2, 74.5, 141.5)))
    txt = B._text_of(os.path.join(built, 'Res', 'texts.res'), 'map.txt')
    rects = [r for r in B.parse_exits(txt, 'gz1g') if r[0].endswith('exit 3')]
    assert len(rects) == 2
    # and the original exit to the base, for comparison
    orig = [r for r in B.parse_exits(txt, 'gz1g') if r[0].endswith('exit 2')]
    v.set_zone_exits(rects)
    for tag, tx, ty, dist, pitch, yaw in (('exit_top', 70, 136, 30, 80, 180), ('exit_front', 71, 138, 9, 30, 180), ('exit_inside', 71, 139, 6, 55, 0)):
        v.target = [tx, v.terrain.height_at_world(tx, ty) + 1.0, ty]
        v.distance, v.pitch, v.yaw = dist, pitch, yaw
        v.update()
        for _ in range(6):
            qapp.processEvents()
        v.grabFramebuffer().save(os.path.join(SHOTS, 'hut_%s.png' % tag))
    v.set_zone_exits(orig)
    tx, ty = 187.6, 112.8
    v.target = [tx, v.terrain.height_at_world(tx, ty) + 1.0, ty]
    v.distance, v.pitch, v.yaw = 28, 35, 180
    v.update()
    for _ in range(6):
        qapp.processEvents()
    v.grabFramebuffer().save(os.path.join(SHOTS, 'gate_exit_original.png'))
