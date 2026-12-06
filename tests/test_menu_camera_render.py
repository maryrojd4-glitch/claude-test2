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
    W = v.terrain.mpr.world_w; H = v.terrain.mpr.world_h
    sheet = QImage(2000, 700, QImage.Format_RGB32); sheet.fill(0)
    pt = QPainter(sheet); k = 0
    q = (qx, qy, qz, qw)
    for conj in (False, True):
        for fxs, fys in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            qq = (-q[0], -q[1], -q[2], q[3]) if conj else q
            f = cam_file.rotate(qq, (0, 0, 1))
            fx, fy, fz = f[0] * fxs, f[2], f[1] * fys
            eye = (x if fxs > 0 else W - x, z, y if fys > 0 else H - y)
            d = 25.0
            v.target = [eye[0] + fx * d, eye[1] + fy * d, eye[2] + fz * d]
            v.distance = d
            v.pitch = max(5.0, min(89.9, math.degrees(math.asin(max(-1, min(1, -fy))))))
            v.yaw = math.degrees(math.atan2(-fx, -fz))
            v.update()
            for _ in range(6):
                qapp.processEvents()
            im = v.grabFramebuffer()
            im.save(os.path.join(SHOTS, 'menucam2_%d.png' % k))
            pt.drawImage((k % 4) * 500, (k // 4) * 350, im.scaled(500, 350)); k += 1
    pt.end()
    sheet.save(os.path.join(SHOTS, 'menucam_sheet2.png'))


def test_menu_camera_final(qapp):
    """Подтверждённое соглашение: один кадр из mainmenu.cam нашего просмотрщика."""
    import cam_file, viewport
    cp = os.path.join(GAME, 'Camera', 'mainmenu.cam')
    p = os.path.join(GAME, 'Maps', 'zonemainmenunew.mpr')
    if not os.path.isfile(cp):
        pytest.skip('no game data')
    rec = cam_file.read_cam(cp)[0]
    v = viewport.Viewport(); v.resize(960, 540); v.show()
    v.load_mpr(p)
    v.load_mob_objects(os.path.join(GAME, 'Maps', 'zonemainmenunew.mob'))
    t, d, yaw, pitch = cam_file.viewport_params(rec)
    v.target, v.distance, v.yaw, v.pitch = t, d, yaw, pitch
    for _ in range(10):
        qapp.processEvents()
    v.update()
    for _ in range(6):
        qapp.processEvents()
    v.grabFramebuffer().save(os.path.join(SHOTS, 'menucam_final.png'))
