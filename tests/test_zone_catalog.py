"""map.txt: подземелья (#sky cave), погода, фигура/позиция на глобусе."""
import os, pytest
from conftest import GAME


def _text():
    p = os.path.join(GAME, 'Res', 'texts.res')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    import briefing_zone
    return briefing_zone._text_of(p, 'map.txt')


def test_caves_listed():
    import zone_catalog as C
    info = C.all_zone_info(_text())
    caves = {z[0] for z in info if z[3] == 'cave'}
    assert {'gz5g', 'gz10g', 'gz14k', 'gz16h', 'gz20g', 'bz7g', 'bz11k'} <= caves
    assert len(caves) == 9


def test_set_and_roundtrip():
    import zone_catalog as C
    t = _text()
    t2 = C.set_cave(t, 'gz1g', True)
    p = C.get_props(t2, 'gz1g')
    assert p['sky'] == ['cave'] and p['weather'] == ['none']
    assert p['position'] == C.get_props(t, 'gz1g')['position']        # прочее не тронуто
    t3 = C.set_cave(t2, 'gz1g', False)
    assert C.get_props(t3, 'gz1g').get('sky') is None
    t4 = C.set_globe(t, 'gz1g', 'ingm102', (1.5, -0.25, 0.8))
    p = C.get_props(t4, 'gz1g')
    assert p['figure'] == ['ingm102'] and p['position'] == ['1.5 -0.25 0.8']
    # ровно эти строки отличаются, остальной текст идентичен
    a, b = t.splitlines(), t4.splitlines()
    assert len(a) == len(b) and sum(1 for x, y in zip(a, b) if x != y) == 2
    for z in ('gz5g', 'bz1g'):
        assert C.get_props(t4, z) == C.get_props(t, z)
