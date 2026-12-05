"""Окно «Глобальная карта: границы»: клики, рисование, запись в копию, скриншот."""
import os, shutil, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_globe_dialog(qapp, tmp_path):
    src = os.path.join(GAME, 'Res', 'textures.res')
    if not os.path.isfile(src):
        pytest.skip('no game data')
    (tmp_path / 'Res').mkdir()
    shutil.copy(src, tmp_path / 'Res' / 'textures.res')
    import globe_dialog, globe_map as G
    d = globe_dialog.GlobeDialog(tmp_path)
    d.show()
    d.points = [(300, 120), (440, 120), (440, 200), (300, 200)]
    d._commit(True)
    d._save()
    img, _ = G.load(tmp_path / 'Res' / 'textures.res', 'gipatmap')
    assert img.getpixel((370, 120))[0] > 200
    shots = os.environ.get('SHOT_DIR', '/tmp/shots'); os.makedirs(shots, exist_ok=True)
    d.grab().save(os.path.join(shots, 'globe_dialog.png'))
