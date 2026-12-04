import os, shutil, sys, tempfile
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import pytest
from PySide6.QtWidgets import QApplication
import effects_dialog, effects_info

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


@pytest.mark.skipif(not os.path.isfile(GAME + '/Res/textures.res'), reason='нет данных игры')
def test_effects():
    app = QApplication.instance() or QApplication([])
    sp = effects_info.spells_list(GAME + '/Res/database.res')
    assert len(sp) == 42 and sp[0]['code'] == 'arrow'
    names = effects_info.texture_names(GAME + '/Res/textures.res')
    assert 'firesmoke' in effects_info.candidates('arrow', names)
    assert 'lightning' in effects_info.candidates('lightning', names)
    root = tempfile.mkdtemp(); os.makedirs(root + '/Res')
    for r in ('textures.res', 'database.res'):
        shutil.copy(GAME + '/Res/' + r, root + '/Res/' + r)
    d = effects_dialog.EffectsDialog(root)
    d.list.setCurrentRow(1)
    assert d.sheet is not None and d.tex.count() > 1
    d._tick()
    assert d.icon.pixmap() is not None and not d.icon.pixmap().isNull()
    pt = effects_info.particle_types(GAME + '/Maps')
    assert pt[0x2001]['count'] > 100, {hex(k): v['count'] for k, v in pt.items() if k}
    import mmp_parser
    from resfile import ResFile
    r = ResFile(GAME + '/Res/textures.res'); m = mmp_parser.parse(r.open('spell0000.mmp').read()); r.close()
    w, h, px = m.rgba_mip0(); assert any(px[i] for i in range(3, len(px), 4)) and len(px) == 64 * 64 * 4
    print('ok')
