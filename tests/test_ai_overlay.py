import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import numpy as np
import ai_overlay as O


def test_colors_and_diff():
    a = np.full((4, 5, 8), 100, np.int32)
    a[0, 0] = -1                      # клетка закрыта целиком
    a[1, 1, :3] = -1                  # частично
    b = a.copy()
    b[2, 2, 0] = -1                   # закрыто только во втором
    b[0, 0] = 100                     # открыто только в первом-закрытом -> «только в оригинале»
    b[3, 3, 0] = 200                  # другая цена
    c = O.colors_single(a)
    assert tuple(c[0, 0][:3]) == (0.9, 0.1, 0.1) and c[1, 1][0] > 0.9 and c[3, 3][1] > 0.3
    d = O.colors_diff(a, b)
    assert d[0, 0][2] == np.float32(1.0) and d[0, 0][0] < 0.3        # синий
    assert d[2, 2][0] == np.float32(1.0) and d[2, 2][2] < 0.3        # красный
    assert d[3, 3][3] > 0 and d[3, 4][3] == 0
    s = O.stats(a, b)
    assert 0 < s['same_blocked_state'] < 1


def test_real_graph_roundtrip():
    game = os.environ.get('GAME_DIR')
    if not game or not os.path.exists(os.path.join(game, 'Maps', 'bz10k.mob')):
        return
    import ai_graph as A
    import mob_parser as M
    fs = M.parse_chunks(open(os.path.join(game, 'Maps', 'bz10k.mob'), 'rb').read())
    g = A.decode([f for f in fs if f.name == 'ID_AIGRAPH'][0].payload)
    arr = O.to_array(g)
    assert arr.shape == (8, g.h, g.w, 8)
    assert (arr < 0).any() and (arr >= 0).any()
    assert O.colors_single(arr[3]).shape == (g.h, g.w, 4)
