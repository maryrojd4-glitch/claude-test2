import os, sys, tempfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import pytest
from PySide6.QtWidgets import QApplication
import clone_bz_dialog, mob_parser

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


@pytest.mark.skipif(not os.path.isfile(GAME + '/Maps/bz10k.mob'), reason='нет данных игры')
def test_clone():
    app = QApplication.instance() or QApplication([])
    d = clone_bz_dialog.CloneBzDialog(GAME)
    assert d.src.findText('bz10k') >= 0
    out = tempfile.mkdtemp()
    d.out.setText(out); d.name.setText('bz22k'); d.src.setCurrentText('bz10k')
    d._go()
    assert 'Готово' in d.status.text(), d.status.text()
    f, _ = mob_parser.parse_mob_file(out + '/Maps/bz22k.mob')
    def walk(fs):
        for x in fs:
            yield x
            if x.children: yield from walk(x.children)
    assert not any(x.name in ('ID_VSS_CHECK', 'ID_VSS_TRIGER') for x in walk(f))
    d.name.setText('bz23k'); d.clean.setChecked(False); d._go()
    assert 'Готово' in d.status.text(), d.status.text()
    print('ok')
