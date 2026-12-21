"""Поворот объекта: порядок кватерниона W,X,Y,Z, запись в .mob и чтение обратно."""
import math, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import mob_scene


def test_quat_order():
    h = math.radians(70) / 2
    assert abs(mob_scene._quat_to_yaw_deg((math.cos(h), 0, 0, math.sin(h))) - 70) < 1e-4
    assert mob_scene._quat_to_yaw_deg((1, 0, 0, 0)) == 0


def test_rotated_quat_keeps_tilt_and_norm():
    q = mob_scene.rotated_quat((0.9, 0.3, 0.0, 0.3), 30)
    assert abs(sum(c * c for c in q) - 1) < 1e-6
    q2 = mob_scene.rotated_quat(q, -30)
    n = math.sqrt(0.9 ** 2 + 0.3 ** 2 + 0.3 ** 2)
    assert all(abs(a - b / n) < 1e-5 for a, b in zip(q2, (0.9, 0.3, 0.0, 0.3)))


def test_rotate_in_mob_roundtrip():
    game = os.environ.get('MODMAKER_SELFTEST_GAME') or '/home/claude/work/dl/game'
    mob = os.path.join(game, 'Maps', 'zone1.mob')
    if not os.path.exists(mob):
        return
    doc = mob_scene.load_mob_document(mob)
    o = [x for x in doc.objects if x.kind == 'object'][0]
    before = o.yaw_deg
    doc.rotate_object(o, delta_deg=40)
    data = doc.serialize()
    with tempfile.NamedTemporaryFile(suffix='.mob', delete=False) as f:
        f.write(data)
    d2 = mob_scene.load_mob_document(f.name)
    o2 = [x for x in d2.objects if x.nid == o.nid][0]
    diff = (o2.yaw_deg - before - 40 + 180) % 360 - 180
    assert abs(diff) < 1e-3
    os.unlink(f.name)
