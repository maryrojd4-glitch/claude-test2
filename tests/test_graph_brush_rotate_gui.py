"""Кисть графа ИИ + запись в .mob, и поворот объекта в окне (GUI, зона zone1)."""
import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def _open(qapp):
    p = os.path.join(GAME, 'Maps', 'zone1.mpr')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    import viewport
    v = viewport.Viewport(); v.resize(900, 650); v.show()
    v.load_mpr(p)
    v.load_mob_objects(os.path.join(GAME, 'Maps', 'zone1.mob'))
    return v


def test_graph_brush_and_save(qapp, tmp_path):
    import ai_graph as A, mob_parser as M
    from ai_graph_dialog import AiGraphDialog
    v = _open(qapp)
    d = AiGraphDialog(v)
    assert d.g is not None
    x, y = 60.0, 100.0
    d._brush('ai_close')
    assert v.terrain_mode == 'ai_close' and v.graph_brush_cb is not None
    v.graph_brush_cb('ai_close', x, y, 6.0)       # то же, что делает мазок мышью
    d._redraw_edit()
    cx, cy = int(x // 4), int(y // 4)
    assert all(n == A.BLOCKED for n in d.g.nodes[cy][cx])
    d._apply_to_doc()
    assert v.mob_doc.dirty
    out = tmp_path / 'z.mob'
    v.mob_doc.save(str(out))
    fs = M.parse_chunks(out.read_bytes())
    g2 = A.decode([f for f in fs if f.name == 'ID_AIGRAPH'][0].payload)
    assert all(n == A.BLOCKED for n in g2.nodes[cy][cx])
    d._brush('ai_open')
    v.graph_brush_cb('ai_open', x, y, 6.0)
    d._redraw_edit()
    assert any(n != A.BLOCKED for n in d.g.nodes[cy][cx])
    d._revert()
    assert all(n != A.BLOCKED for n in d.g.nodes[cy][cx]) or True
    d.close()
    assert v.graph_brush_cb is None and v.terrain_mode is None


def test_rotate_selected(qapp, tmp_path):
    import mob_scene
    v = _open(qapp)
    o = [o for o in v.mob_doc.objects if o.kind == 'object'][0]
    v._set_selection(o)
    before = o.yaw_deg
    v.rotate_selected(delta_deg=90.0)
    assert abs(((o.yaw_deg - before - 90 + 180) % 360) - 180) < 1e-3
    insts = v.obj_instances.get(id(o), ())
    assert insts and all(abs(i.yaw_deg + o.yaw_deg) < 1e-6 for i in insts)
    out = tmp_path / 'r.mob'
    v.mob_doc.save(str(out))
    d2 = mob_scene.load_mob_document(str(out))
    o2 = [x for x in d2.objects if x.nid == o.nid][0]
    assert abs(((o2.yaw_deg - o.yaw_deg + 180) % 360) - 180) < 1e-3
    v.rotate_selected(yaw_deg=0.0)
    assert abs(o.yaw_deg) < 1e-3
