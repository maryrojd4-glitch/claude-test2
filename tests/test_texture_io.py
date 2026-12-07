import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import numpy as np
from PIL import Image
import texture_io as T


def _img(alpha=False):
    y, x = np.mgrid[0:32, 0:64]
    a = np.stack([x * 4, y * 8, (x + y) * 2, np.full_like(x, 255) if not alpha else (x * 4)], -1).astype(np.uint8)
    return Image.fromarray(a, 'RGBA')


def test_round_trips(tmp_path):
    im = _img()
    base = str(tmp_path / 't')
    T.export_all(im, base)
    ref = np.asarray(im, dtype=int)
    for ext, tol in (('png', 0), ('mmp', 0), ('dds', 24)):
        back = np.asarray(T.load_image('%s.%s' % (base, ext)), dtype=int)
        assert back.shape == ref.shape
        assert np.abs(back[..., :3] - ref[..., :3]).mean() <= max(tol, 0.01)


def test_dds_alpha_is_uncompressed(tmp_path):
    im = _img(alpha=True)
    p = str(tmp_path / 'a.dds')
    T.save_image(im, p)
    back = np.asarray(T.load_image(p), dtype=int)
    assert np.array_equal(back, np.asarray(im, dtype=int))


def test_dds_dxt1_has_mips_and_header(tmp_path):
    d = T.dds_bytes(_img(), 'dxt1')
    assert d[:4] == b'DDS ' and d[84:88] == b'DXT1'
    import struct
    assert struct.unpack_from('<I', d, 28)[0] >= 4
