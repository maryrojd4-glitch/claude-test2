"""Камера главного меню: варианты трактовки кватерниона -> 12 снимков + общий лист."""
import math, os, pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_menu_camera(qapp):
    import cam_file, viewport
    cp = os.path.join(GAME, 'Camera', 'mainmenu.cam')
    p = os.path.join(GAME, 'Maps', 'zonemainmenunew.mpr')
    if not os.path.isfile(cp):
        pytest.skip('no game data')
    recs = cam_file.read_cam(cp)
    assert len(recs) == 7 and abs(recs[0]['pos'][0] - 49.74) < 0.01
    v = viewport.Viewport(); v.resize(500, 350); v.show()
    v.load_mpr(p)
    v.load_mob_objects(os.path.join(GAME, 'Maps', 'zonemainmenunew.mob'))
    for _ in range(10):
        qapp.processEvents()
    x, y, z = recs[0]['pos']
    qx, qy, qz, qw = recs[0]['quat']
    orders = {'xyzw': (qx, qy, qz, qw), 'wxyz': (qy, qz, qw, qx)}
    sheet = QImage(1500, 1400, QImage.Format_RGB32); sheet.fill(0)
    pt = QPainter(sheet); k = 0
    for oname, q in orders.items():
        for conj in (False, True):
            qq = (-q[0], -q[1], -q[2], q[3]) if conj else q
            for an, ax in (('x', (1, 0, 0)), ('y', (0, 1, 0)), ('z', (0, 0, 1))):
                f = cam_file.rotate(qq, ax)
                fx, fy, fz = f[0], f[2], f[1]       # игра (x,y,z-вверх) -> вьюпорт (x,высота,z)
                eye = (x, z, y)
                d = 25.0
                v.target = [eye[0] + fx * d, eye[1] + fy * d, eye[2] + fz * d]
                v.distance = d
                v.pitch = max(5.0, min(89.9, math.degrees(math.asin(max(-1, min(1, -fy))))))
                v.yaw = math.degrees(math.atan2(-fx, -fz))
                v.update()
                for _ in range(6):
                    qapp.processEvents()
                im = v.grabFramebuffer()
                im.save(os.path.join(SHOTS, 'menucam_%s%s_%s.png' % (oname, 'c' if conj else '', an)))
                pt.drawImage((k % 3) * 500, (k // 3) * 350, im.scaled(500, 350)); k += 1
    pt.end()
    sheet.save(os.path.join(SHOTS, 'menucam_sheet.png'))
