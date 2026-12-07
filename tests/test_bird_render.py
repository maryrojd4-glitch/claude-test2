"""Как выглядит шаблон unmobi (нигде не используется в оригинальных зонах): подмена unmocu->unmobi в копии zone20."""
import os, shutil, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.mark.parametrize('tmpl', ['unmobi', 'unmoun', 'unmowi'])
def test_swap(tmp_path, tmpl):
    app = QApplication.instance() or QApplication([])
    src = os.path.join(GAME, 'Maps', 'zone20')
    if not os.path.isfile(src + '.mob'):
        pytest.skip('no game data')
    for ext in ('mpr', 'mob'):
        shutil.copy(src + '.' + ext, tmp_path / ('zone20.' + ext))
    for f in os.listdir(os.path.join(GAME, 'Maps')):
        if f.startswith('zone20') and f.endswith('.sec'):
            shutil.copy(os.path.join(GAME, 'Maps', f), tmp_path / f)
    d = (tmp_path / 'zone20.mob').read_bytes()
    assert b'unmocu' in d
    (tmp_path / 'zone20.mob').write_bytes(d.replace(b'unmocu', tmpl.encode()))
    import viewport
    v = viewport.Viewport(); v.resize(600, 450); v.show()
    v.load_mpr(str(tmp_path / 'zone20.mpr'))
    v.load_mob_objects(str(tmp_path / 'zone20.mob'), os.path.join(GAME, 'Res', 'figures.res'))
    v.target = [80, v.terrain.height_at_world(80, 59) + 1.5, 59]
    v.distance, v.pitch, v.yaw = 7, 15, 30
    for _ in range(10):
        app.processEvents()
    v.grabFramebuffer().save(os.path.join(SHOTS, 'swap_%s.png' % tmpl))
