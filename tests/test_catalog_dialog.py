"""Окно «Зоны: подземелье и глобус»: список, превращение зоны в подземелье, запись в texts.res копии."""
import os, shutil, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_catalog_dialog(qapp, tmp_path):
    src = os.path.join(GAME, 'Res', 'texts.res')
    if not os.path.isfile(src):
        pytest.skip('no game data')
    shutil.copy(src, tmp_path / 'texts.res')
    import catalog_dialog, zone_catalog as C, briefing_zone
    d = catalog_dialog.CatalogDialog(texts_path=tmp_path / 'texts.res')
    assert d.table.rowCount() >= 80
    row = next(r for r in range(d.table.rowCount()) if d.table.item(r, 0).text() == 'gz1g')
    d.table.setCurrentCell(row, 0)
    assert not d.cave.isChecked()
    d.cave.setChecked(True)
    d.figure.setCurrentText('ingm102')
    d.pos[0].setValue(1.25)
    d._save()
    t = briefing_zone._text_of(str(tmp_path / 'texts.res'), 'map.txt')
    p = C.get_props(t, 'gz1g')
    assert p['sky'] == ['cave'] and p['weather'] == ['none'] and p['figure'] == ['ingm102']
    assert p['position'][0].split()[0] == '1.25'
    assert (tmp_path / 'texts.res.bak').exists()
