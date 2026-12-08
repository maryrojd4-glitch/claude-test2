"""Генератор AI-графа (без объектов и воды) против оригинального графа карты игры.

Порог намеренно мягкий: фиксирует ТЕКУЩЕЕ состояние (≈70–80 % совпавших весов на bz10k),
а не «граф готов». Объекты учитываются по габаритным коробкам частей модели, но неточно.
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
    prox = B.object_proxies(os.path.join(GAME, 'Maps', 'bz10k.mob'), os.path.join(GAME, 'Res', 'figures.res'))
    assert len(prox) > 100
    q, qh = B.build_quality(mpr, tc, proxies=prox)
    L = 3
    w, packed = B.build_layer(q[L], B.edge_costs(q[L], qh, mpr.max_z, L), g.w, g.h)
    ref = np.array([[g.nodes[L * g.h + y][x] for x in range(g.w)] for y in range(g.h)], dtype=np.int64)
    ref = np.where(ref == 65535, -1, ref)
    assert abs((w < 0).mean() - (ref < 0).mean()) < 0.05
    assert (w == ref).mean() > 0.65
    import struct
    ok = 0
    for y in range(g.h):
        raw = b''.join(struct.pack('<H', v) for v in g.nib[L * g.h + y])
        ok += sum(raw[x] == packed[(x, y)] for x in range(g.w))
    assert ok > 0.85 * g.w * g.h        # позиции представителей клеток (сейчас ~93 %)


def test_component_labels_match_original_val():
    import os
    import numpy as np
    g_dir = os.environ.get('GAME_DIR')
    if not g_dir or not os.path.isfile(os.path.join(g_dir, 'Maps', 'zone1.mob')):
        return
    import ai_graph as A
    import mob_parser as M
    f, _ = M.parse_mob_file(os.path.join(g_dir, 'Maps', 'zone1.mob'))
    g = A.decode([x for x in f if x.name == 'ID_AIGRAPH'][0].payload)
    for L in (0, 3, 7):
        mine = np.array(A.component_labels(g, L))
        orig = np.array([g.val[L * g.h + y] for y in range(g.h)])
        assert (mine == orig).mean() > 0.99
