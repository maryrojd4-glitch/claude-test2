"""Перенос текстуры земли (например, лавы из zone10) в набор текстур другой зоны.

Текстура зоны — файл «<зона>NNN.mmp» в textures.res (8×8 подплиток) плюс 64 типа в tile_types карты
(блок texture*64 .. +63). Во всех оригинальных картах n_tile = n_texture*64, текстур от 3 до 8.
Перенос: байты .mmp копируются как есть под именем целевой зоны, 64 типа копируются в блок целевой карты.
Если у цели меньше 8 текстур — добавляется новая (n_texture+1, n_tile+64); иначе заменяется выбранный слот
(плитки карты, которые его использовали, поменяют вид)."""
import new_object
from resfile import ResFile

MAX_TEXTURES = 8   # больше в оригинальных картах не встречается (проверялось на всех .mpr игры)


def tex_name(zone, i):
    return '%s%03d.mmp' % (zone, i)


def read_texture_bytes(res_path, zone, i):
    with ResFile(str(res_path)) as r:
        with r.open(tex_name(zone, i)) as f:
            return f.read()


def slot_usage(mpr):
    """{номер текстуры: сколько плиток карты её используют}"""
    use = {i: 0 for i in range(mpr.n_texture)}
    for s in mpr.sectors.values():
        for row in s.land_tiles:
            for t in row:
                use[t.texture] = use.get(t.texture, 0) + 1
    return use


def transfer(src_mpr, src_tex, dst_mpr, res_path, replace_slot=None, out_res=None):
    """Возвращает номер слота в целевой карте. Карта меняется в памяти (сохранять кнопкой «Сохранить рельеф»),
    textures.res переписывается сразу (рядом .bak при первой перезаписи)."""
    if not 0 <= src_tex < src_mpr.n_texture:
        raise ValueError('в источнике нет текстуры %d' % src_tex)
    data = read_texture_bytes(res_path, src_mpr.zone_name, src_tex)
    types = list(src_mpr.tile_types[src_tex * 64:(src_tex + 1) * 64])
    if len(types) != 64:
        raise ValueError('в источнике нет 64 типов для текстуры %d' % src_tex)
    if replace_slot is None:
        if dst_mpr.n_texture >= MAX_TEXTURES:
            raise ValueError('в зоне уже %d текстур (максимум в оригинале) — выберите слот для замены' % MAX_TEXTURES)
        slot = dst_mpr.n_texture
        dst_mpr.n_texture += 1
        dst_mpr.n_tile = dst_mpr.n_texture * 64
        dst_mpr.tile_types = list(dst_mpr.tile_types) + types
    else:
        slot = int(replace_slot)
        if not 0 <= slot < dst_mpr.n_texture:
            raise ValueError('в цели нет слота %d' % slot)
        dst_mpr.tile_types = list(dst_mpr.tile_types)
        dst_mpr.tile_types[slot * 64:(slot + 1) * 64] = types
    new_object.add_texture(str(res_path), tex_name(dst_mpr.zone_name, slot)[:-4], data, out_path=out_res)
    return slot
