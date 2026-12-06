import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QToolBar


def test_every_action_in_a_menu_and_nothing_orphaned():
    app = QApplication.instance() or QApplication([])
    from app.main import MainWindow
    w = MainWindow()
    titles = [a.text() for a in w.menuBar().actions()]
    assert 'Прочее' not in titles, 'в _MENU_LAYOUT не хватает пунктов: %s' % [
        x.text() for x in w.menuBar().actions()[titles.index('Прочее')].menu().actions()]
    total = sum(len([x for x in a.menu().actions() if not x.isSeparator()]) for a in w.menuBar().actions())
    assert total >= 35
    bar = w.findChildren(QToolBar)[0]
    assert 3 <= len(bar.actions()) <= 8
