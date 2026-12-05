"""Окно «Предметы»: список, модель с текстурой, новый предмет — со скриншотами."""
import os, shutil, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_items_dialog(qapp, tmp_path):
    for f in ('database.res', 'figures.res', 'textures.res', 'texts.res'):
        if not os.path.isfile(os.path.join(GAME, 'Res', f)):
            pytest.skip('no game data')
    (tmp_path / 'Res').mkdir()
    for f in ('database.res', 'figures.res', 'textures.res', 'texts.res'):
        shutil.copy(os.path.join(GAME, 'Res', f), tmp_path / 'Res' / f)
    import items_dialog
    d = items_dialog.ItemsDialog(tmp_path)
    d.show()
    for _ in range(8):
        qapp.processEvents()
    assert d.list.count() == 37
    d.filter.setText('crystal axe')
    assert d.list.count() == 1
    d.list.setCurrentRow(0); d._select()
    for _ in range(8):
        qapp.processEvents()
    assert d.figure is not None and 'ax_05' in d.info.text()
    d.grab().save(os.path.join(SHOTS, 'items_axe.png'))
    d.filter.setText('')
    d.kind.setCurrentIndex(1)
    d.filter.setText('plate')
    d.list.setCurrentRow(0); d._select()
    for _ in range(8):
        qapp.processEvents()
    d.grab().save(os.path.join(SHOTS, 'items_armor.png'))
    d.kind.setCurrentIndex(0); d.filter.setText('crystal axe'); d.list.setCurrentRow(0)
    import items_info as I
    ni, rep = I.clone_item(d.archive, 2, d.current_index(), 'new axe', display='Новый топор', res_dir=tmp_path / 'Res')
    d._changed(); d.rows = I.list_items(d.archive, 2); d.filter.setText('new axe')
    assert d.list.count() == 1
    d.list.setCurrentRow(0); d._select()
    for _ in range(8):
        qapp.processEvents()
    d.grab().save(os.path.join(SHOTS, 'items_new.png'))
    assert 'ax_06' in d.info.text()
