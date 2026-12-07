import os, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME


def test_filter(tmp_path):
    app = QApplication.instance() or QApplication([])
    p = os.path.join(GAME, 'Maps', 'bz10k.mpr')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    import viewport
    from object_filter_dialog import ObjectFilterDialog
    v = viewport.Viewport(); v.resize(400, 300); v.show()
    v.load_mpr(p)
    v.load_mob_objects(os.path.join(GAME, 'Maps', 'bz10k.mob'))
    total = sum(len(i) for i in v.obj_instances.values())
    d = ObjectFilterDialog(v)
    assert 'Показано объектов: %d' % total == d.info.text()
    first = next(iter(d.boxes))
    d._only()
    only = int(d.info.text().split(': ')[1])
    assert 0 < only <= total
    d.search.setText('zzzz_no_such')
    assert d.info.text().endswith(': 0')
    d.close()
    assert not any(i.hidden for ii in v.obj_instances.values() for i in ii)
