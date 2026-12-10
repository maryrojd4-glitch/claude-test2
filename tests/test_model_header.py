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


def test_bounds_ignore_padding_vertices():
    """A part far from its origin must get a box around its real vertices, not one stretched to (0,0,0) by the padding."""
    import eiconv_build, model_io, fig_parser
    pos = [(10.0, 20.0, 5.0), (11.0, 20.0, 5.0), (10.0, 20.5, 6.0)]     # 3 vertices -> padded to 4
    fig = eiconv_build.build_figure(pos, [(0.0, 0.0)], [[(0, 0), (1, 0), (2, 0)]], 0, 0, 'wallx')
    data = model_io._fig_bytes(fig, '_raw_uv_')
    f = fig_parser.parse(data, 'wallx')
    lo = [f.center[0][k] + f.fmin[0][k] for k in range(3)]
    hi = [f.center[0][k] + f.fmax[0][k] for k in range(3)]
    assert all(abs(a - b) < 1e-4 for a, b in zip(lo, (10.0, 20.0, 5.0))), lo
    assert all(abs(a - b) < 1e-4 for a, b in zip(hi, (11.0, 20.5, 6.0))), hi
