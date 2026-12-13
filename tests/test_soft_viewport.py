"""Программный вид сверху: без OpenGL, без gc.collect (падение было внутри него)."""
import os, gc, pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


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
    # выбор кликом по центру окна не должен падать
    v._handle_click(QPoint(450, 350))
    v.toggle_top_view()
    assert v._terrain_hit(QPoint(450, 350)) is not None


def test_soft_viewport_does_not_import_numpy():
    """У пользователя exe падал на «Importing the numpy C-extensions failed»: вид сверху обходится без numpy."""
    import re
    src = open(os.path.join(os.path.dirname(__file__), '..', 'app', 'soft_viewport.py'), encoding='utf-8').read()
    assert not re.search(r'^\s*(import numpy|from numpy)', src, re.M)
