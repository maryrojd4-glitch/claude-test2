"""Генератор AI-графа (без объектов и воды) против оригинального графа карты игры.

Порог намеренно мягкий: фиксирует ТЕКУЩЕЕ состояние (≈70–80 % совпавших весов на bz10k),
а не «граф готов». Объекты и вода пока не учитываются.
"""
import os
import numpy as np
import pytest
from conftest import GAME


def test_graph_vs_original():
    import mpr_parser, mob_parser as M, ai_graph as A, ai_graph_build as B
    p = os.path.join(GAME, 'Maps', 'bz10k.mpr')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    mpr = mpr_parser.parse(p)
    fs = M.parse_chunks(open(os.path.join(GAME, 'Maps', 'bz10k.mob'), 'rb').read())
    g = A.decode([f for f in fs if f.name == 'ID_AIGRAPH'][0].payload)
    tc = B.traversal_costs_from_game(os.path.join(GAME, 'Res', 'aiinfo.res'))
    q, qh = B.build_quality(mpr, tc)
    L = 3
    w, _ = B.build_layer(q[L], B.edge_costs(q[L], qh, mpr.max_z, L), g.w, g.h)
    ref = np.array([[g.nodes[L * g.h + y][x] for x in range(g.w)] for y in range(g.h)], dtype=np.int64)
    ref = np.where(ref == 65535, -1, ref)
    assert abs((w < 0).mean() - (ref < 0).mean()) < 0.05
    assert (w == ref).mean() > 0.65
