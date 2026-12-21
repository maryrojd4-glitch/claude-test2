import os, shutil, sys, tempfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
from PySide6.QtWidgets import QApplication
import quest_dialog, new_quest, mob_parser, eidb_schema
from resfile import ResFile

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


class Doc:
    def __init__(self, p): self.path = p; self.dirty = False


class VP:
    terrain = object()
    pick_callback = None
    def __init__(self, p): self.mob_doc = Doc(p)
    def mob_is_dirty(self): return False


import pytest

@pytest.mark.skipif(not os.path.isfile(GAME + '/Maps/zone1.mob'), reason='нет данных игры')
def test_dialog():
    app = QApplication.instance() or QApplication([])
    root = tempfile.mkdtemp()
    os.makedirs(root + '/Maps'); os.makedirs(root + '/Res')
    shutil.copy(GAME + '/Maps/zone1.mob', root + '/Maps/zone1.mob')
    for r in ('texts.res', 'database.res'):
        shutil.copy(GAME + '/Res/' + r, root + '/Res/' + r)
    vp = VP(root + '/Maps/zone1.mob')
    reloaded = []
    d = quest_dialog.QuestDialog(vp, None, on_mob_changed=reloaded.append)
    assert d.zone.text() == 'gz1g', d.zone.text()
    d._pick(); assert vp.pick_callback is not None
    vp.pick_callback(72.04, 140.0)
    assert d.spot == (72.0, 140.0)
    d._save_script(); assert reloaded, d.status.text()
    d._save_script(); assert 'уже есть' in d.status.text()
    d._save_texts(); assert 'записаны' in d.status.text(), d.status.text()
    d._save_db(); assert 'записана' in d.status.text(), d.status.text()
    import mob_script_text as T, quest_script
    txt, _ = T.read_text(open(root + '/Maps/zone1.mob', 'rb').read())
    assert quest_script.has_quest(txt, 'q99g')       # скрипты - в текстовом чанке, а не в VSS
    r = ResFile(root + '/Res/texts.res'); assert b'#quest q99g' in r.open('map.txt').read(); r.close()
    print('ok')


if __name__ == '__main__':
    test_dialog()
