"""Данные для просмотрщика эффектов: заклинания (spells.sdb) и подходящие им спрайтовые текстуры.

Факты (проверено по файлам игры): в spells.sdb у заклинания есть Code («arrow», «lightning»…) и свет (L:Red/Green/Blue,
Light Raduis, Fadeout Time). Спрайты эффектов — обычные текстуры textures.res (листы 4×4 кадра). Какой именно лист
использует заклинание, в таблице не записано: сопоставление ниже — ЭВРИСТИКА по имени (подсказка, не знание игры)."""
import re

import eidb_schema
from resfile import ResFile

FX_SHEETS = ['firesmoke', 'fireworks', 'firearrowsmoke', 'rikarrowsmoke', 'tendrismoke', 'particles']
FRAMES_COLS = 4


def spells_list(database_res):
    res = ResFile(str(database_res))
    try:
        with res.open('spells.sdb') as f:
            raw = f.read()
    finally:
        res.close()
    t = eidb_schema.TypedDb('spells.sdb', raw)
    out = []
    for i in range(len(t.block(1).rows)):
        d = t.row_dict(1, i)
        out.append({'row': i, 'name': d[0], 'code': d[1], 'school': d[2], 'mana': d[5], 'range': d[8],
                    'light': (round(d[23] * 255), round(d[24] * 255), round(d[25] * 255)),
                    'light_radius': d[26], 'fadeout': d[27]})
    return out


def texture_names(textures_res):
    res = ResFile(str(textures_res))
    try:
        return [n[:-4] for n in res.get_filename_list() if n.lower().endswith('.mmp')]
    finally:
        res.close()


def candidates(code, names):
    """Имена текстур, похожие на код заклинания (эвристика), затем общие листы эффектов."""
    norm = re.sub(r'[^a-z0-9]', '', code.lower())
    low = {n.lower(): n for n in names}
    out = []
    for l, n in sorted(low.items()):
        if len(norm) >= 4 and (norm in l or (len(l) >= 5 and l.startswith(norm[:5]))) and not re.match(r'spell\d', l):
            out.append(n)
    for fx in FX_SHEETS:
        if fx in low and low[fx] not in out:
            out.append(low[fx])
    return out
