"""Предметы (items.idb): оружие, доспехи, быстрые/квестовые/прочие — имя, модель, текстура, тексты.

Подтверждено на данных игры (35 из 37 видов оружия и 162 из 192 доспехов; остальные — без модели TTI=-1 или без
варианта текстуры):
  модель предмета   = figures.res / init<we|ar><код типа><TTI><weapon|armor>.fig
  текстура предмета = textures.res / <код типа>_<TTI:02d>.<TTI2>.mmp
  код типа: axe ax, bow bw, crossbow cb, dagger dg, hammer hm, spear sp, sword sw,
            helm hl, plate pl, leggings lg, shirt sh, pants pt, boots bt, gloves gl.
Внутреннее имя (колонка Name) — то, по чему предмет вставляют в награду квеста / лут.
Тексты: texts.res, ключ '<weapon|armor> <имя_с_подчёркиваниями> <материал>' (cp1251: 1-я строка — название,
остальное — описание), у быстрых 'qitem', квестовых 'questitem', прочих 'litem'."""
import copy
import re

import db_store
import new_object
from resfile import ResFile

KINDS = [  # (block id, русское имя, префикс текста, префикс модели, суффикс модели)
    (2, 'Оружие', 'weapon', 'we', 'weapon'),
    (3, 'Доспехи', 'armor', 'ar', 'armor'),
    (4, 'Быстрые предметы', 'qitem', None, None),
    (5, 'Квестовые предметы', 'questitem', None, None),
    (6, 'Прочее (лут)', 'litem', None, None),
]
CODE = {'axe': 'ax', 'bow': 'bw', 'crossbow': 'cb', 'dagger': 'dg', 'hammer': 'hm', 'spear': 'sp', 'sword': 'sw',
        'boots': 'bt', 'gloves': 'gl', 'helm': 'hl', 'leggings': 'lg', 'plate': 'pl', 'pants': 'pt', 'shirt': 'sh'}
ITEMS_DB = 'items.idb'


def kind_info(bid):
    for k in KINDS:
        if k[0] == bid:
            return k
    raise KeyError(bid)


def underscored(name):
    return name.replace(' ', '_')


def model_names(bid, row):
    """(fig_name, texture_name) предмета или (None, None), если у него нет модели. row = row_dict."""
    _b, _r, _t, pre, suf = kind_info(bid)
    if pre is None:
        return None, None
    code = CODE.get(row.get(1))
    tti, tti2 = row.get(5), row.get(6)
    if code is None or tti is None or tti < 0:
        return None, None
    return 'init%s%s%d%s.fig' % (pre, code, tti, suf), '%s_%02d.%d.mmp' % (code, tti, tti2 or 0)


def list_items(archive, bid):
    db = archive.dbs[ITEMS_DB]
    out = []
    for i in range(len(db.block(bid).rows)):
        d = db.row_dict(bid, i)
        out.append((i, d))
    return out


def text_keys(texts_names, bid, name):
    pre = kind_info(bid)[2]
    key = '%s %s' % (pre, underscored(name))
    return [n for n in texts_names if n == key or n.startswith(key + ' ')]


def read_texts(texts_res, keys):
    out = {}
    with ResFile(str(texts_res)) as r:
        for k in keys:
            with r.open(k) as f:
                out[k] = f.read().decode('cp1251', 'replace')
    return out


def texts_names(texts_res):
    with ResFile(str(texts_res)) as r:
        return list(r.get_filename_list())


def read_res(res_path, name):
    with ResFile(str(res_path)) as r:
        with r.open(name) as f:
            return f.read()


def next_free_tti(db, bid, code_name):
    used = [db.get(bid, i, 5) for i in range(len(db.block(bid).rows)) if db.get(bid, i, 1) == code_name]
    return max([u for u in used if u is not None] + [0]) + 1


def unique_name(db, bid, base):
    names = {db.get(bid, i, 0) for i in range(len(db.block(bid).rows))}
    if base not in names:
        return base
    k = 2
    while '%s %d' % (base, k) in names:
        k += 1
    return '%s %d' % (base, k)


def clone_item(archive, bid, index, new_name, display=None, description=None, new_look=True, res_dir=None):
    """Копия предмета `index` под внутренним именем new_name. Возвращает (индекс новой строки, отчёт-список).
    new_look: для оружия/брони создаёт новую модель/текстуру (копии исходных) со свободным TTI, чтобы их можно было
    менять отдельно, не трогая оригинал. Базу сохраняет вызывающий (кнопка «Сохранить базу»); тексты, модель и
    текстура пишутся сразу в Res копии игры (рядом .bak)."""
    db = archive.dbs[ITEMS_DB]
    block = db.block(bid)
    src = db.row_dict(bid, index)
    new_name = new_name.strip()
    if not new_name:
        raise ValueError('пустое имя')
    if any(db.get(bid, i, 0) == new_name for i in range(len(block.rows))):
        raise ValueError('предмет «%s» уже есть' % new_name)
    report = []
    block.rows.insert(index + 1, copy.deepcopy(block.rows[index]))
    ni = index + 1
    db.set(bid, ni, 0, new_name)
    fig_n, tex_n = model_names(bid, src)
    if new_look and fig_n and res_dir is not None:
        code_name = src[1]
        tti = next_free_tti(db, bid, code_name)
        db.set(bid, ni, 5, tti)
        newrow = db.row_dict(bid, ni)
        nfig, ntex = model_names(bid, newrow)
        figs_res, tex_res = res_dir / 'figures.res', res_dir / 'textures.res'
        try:
            new_object._rewrite_res(str(figs_res), str(figs_res), {nfig: read_res(figs_res, fig_n)})
            report.append('модель %s (копия %s)' % (nfig, fig_n))
        except Exception as ex:
            report.append('модель не скопирована: %s' % ex)
        try:
            new_object._rewrite_res(str(tex_res), str(tex_res), {ntex: read_res(tex_res, tex_n)})
            report.append('текстура %s (копия %s)' % (ntex, tex_n))
        except Exception as ex:
            report.append('текстура не скопирована: %s (будет использована не найденная — задайте PNG)' % ex)
    if res_dir is not None and (res_dir / 'texts.res').exists():
        tn = texts_names(res_dir / 'texts.res')
        keys = text_keys(tn, bid, src[0])
        pre = kind_info(bid)[2]
        if keys:
            old = read_texts(res_dir / 'texts.res', keys)
            new = {}
            for k, v in old.items():
                suffix = k[len('%s %s' % (pre, underscored(src[0]))):]
                lines = v.split('\r\n')
                if display:
                    lines[0] = display
                if description is not None:
                    lines = [lines[0], description, '']
                new['%s %s%s' % (pre, underscored(new_name), suffix)] = '\r\n'.join(lines)
            new_object._rewrite_res(str(res_dir / 'texts.res'), str(res_dir / 'texts.res'),
                                    {k: v.encode('cp1251', 'replace') for k, v in new.items()})
            report.append('текстов: %d' % len(new))
        else:
            report.append('у исходного предмета нет текстов — название не создано')
    return ni, report


def item_uv(bid, u, v, tex_size=256):
    """UV предмета -> координаты по текстуре. Если лист 128x128 (всё оружие и шлемы), раскладка записана в четверти
    листа (u 0..0.5, v 0.5..1): проверено наложением на все такие текстуры — попадание в непрозрачные места
    100% против 67-70% без поправки, поэтому u' = 2u, v' = 2v - 1. Листы 256x256 (остальные доспехи) идут как есть."""
    if tex_size <= 128:
        return min(max(2.0 * u, 0.0), 1.0), min(max(2.0 * v - 1.0, 0.0), 1.0)
    return u, v


def default_rotation(bid):
    """Доспехи в файлах лежат «на боку» (ось Z вверх) — для просмотра поворачиваем на 90° по X (проверено по
    сапогам: так подошвы внизу)."""
    return [90, 0, 0] if bid == 3 else [0, 0, 0]


def rotate_mesh(positions, normals, angles_deg):
    """Поворот модели вокруг её центра (углы по X, Y, Z в градусах) — только для просмотра."""
    import math
    ax, ay, az = [math.radians(a) for a in angles_deg]
    if not (ax or ay or az):
        return list(positions), list(normals)

    def rot(p):
        x, y, z = p
        c, s = math.cos(ax), math.sin(ax); y, z = y * c - z * s, y * s + z * c
        c, s = math.cos(ay), math.sin(ay); x, z = x * c + z * s, -x * s + z * c
        c, s = math.cos(az), math.sin(az); x, y = x * c - y * s, x * s + y * c
        return (x, y, z)
    n = len(positions) or 1
    cx = sum(p[0] for p in positions) / n; cy = sum(p[1] for p in positions) / n; cz = sum(p[2] for p in positions) / n
    pos = []
    for p in positions:
        r = rot((p[0] - cx, p[1] - cy, p[2] - cz))
        pos.append((r[0] + cx, r[1] + cy, r[2] + cz))
    return pos, [rot(tuple(q)) for q in normals]
