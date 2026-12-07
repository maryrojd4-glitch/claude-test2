import os, sys, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import numpy as np


def _game():
    g = os.environ.get('GAME_DIR')
    if not g or not os.path.isfile(os.path.join(g, 'Res', 'textures.res')):
        pytest.skip('no game data')
    return g


def test_minimap_matches_original_zone1():
    g = _game()
    import minimap, mpr_parser, texture_io
    from resfile import ResFile
    m = mpr_parser.parse(os.path.join(g, 'Maps', 'zone1.mpr'))
    r = ResFile(os.path.join(g, 'Res', 'textures.res'))
    try:
        im = minimap.render(m, r)
    finally:
        r.close()
    r = ResFile(os.path.join(g, 'Res', 'textures.res'))
    try:
        orig = texture_io.mmp_to_image(r.open('zone1map.mmp').read()).convert('RGB')
    finally:
        r.close()
    assert im.size == (256, 256)
    a = np.asarray(im, float)[:192].mean(2); b = np.asarray(orig, float)[:192].mean(2)
    assert np.corrcoef(a.ravel(), b.ravel())[0, 1] > 0.65
    assert np.asarray(im)[200:].max() == 0          # ниже содержимого — чёрное, как в оригинале
