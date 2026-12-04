import os, shutil, sys, tempfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import pytest
from PySide6.QtWidgets import QApplication
import availability_dialog, mob_parser, new_quest

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


class Doc:
    def __init__(self, p): self.path = p


class VP:
    def __init__(self, p): self.mob_doc = Doc(p)
    def mob_is_dirty(self): return False


@pytest.mark.skipif(not os.path.isfile(GAME + '/Maps/bz10k.mob'), reason='нет данных игры')
def test_availability():
    app = QApplication.instance() or QApplication([])
    root = tempfile.mkdtemp(); os.makedirs(root + '/Maps')
    shutil.copy(GAME + '/Maps/bz10k.mob', root + '/Maps/bz10k.mob')
    got = []
    d = availability_dialog.AvailabilityDialog(VP(root + '/Maps/bz10k.mob'), None, on_mob_changed=got.append)
    d.npc.setCurrentIndex(d.npc.findData('YCF'))
    d.dlg.setCurrentText('Yc47')
    d.rows[0][0].setCurrentText('q.gz13k.q50bk')
    d._save()
    assert got, d.status.text()
    f, _ = mob_parser.parse_mob_file(root + '/Maps/bz10k.mob')
    cmds = [c.value for x in new_quest._walk(f) if x.name == 'ID_VSS_TRIGER' for c in x.children if c.name == 'ID_VSS_COMMANDS']
    assert 'GSSetVarMax(0,"b.YCF.Yc47",1)' in cmds
    print('ok')
