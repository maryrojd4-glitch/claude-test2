"""Save buttons on a COPY of the game files: edit, save, re-read, check .bak and that nothing else changed."""
import os, shutil, glob, pytest
from PySide6.QtWidgets import QApplication
from conftest import GAME


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def copy(tmp_path):
    if not os.path.isdir(GAME):
        pytest.skip('no game data')
    for sub in ('Maps', 'Res'):
        os.makedirs(tmp_path / sub)
    for f in glob.glob(os.path.join(GAME, 'Maps', 'zone2.*')) + glob.glob(os.path.join(GAME, 'Maps', 'z12q1.*')):
        shutil.copy(f, tmp_path / 'Maps')
    for f in ('database.res', 'figures.res', 'textures.res'):
        shutil.copy(os.path.join(GAME, 'Res', f), tmp_path / 'Res')
    return tmp_path


def _viewport(qapp):
    import viewport
    v = viewport.Viewport()
    v.resize(400, 300)
    return v


def test_save_mob(qapp, copy):
    mob = str(copy / 'Maps' / 'zone2.mob')
    orig = open(mob, 'rb').read()
    v = _viewport(qapp)
    v.load_mob_objects(mob, real_path=mob)
    n0 = len(v.mob_doc.objects)
    v.mob_doc.duplicate_object(v.mob_doc.objects[0])
    v.mob_doc.remove_object(v.mob_doc.objects[1])
    v.mob_doc.remove_object(v.mob_doc.objects[2])
    v._edited()
    assert v.mob_is_dirty()
    v.save_mob()
    assert not v.mob_is_dirty()
    assert open(mob + '.bak', 'rb').read() == orig, '.bak is not the untouched original'
    v2 = _viewport(qapp)
    v2.load_mob_objects(mob, real_path=mob)
    print('objects before/after:', n0, len(v2.mob_doc.objects))
    assert len(v2.mob_doc.objects) == n0 - 1
    # saving again without changes must not alter the file
    b1 = open(mob, 'rb').read()
    v2.save_mob()
    assert open(mob, 'rb').read() == b1


def test_save_mpr(qapp, copy):
    mpr = str(copy / 'Maps' / 'zone2.mpr')
    orig = open(mpr, 'rb').read()
    v = _viewport(qapp)
    v.load_mpr(mpr)
    v.save_mpr()
    new = open(mpr, 'rb').read()
    print('mpr byte-identical after save without edits:', new == orig, len(orig), len(new))
    assert os.path.isfile(mpr + '.bak')
    v2 = _viewport(qapp)
    v2.load_mpr(mpr)       # must load again
    import resfile

    def entries(data):
        import io
        with resfile.ResFile(io.BytesIO(data)) as r:
            out = {}
            for n in r.get_filename_list():
                with r.open(n) as f:
                    out[n] = f.read()
            return out
    a, b = entries(orig), entries(new)
    diff = [n for n in a if a[n] != b.get(n)]
    print('mpr entries:', len(a), 'differ:', diff[:5], 'only in new:', [n for n in b if n not in a][:5])
    assert not diff and set(a) == set(b), 'sector contents changed without edits'


def test_save_mq(qapp, copy):
    from mq_editor import MqEditorDialog
    import mq_file
    mq = str(copy / 'Maps' / 'z12q1.mq')
    orig = open(mq, 'rb').read()
    d = MqEditorDialog(mq)
    d.editors[0].setPlainText(d.editors[0].toPlainText() + '\n#облачный тест')
    row = None
    for r in range(d.table.rowCount()):
        if d.table.item(r, 0).text().startswith('quest') and d.table.item(r, 1).text().startswith('exp'):
            row = r
    assert row is not None
    d.table.item(row, 2).setText('777')
    d._save(None)
    assert open(mq + '.bak', 'rb').read() == orig
    m = mq_file.MqFile.open(mq)
    assert m.get_text(0).endswith('#облачный тест')
    assert m.get_reg().get('quest', 'exp') == 777
    d.close()
    # untouched other texts
    m0 = mq_file.MqFile(orig)
    for i in range(6):
        if i != 0 and i != 5:
            assert m.get_text(i) == m0.get_text(i) if i in mq_file.TEXT_STRINGS else True


def test_save_db(qapp, copy):
    from db_editor import DbEditorDialog
    import resfile
    path = str(copy / 'Res' / 'database.res')

    def entries(p):
        with resfile.ResFile(p) as r:
            out = {}
            for n in r.get_filename_list():
                with r.open(n) as f:
                    out[n] = f.read()
            return out
    before = entries(path)
    orig = open(path, 'rb').read()
    d = DbEditorDialog(path)
    d._changed()
    d._save(None)
    assert open(path + '.bak', 'rb').read() == orig
    after = entries(path)
    diff = [n for n in before if before[n] != after.get(n)]
    print('db entries changed after save without edits:', diff)
    assert not diff
    d.close()
