"""Окно «Предметы»: список, модель с текстурой, новый предмет — со скриншотами."""
import os, shutil, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_items_dialog(qapp, tmp_path):
    for f in ('database.res', 'figures.res', 'textures.res', 'texts.res'):
        if not os.path.isfile(os.path.join(GAME, 'Res', f)):
            pytest.skip('no game data')
    (tmp_path / 'Res').mkdir()
    for f in ('database.res', 'figures.res', 'textures.res', 'texts.res'):
        shutil.copy(os.path.join(GAME, 'Res', f), tmp_path / 'Res' / f)
    import items_dialog
    d = items_dialog.ItemsDialog(tmp_path)
    d.show()
    for _ in range(8):
        qapp.processEvents()
    assert d.list.count() == 37
    d.filter.setText('crystal axe')
    assert d.list.count() == 1
    d.list.setCurrentRow(0); d._select()
    for _ in range(8):
        qapp.processEvents()
    assert d.figure is not None and 'ax_05' in d.info.text()
    d.grab().save(os.path.join(SHOTS, 'items_axe.png'))
    d.filter.setText('')
    d.kind.setCurrentIndex(1)
    d.filter.setText('plate')
    d.list.setCurrentRow(0); d._select()
    for _ in range(8):
        qapp.processEvents()
    d.grab().save(os.path.join(SHOTS, 'items_armor.png'))
    d.kind.setCurrentIndex(0); d.filter.setText('crystal axe'); d.list.setCurrentRow(0)
    import items_info as I
    ni, rep = I.clone_item(d.archive, 2, d.current_index(), 'new axe', display='Новый топор', res_dir=tmp_path / 'Res')
    d._changed(); d.rows = I.list_items(d.archive, 2); d.filter.setText('new axe')
    assert d.list.count() == 1
    d.list.setCurrentRow(0); d._select()
    for _ in range(8):
        qapp.processEvents()
    d.grab().save(os.path.join(SHOTS, 'items_new.png'))
    assert 'ax_06' in d.info.text()


def test_items_orient_sheet(qapp, tmp_path):
    """Контактный лист: оружие с поправкой UV и доспехи при поворотах 0/90/180/270 по X (для выбора ориентации)."""
    for f in ('database.res', 'figures.res', 'textures.res', 'texts.res'):
        if not os.path.isfile(os.path.join(GAME, 'Res', f)):
            pytest.skip('no game data')
    (tmp_path / 'Res').mkdir()
    for f in ('database.res', 'figures.res', 'textures.res', 'texts.res'):
        shutil.copy(os.path.join(GAME, 'Res', f), tmp_path / 'Res' / f)
    import items_dialog
    import items_info as I
    from PIL import Image
    from PySide6.QtGui import QImage
    d = items_dialog.ItemsDialog(tmp_path)
    d.resize(1250, 760); d.show()

    def snap(kind, name, rot):
        d.kind.setCurrentIndex(kind); d.filter.setText(name); d.rot = [rot[0] + I.default_rotation(d.bid)[0], rot[1], rot[2]]
        d.list.setCurrentRow(0); d._select()
        for _ in range(6):
            qapp.processEvents()
        q = d.view.grabFramebuffer().scaledToWidth(300)
        q = q.convertToFormat(QImage.Format_RGBA8888)
        return Image.frombytes('RGBA', (q.width(), q.height()), bytes(q.constBits())[:q.width() * q.height() * 4])
    rows = []
    for kind, name in ((0, 'crystal axe'), (0, 'stone sword'), (1, 'gipat low plate'), (1, 'kania medium helm'),
                       (1, 'kania medium boots')):
        row = [snap(kind, name, (a, 0, 0)) for a in (0, 90, 180, 270)] if kind == 1 else [snap(kind, name, (0, 0, 0))]
        rows.append(row)
    W = 300 * 4; H = sum(r[0].height for r in rows)
    sheet = Image.new('RGBA', (W, H)); y = 0
    for r in rows:
        for i, im in enumerate(r):
            sheet.paste(im, (i * 300, y))
        y += r[0].height
    sheet.save(os.path.join(SHOTS, 'items_orient.png'))
    d.kind.setCurrentIndex(0); d.filter.setText('stone sword'); d.rot = [0, 0, 0]
    d.list.setCurrentRow(0); d._select()
    base, tris = d._uv_images()
    assert base is not None and tris
