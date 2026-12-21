import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import ai_graph as A, ai_graph_edit as E, mob_parser as M


def _g():
    p = os.path.join(os.environ.get('GAME_DIR') or '/home/claude/work/dl/game', 'Maps', 'zone1.mob')
    if not os.path.exists(p):
        return None
    fs = M.parse_chunks(open(p, 'rb').read())
    return A.decode([f for f in fs if f.name == 'ID_AIGRAPH'][0].payload)


def test_close_then_roundtrip():
    g = _g()
    if g is None:
        return
    cells = E.cells_in_circle(60, 60, 6, g.w, g.h)
    assert cells
    E.close_cells(g, range(8), cells)
    for L in range(8):
        for cx, cy in cells:
            assert all(v == A.BLOCKED for v in g.nodes[L * g.h + cy][cx])
            for d, (dx, dy) in enumerate(E.DELTA):
                n = (cx + dx, cy + dy)
                if 0 <= n[0] < g.w and 0 <= n[1] < g.h:
                    assert g.nodes[L * g.h + n[1]][n[0]][E.OPP[d]] == A.BLOCKED
    E.refresh_labels(g, range(8))
    g2 = A.decode(A.encode(g))
    assert g2.nodes == g.nodes and g2.val == g.val


def test_open_restores_passability():
    g = _g()
    if g is None:
        return
    cells = E.cells_in_circle(60, 60, 6, g.w, g.h)
    E.close_cells(g, [0], cells)
    E.open_cells(g, [0], cells)
    for cx, cy in cells:
        assert sum(v != A.BLOCKED for v in g.nodes[cy][cx]) >= 4
    # соседи вне круга снова могут пройти внутрь
    cx, cy = cells[0]
    assert any(v != A.BLOCKED for v in g.nodes[cy][cx])
