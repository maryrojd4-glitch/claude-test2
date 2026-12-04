import os, shutil, sys, tempfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import pytest
from PySide6.QtWidgets import QApplication
import exit_dialog, zone_exits, briefing_zone

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


class Doc:
    def __init__(self, p): self.path = p


class Sig:
    def emit(self, *a): pass


class VP:
    terrain = object(); pick_callback = None; statusChanged = Sig()
    def __init__(self, p): self.mob_doc = Doc(p); self.shown = None
    def set_zone_exits(self, r): self.shown = r


@pytest.mark.skipif(not os.path.isfile(GAME + '/Maps/zone1.mob'), reason='нет данных игры')
def test_exit_dialog():
    app = QApplication.instance() or QApplication([])
    root = tempfile.mkdtemp(); os.makedirs(root + '/Maps'); os.makedirs(root + '/Res')
    shutil.copy(GAME + '/Maps/zone1.mob', root + '/Maps/zone1.mob')
    shutil.copy(GAME + '/Res/texts.res', root + '/Res/texts.res')
    vp = VP(root + '/Maps/zone1.mob')
    d = exit_dialog.ExitDialog(vp, 'exit')
    assert d.zone == 'gz1g'
    d.to.setCurrentIndex(d.to.findData('bz1g'))
    d._pick('deploy'); vp.pick_callback(10, 10); vp.pick_callback(14, 12)
    d._pick('remove'); vp.pick_callback(20, 20); vp.pick_callback(30, 25)
    d._save()
    assert 'Записано' in d.status.text(), d.status.text()
    t = briefing_zone._text_of(root + '/Res/texts.res', 'map.txt')
    e = zone_exits.list_exits(t, 'gz1g')[-1]
    assert e['to'] == 'bz1g' and e['remove'] == (20.0, 20.0, 30.0, 25.0) and e['deploy'] == (10.0, 10.0, 14.0, 12.0), e
    d2 = exit_dialog.ExitDialog(vp, 'entrance')
    d2._pick('deploy'); vp.pick_callback(60, 60); vp.pick_callback(65, 64)
    d2._save(); assert 'Записано' in d2.status.text(), d2.status.text()
    print('ok')
