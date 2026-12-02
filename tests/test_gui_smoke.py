import os, pytest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_main_window_opens(qapp, tmp_path):
    import main
    names = [n for n in dir(main) if n[:1].isupper()]
    print('main classes:', names)
    win_cls = getattr(main, 'MainWindow', None)
    assert win_cls is not None, 'no MainWindow in main.py: %s' % names
    w = win_cls()
    w.show()
    qapp.processEvents()
    w.grab().save(str(tmp_path / 'main.png'))
    out = os.environ.get('SHOT_DIR')
    if out:
        os.makedirs(out, exist_ok=True)
        w.grab().save(os.path.join(out, 'main.png'))
    w.close()
