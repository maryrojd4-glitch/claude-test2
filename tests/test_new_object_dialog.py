"""The "Новый объект из .obj" window end to end on a copy of the game: add the flower, place it, save, reload."""
import os, glob, shutil, pytest
from PySide6.QtWidgets import QApplication, QMessageBox
from conftest import GAME, ROOT

SHOTS = os.environ.get('SHOT_DIR', '/tmp/shots')
os.makedirs(SHOTS, exist_ok=True)


@pytest.fixture(scope='session')
def qapp():
    return QApplication.instance() or QApplication([])


def test_dialog_adds_and_places_flower(qapp, tmp_path, monkeypatch):
    if not os.path.isdir(GAME):
        pytest.skip('no game data')
    for sub in ('Maps', 'Res'):
        os.makedirs(tmp_path / sub)
    for f in glob.glob(os.path.join(GAME, 'Maps', 'zone1.*')):
        shutil.copy(f, tmp_path / 'Maps')
    for f in glob.glob(os.path.join(GAME, 'Res', '*')):
        name = os.path.basename(f)
        if name in ('figures.res', 'textures.res'):
            shutil.copy(f, tmp_path / 'Res')
        else:
            os.symlink(f, tmp_path / 'Res' / name)
    monkeypatch.setattr(QMessageBox, 'warning', staticmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError(a[2]))))

    import viewport
    from new_object_dialog import NewObjectDialog
    v = viewport.Viewport()
    v.resize(900, 650)
    v.show()
    mob = str(tmp_path / 'Maps' / 'zone1.mob')
    v.load_mpr(str(tmp_path / 'Maps' / 'zone1.mpr'))
    v.load_mob_objects(mob, real_path=mob)
    n0 = len(v.mob_doc.objects)

    d = NewObjectDialog(v)
    d.obj_edit.setText(os.path.join(ROOT, 'assets', 'Flowers001', 'obj', 'Flor001.obj'))
    d.tex_edit.setText(os.path.join(ROOT, 'assets', 'Flowers001', 'Texture', 'Flor001.png'))
    d.name_edit.setText('flor001')
    d.height.setValue(0.7)
    d.show()
    v.target = [57.0, 0.0, 135.0]
    d._add()
    print('note:', d.note.text())
    d.grab().save(os.path.join(SHOTS, 'dlg_newobj.png'))
    assert len(v.mob_doc.objects) == n0 + 1
    new = [o for o in v.mob_doc.objects if o.template == 'flor001']
    assert len(new) == 1 and new[0].primary_texture == 'flor001'
    inst = v.obj_instances.get(id(new[0])) or v.obj_instances.get(new[0]) or \
        [f for f in v.figures if getattr(f, 'scene_obj', None) is new[0]]
    assert inst, 'new model was not drawn'
    i = inst[0]
    v.target = [i.x, i.y + 0.3, i.z]
    v.distance, v.pitch, v.yaw = 2.2, 25, 30
    v.update()
    for _ in range(8):
        qapp.processEvents()
    v.grabFramebuffer().save(os.path.join(SHOTS, 'newobj_in_scene.png'))

    v.save_mob()
    v2 = viewport.Viewport()
    v2.resize(400, 300)
    v2.load_mob_objects(mob, real_path=mob)
    assert [o for o in v2.mob_doc.objects if o.template == 'flor001'], 'flower missing after save and reload'
    # a second add with the same name must be refused, not overwrite
    d2 = NewObjectDialog(v)
    d2.obj_edit.setText(d.obj_edit.text()); d2.name_edit.setText('flor001')
    with pytest.raises(AssertionError):
        d2._add()
    assert os.path.isfile(str(tmp_path / 'Res' / 'figures.res.bak'))
