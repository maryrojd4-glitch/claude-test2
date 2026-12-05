"""Предметы: имена моделей/текстур, тексты, копирование предмета (на копии Res)."""
import os, shutil, pathlib, pytest
from conftest import GAME

FILES = ('database.res', 'figures.res', 'textures.res', 'texts.res')


def _res(tmp_path):
    for f in FILES:
        if not os.path.isfile(os.path.join(GAME, 'Res', f)):
            pytest.skip('no game data')
    d = tmp_path / 'Res'; d.mkdir()
    for f in FILES:
        shutil.copy(os.path.join(GAME, 'Res', f), d / f)
    return d


def test_model_names_cover_most_items():
    import db_store, items_info as I
    p = os.path.join(GAME, 'Res', 'database.res')
    if not os.path.isfile(p):
        pytest.skip('no game data')
    from resfile import ResFile
    with ResFile(os.path.join(GAME, 'Res', 'figures.res')) as r:
        figs = {n.lower() for n in r.get_filename_list()}
    a = db_store.DbArchive(p)
    ok = sum(1 for _i, d in I.list_items(a, 2) if I.model_names(2, d)[0] in figs)
    assert ok >= 35


def test_clone_weapon(tmp_path):
    import db_store, items_info as I
    res = _res(tmp_path)
    a = db_store.DbArchive(str(res / 'database.res'))
    idx = next(i for i, d in I.list_items(a, 2) if d[0] == 'stone axe')
    ni, rep = I.clone_item(a, 2, idx, 'my test axe', display='Мой топор', res_dir=res)
    db = a.dbs['items.idb']
    d = db.row_dict(2, ni)
    assert d[0] == 'my test axe' and d[5] == 6          # новый вид: ax_06
    assert I.read_res(res / 'textures.res', 'ax_06.0.mmp') == I.read_res(res / 'textures.res', 'ax_01.0.mmp')
    assert I.read_res(res / 'figures.res', 'initweax6weapon.fig')
    keys = I.text_keys(I.texts_names(res / 'texts.res'), 2, 'my test axe')
    assert keys and I.read_texts(res / 'texts.res', keys[:1])[keys[0]].startswith('Мой топор')
    a.save()
    b = db_store.DbArchive(str(res / 'database.res'))
    assert any(r[0] == 'my test axe' for _i, r in I.list_items(b, 2))
    with pytest.raises(ValueError):
        I.clone_item(a, 2, idx, 'my test axe', res_dir=res)
