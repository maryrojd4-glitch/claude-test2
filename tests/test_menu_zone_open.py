"""Кнопка «Зона главного меню» открывает zonemainmenunew.mpr + .mob."""
import os, pytest
from PySide6.QtWidgets import QApplication, QFileDialog
from conftest import GAME


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_open_menu_zone(qapp, monkeypatch):
    if not os.path.isfile(os.path.join(GAME, 'Maps', 'zonemainmenunew.mpr')):
        pytest.skip('no game data')
    import main
    monkeypatch.setattr(QFileDialog, 'getExistingDirectory', staticmethod(lambda *a, **k: GAME))
    w = main.MainWindow(); w.show()
    w._open_menu_zone()
    for _ in range(10):
        qapp.processEvents()
    assert w.viewport.terrain is not None
    assert w.viewport.mob_doc is not None
    assert w.viewport.mob_doc.path.lower().endswith('zonemainmenunew.mob')
    assert 'главного меню' in w.statusBar().currentMessage()
    w.close()
