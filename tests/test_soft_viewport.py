"""Программный вид сверху: без OpenGL, без gc.collect (падение было внутри него)."""
import os, gc, pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


def _dump(img, name):
    """Картинку в лог CI (base64 jpeg), чтобы её можно было посмотреть: артефакты отсюда не скачать."""
    import base64, time
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    small = img.scaled(img.width() // 2, img.height() // 2)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    small.save(buf, 'JPG', 72)
    print('\n@@IMG %s %s@@' % (name, base64.b64encode(bytes(ba)).decode()))


def test_no_opengl_imported():
    import sys, viewport
    assert not viewport.USE_GL
    assert not any(m == 'OpenGL' or m.startswith('OpenGL.') for m in sys.modules)


def test_gc_off():
    import crashguard
    crashguard.setup_gc.__call__
    assert crashguard.setup_gc() is None
    assert not gc.isenabled()


def test_render_zone1():
    app = QApplication.instance() or QApplication([])
    if not os.path.isdir(GAME):
        pytest.skip('no game data')
    import viewport
    v = viewport.Viewport()
    v.resize(900, 700)
    v.show()
    mpr = os.path.join(GAME, 'Maps', 'zone1.mpr')
    v.load_mpr(mpr)
    v.load_mob_objects(mpr[:-4] + '.mob', limit=1500, real_path=mpr[:-4] + '.mob')
    v.view_pitch, v.view_yaw = 90.0, 0.0       # сначала проверяем вид сверху
    v.target[0], v.target[2], v.distance = 70.0, 140.0, 60.0
    for _ in range(5):
        app.processEvents()
    img = v.grabFramebuffer()
    img.save(os.path.join(SHOTS, 'soft_zone1_hut.png'))
    colours = {img.pixel(x, y) for x in range(0, img.width(), 20) for y in range(0, img.height(), 20)}
    assert len(colours) > 20
    v.distance = 600
    app.processEvents()
    v.grabFramebuffer().save(os.path.join(SHOTS, 'soft_zone1_all.png'))
    # --- объёмный вид (по умолчанию): другая картинка, чем сверху, и видны модели
    import time
    v.toggle_top_view()
    v.target[0], v.target[2], v.distance = 70.0, 140.0, 45.0
    assert v.is_3d()
    t0 = time.time()
    v.grabFramebuffer()
    print('3D first frame seconds: %.2f' % (time.time() - t0))
    for fast in (False, True):
        v._interacting = fast
        t0 = time.time()
        v.grabFramebuffer()
        print('3D frame (fast=%s) seconds: %.2f' % (fast, time.time() - t0))
    v._interacting = False
    for yaw, pitch in ((0, 50), (35, 35), (200, 60)):
        v.view_yaw, v.view_pitch = yaw, pitch
        app.processEvents()
        im = v.grabFramebuffer()
        im.save(os.path.join(SHOTS, 'soft3d_%d_%d.png' % (yaw, pitch)))
        if os.environ.get('DUMP_IMG'):
            _dump(im, 'soft3d_%d_%d' % (yaw, pitch))
        cols = {im.pixel(x, y) for x in range(0, im.width(), 7) for y in range(0, im.height(), 7)}
        assert len(cols) > 40, (yaw, pitch, len(cols))
    # слои поверх объёмного вида: выходы зон, слой графа ИИ
    import numpy as np
    v.set_zone_exits([('1', 'deploy', 66.0, 130.0, 74.0, 136.0), ('2', 'exit', 69.0, 138.0, 74.0, 142.0)])
    ai = np.zeros((80, 80, 4), dtype=np.float32)
    ai[..., 0] = 1.0
    ai[..., 3] = 0.5
    v.set_ai_overlay(ai, 0.5)
    v.view_yaw, v.view_pitch = 20, 45
    app.processEvents()
    im = v.grabFramebuffer()
    if os.environ.get('DUMP_IMG'):
        _dump(im, 'soft3d_layers')
    assert len({im.pixel(x, y) for x in range(0, im.width(), 7) for y in range(0, im.height(), 7)}) > 40
    v.set_ai_overlay(None)
    v.set_zone_exits([])
    # --- картинки для списка «Создать объект»
    import mob_catalog
    names = [n for n, i in mob_catalog.OBJECTS.items() if i.get('kind') == 'object' and i.get('uses', 0) > 500][:2]
    units = sorted(mob_catalog.UNITS)[:1]
    got = 0
    for kind, nm in [('object', n) for n in names] + [('unit', u) for u in units] + [('lever', sorted(n for n, i in mob_catalog.OBJECTS.items() if i.get('kind') == 'lever')[0])]:
        pv = v.render_preview(kind, nm)
        if pv is not None:
            got += 1
            cols = {pv.pixel(x, y) for x in range(0, pv.width(), 6) for y in range(0, pv.height(), 6)}
            assert len(cols) > 5, (kind, nm)
            if os.environ.get('DUMP_IMG'):
                _dump(pv, 'prev_%s_%s' % (kind, nm))
    assert got >= 2, 'превью моделей не строятся'
    assert v._terrain_hit(QPoint(450, 350)) is not None
    assert v._pick_instance(QPoint(450, 350)) is None or hasattr(v._pick_instance(QPoint(450, 350)), 'x')
    v._pan3(30, -20)
    v._orbit3(40, 10)
    v.distance = 300
    app.processEvents()
    fr = v.grabFramebuffer()
    fr.save(os.path.join(SHOTS, 'soft3d_far.png'))
    if os.environ.get('DUMP_IMG'):
        _dump(fr, 'soft3d_far')
    v.toggle_top_view()
    assert not v.is_3d()
    # выбор кликом по центру окна не должен падать
    v._handle_click(QPoint(450, 350))
    assert v._terrain_hit(QPoint(450, 350)) is not None


def test_soft_viewport_does_not_import_numpy():
    """У пользователя exe падал на «Importing the numpy C-extensions failed»: вид сверху обходится без numpy."""
    import re
    src = open(os.path.join(os.path.dirname(__file__), '..', 'app', 'soft_viewport.py'), encoding='utf-8').read()
    assert not re.search(r'^\s*(import numpy|from numpy)', src, re.M)


def test_model_viewer_without_terrain(tmp_path):
    """Окно «Предметы»: Viewport без карты должен показывать модель (раньше писал «Откройте карту»/пусто)."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import viewport as V
    v = V.Viewport()
    v.resize(420, 360)
    pos = [(-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.5, 0.5, 0.0), (-0.5, 0.5, 0.0), (0.0, 0.0, 1.5)]
    nrm = [(0, 0, 1)] * 5
    tris = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    inst = V.FigureInstance(pos, nrm, tris, 0.0, 0.0, 0.0)
    v.figures.append(inst)
    (cx, cy, cz), rad = inst.world_bounds()
    v.target = [cx, cy, cz]
    v.distance = max(rad * 3.0, 1.0)
    v.show()
    app.processEvents()
    im = v.grabFramebuffer()
    cols = {im.pixel(x, y) for x in range(0, im.width(), 5) for y in range(0, im.height(), 5)}
    assert len(cols) > 3, 'модель не нарисована'
