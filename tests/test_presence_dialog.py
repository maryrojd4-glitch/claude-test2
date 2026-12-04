import os, shutil, sys, tempfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import pytest
from PySide6.QtWidgets import QApplication
import presence_dialog, npc_presence

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


class Doc:
    def __init__(self, p): self.path = p


class VP:
    def __init__(self, p): self.mob_doc = Doc(p)
    def mob_is_dirty(self): return False


@pytest.mark.skipif(not os.path.isfile(GAME + '/Maps/bz13h.mob'), reason='нет данных игры')
def test_presence():
    app = QApplication.instance() or QApplication([])
    root = tempfile.mkdtemp(); shutil.copy(GAME + '/Maps/bz13h.mob', root + '/bz13h.mob')
    got = []
    d = presence_dialog.PresenceDialog(VP(root + '/bz13h.mob'), None, on_mob_changed=got.append)
    d.npc.setCurrentIndex(d.npc.findData('Nalo'))
    d.rows[0][0].setCurrentText('q.gz13k.q50bk')
    n0 = len(npc_presence.presence_rules(root + '/bz13h.mob'))
    d._save()
    assert got and len(npc_presence.presence_rules(root + '/bz13h.mob')) == n0 + 1, d.status.text()
    print('ok')
