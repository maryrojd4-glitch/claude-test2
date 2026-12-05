"""Карта острова: чтение/запись A1RGB5, рисование границы, сохранение в копию textures.res."""
import os, shutil, pytest
from conftest import GAME


def _res(tmp_path):
    p = os.path.join(GAME, 'Res', 'textures.res')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    shutil.copy(p, tmp_path / 'textures.res')
    return tmp_path / 'textures.res'


def test_roundtrip_and_border(tmp_path):
    import globe_map as G, items_info as I, mmp_parser
    res = _res(tmp_path)
    img, fmt = G.load(res, 'gipatmap')
    assert fmt == 'a1rgb5' and img.size == (512, 512)
    orig = I.read_res(res, 'gipatmap.mmp')
    again = mmp_parser.parse(G.build_mmp(orig, img)).rgba_mip0()
    assert again[2] == img.tobytes()                       # без правок пиксели совпадают бит в бит
    clean, _ = G.load(res, 'gipatmapg')
    new = G.draw_border(img, [(300, 300), (400, 300), (400, 380)])
    r, g, b, _a = new.getpixel((350, 300))
    assert r > 200 and g > 180 and b < 80                  # жёлтая линия
    G.save(res, 'gipat', new)
    assert (tmp_path / 'textures.res.bak').exists()
    back, _ = G.load(res, 'gipatmap')
    # запись квантует цвет до 5 бит, поэтому сравниваем с тем, что даёт упаковка
    q = mmp_parser.parse(G.build_mmp(orig, new)).rgba_mip0()[2]
    assert back.tobytes() == q
    assert back.getpixel((350, 300))[0] > 200
    assert I.read_res(res, 'gipatmapg.mmp')                # соседние записи на месте


def test_points_and_affine():
    import globe_map as G, briefing_zone
    p = os.path.join(GAME, 'Res', 'texts.res')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    pts = G.parse_points(briefing_zone._text_of(p, 'map.txt'), 'gipat')
    names = {x[0] for x in pts}
    assert 'зона gz1g' in names and 'квест q0g' in names and len(pts) > 50
    aff = G.solve_affine([((-2.37, 0.12), (65, 230)), ((-0.617, -0.214), (200, 260))])
    px, py = G.to_pixel(aff, -1.0, 0.0)
    x, y = G.to_world(aff, px, py)
    assert abs(x + 1.0) < 1e-9 and abs(y) < 1e-9
    with pytest.raises(ValueError):
        G.solve_affine([((1, 2), (5, 6)), ((1, 3), (7, 9))])
