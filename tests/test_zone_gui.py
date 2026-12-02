"""Opens a real zone from the game files in the main window and every dialog; saves screenshots to SHOT_DIR.
Run under xvfb with software OpenGL (see workflow)."""
import os, glob, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


def shot(w, name):
    qapp = QApplication.instance()
    for _ in range(5):
        qapp.processEvents()
    w.grab().save(os.path.join(SHOTS, name + '.png'))


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(scope='session')
def win(qapp):
    if not os.path.isdir(GAME):
        pytest.skip('no game data')
    import main
    w = main.MainWindow()
    w.resize(1280, 800)
    w.show()
    qapp.processEvents()
    mpr = os.path.join(GAME, 'Maps', 'zone2.mpr')
    w.viewport.load_mpr(mpr)
    w.viewport.load_mob_objects(mpr[:-4] + '.mob', limit=300, real_path=mpr[:-4] + '.mob')
    for _ in range(10):
        qapp.processEvents()
    return w


def test_viewport_render(win, qapp):
    img = win.viewport.grabFramebuffer()
    assert not img.isNull()
    img.save(os.path.join(SHOTS, 'zone2_3d.png'))
    # not a flat single-colour image
    colours = {img.pixel(x, y) for x in range(0, img.width(), 40) for y in range(0, img.height(), 40)}
    print('distinct sampled colours:', len(colours))
    assert len(colours) > 5, 'viewport looks empty'
    shot(win, 'zone2_window')


def test_top_view(win, qapp):
    win.viewport.set_top_view() if hasattr(win.viewport, 'set_top_view') else None
    qapp.processEvents()
    win.viewport.grabFramebuffer().save(os.path.join(SHOTS, 'zone2_top.png'))


def test_load_dialog(win, qapp):
    from load_dialog import LoadDialog
    d = LoadDialog(win.viewport, win)
    d.show(); shot(d, 'dlg_load'); d.close()


def test_model_dialog(win, qapp):
    from model_dialog import ModelDialog
    d = ModelDialog(win.viewport, win)
    d.show(); shot(d, 'dlg_model'); d.close()


def test_check_dialog(win, qapp):
    import validator, db_store
    from pathlib import Path
    from check_dialog import CheckDialog
    doc = win.viewport.mob_doc
    res = Path(GAME) / 'Res'
    names = validator.unit_names_from_db(db_store.DbArchive(str(res / 'database.res')))
    issues = validator.validate_mob_doc(doc, str(res), names)
    print('issues:', len(issues))
    d = CheckDialog(issues, win, 'smoke')
    d.show(); shot(d, 'dlg_check'); d.close()


def test_mq_editor(win, qapp):
    from mq_editor import MqEditorDialog
    files = sorted(glob.glob(os.path.join(GAME, 'Maps', '*.mq')))
    assert files
    d = MqEditorDialog(files[0], win)
    d.show()
    for i in range(d.tabs.count()):
        d.tabs.setCurrentIndex(i)
        shot(d, 'dlg_mq_tab%d' % i)
    d.close()


def test_db_editor(win, qapp):
    from db_editor import DbEditorDialog
    d = DbEditorDialog(os.path.join(GAME, 'Res', 'database.res'), win)
    d.show(); shot(d, 'dlg_db'); d.close()
