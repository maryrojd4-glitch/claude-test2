"""Заголовок FIG8: границы относительно центра, как в играх (иначе рамка выбора/коллизии сдвинута)."""
import os, pytest
from conftest import GAME


def test_header_convention_on_original_models():
    import fig_parser, mob_scene, model_io
    from resfile import ResFile
    p = os.path.join(GAME, 'Res', 'figures.res')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    res = ResFile(p)
    n = 0
    for t in ('nafltr59', 'stst57', 'stbuho3', 'stst15'):
        for data, name, off in (mob_scene.resolve_model_parts(t, res, None) or []):
            if data[:4] != b'FIG8':
                continue
            a = fig_parser.parse(data)
            b = fig_parser.parse(model_io.fix_header_bounds(data))
            for i in range(8):
                for u, v in ((a.center[i], b.center[i]), (a.fmin[i], b.fmin[i]), (a.fmax[i], b.fmax[i])):
                    assert max(abs(x - y) for x, y in zip(u, v)) < 0.05, (t, name, i)
            n += 1
    assert n >= 8
