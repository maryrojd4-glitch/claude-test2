import os, shutil, sys, tempfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import pytest
from PySide6.QtWidgets import QApplication
import dialogs_dialog, mq_struct

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


@pytest.mark.skipif(not os.path.isfile(GAME + '/Res/texts.res'), reason='нет данных игры')
def test_dialogs():
    app = QApplication.instance() or QApplication([])
    root = tempfile.mkdtemp(); shutil.copy(GAME + '/Res/texts.res', root + '/texts.res')
    d = dialogs_dialog.DialogsDialog(root + '/texts.res', ['Elder'])
    assert len(d.entries) > 250
    assert 'briefing s24' in d.entries
    text = d._read('briefing s24')
    t, steps = mq_struct.parse_briefing(text.replace('\r\n', '\n'))
    assert mq_struct.format_briefing(t, steps) == text.replace('\r\n', '\n')   # правка не портит нетронутое
    d._write('briefing mytalk1', 'Мой диалог\r\n#show Hero 1\r\n#phrase Hero  1\r\nПривет\r\n')
    d._load()
    assert d.entries['briefing mytalk1'] == 'Мой диалог'
    t = dialogs_dialog.calibration_text('Elder')
    tt, st = mq_struct.parse_briefing(t.replace('\r\n', '\n'))
    assert sum(1 for x in st if x.cmd == 'phrase') == 12 + 64 and mq_struct.format_briefing(tt, st) == t.replace('\r\n', '\n')
    print('ok')
