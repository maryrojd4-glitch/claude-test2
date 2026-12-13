"""Ребро пути к новой брифинг-зоне должно быть на том же острове, что и внешняя зона (раньше всегда было «ingos»)."""
import os, sys, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
from conftest import GAME


def test_edge_island_follows_outer_zone(tmp_path):
    if not os.path.isdir(GAME):
        pytest.skip('no game data')
    import briefing_zone as B
    B.clone_briefing_zone(GAME, str(tmp_path), 'bz1g', 'bz21g', 'T', dict(outer='gz1g', outer_exit=3,
                          deploy='68.5 129 74.5 135'.split(), remove='69 138.2 74.5 141.5'.split()))
    t = B._text_of(str(tmp_path / 'Res' / 'texts.res'), 'map.txt')
    blk = ''.join(B.split_zone_block(t, 'gz1g_bz21g')[2])
    assert '#zone gz1g_bz21g gipat edge' in blk
    assert 'ingos' not in blk
