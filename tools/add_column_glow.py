"""Usage: add_column_glow.py GAME_DIR OUT_DIR [X Y]
Постоянное свечение колонны на КОПИИ zone1 БЕЗ скриптов: несколько цветных источников света (ID_LIGHT) по высоте колонны
и один статичный источник частиц (ID_PARTICL, как у костров). Цвет света настоящий: R G B 0..1 (редактор тоже его хранит)."""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import mob_parser
import mob_scene
import mpr_parser
import terrain_edit

COLUMN = (60.6, 136.2)        # DgunColoumn01-1856 в zone1
# высота над землёй (абсолютные z: z = земля + dz), цвет, радиус
LIGHTS = [(0.8, (0.35, 0.75, 1.0), 6.0), (2.6, (0.55, 0.85, 1.0), 7.5), (4.4, (0.9, 0.95, 1.0), 6.0)]


def build(game, out, x=COLUMN[0], y=COLUMN[1]):
    os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
    mob = os.path.join(out, 'Maps', 'zone1.mob')
    if not os.path.exists(mob):      # уже собранная копия (домик/квест) - достраиваем на ней
        shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), mob)
    mpr = mpr_parser.parse(os.path.join(game, 'Maps', 'zone1.mpr'))
    ground = terrain_edit.get_height(mpr, int(round(x)), int(round(y)))
    tf, _ = mob_parser.parse_mob_file(os.path.join(game, 'Maps', 'bz11k.mob'))
    ts = mob_scene._find_objsection(tf)
    tl, tp = mob_parser.find_first(ts.children, 'ID_LIGHT'), mob_parser.find_first(ts.children, 'ID_PARTICL')
    fields, _ = mob_parser.parse_mob_file(mob)
    sec = mob_scene._find_objsection(fields)
    # номера объектов в карте общие для всех типов (в bz11k: свет 4547, частицы 4549), поэтому берём следующие свободные
    used = [c.value for o in sec.children for c in (o.children or [])
            if c.name in ('ID_NID', 'ID_LIGHT_ID', 'ID_SOUND_ID', 'ID_PARTICL_ID') and isinstance(c.value, int)]
    nid = max(used) + 1
    for i, (dz, col, rad) in enumerate(LIGHTS, 1):
        L = mob_parser.add_light_object(sec, tl, 'ColumnGlow-%d' % i, (x, y, round(ground + dz, 2)))
        mob_parser.set_field(L, 'ID_LIGHT_ID', nid)
        nid += 1
        mob_parser.configure_light(L, color=col, radius=rad, shadow=0)
    data = mob_parser.write_chunks(fields)
    with open(mob + '.tmp', 'wb') as f:
        f.write(data)
    os.replace(mob + '.tmp', mob)
    # статические ID_LIGHT в игре не видны, а частица 8193 - это костёр с дымом, поэтому свечение делаем скриптом:
    # динамический голубой свет + кольцо эффектов (те же, что в тесте лучей) вокруг и над колонной
    import new_quest as Q
    z0 = round(ground, 2)
    lines = ['GSSetVar(0,"COLGLOW",1)', 'CreatePointLight(9500,%g,%g,%g,9,70,140,255)' % (x, y, z0 + 2.0),
             'CreatePointLight(9501,%g,%g,%g,6,150,200,255)' % (x, y, z0 + 0.8)]
    pid = 9510
    for dz, name, sc in ((0.3, 'Portal', 0.3), (1.2, 'PortalStar', 0.25), (2.2, 'Teleport', 0.3), (3.2, 'StartTrans', 0.4)):
        lines.append('CreateParticleSource(%d,%g,%g,%g,%g,"%s")' % (pid, x, y, z0 + dz, sc, name))
        pid += 1
    near = 'IsLess(DistanceUnitPoint(GetUnitOfPlayer(0,0),%g,%g),40)' % (x, y)
    Q.add_script_chain(mob, mob, [{'start': True, 'check': ('Column glow', ['Not(IsEqual(GSGetVar(0,"COLGLOW"),1))', near]),
                                   'action': ('Column glow create', lines)}])
    return ground


if __name__ == '__main__':
    a = sys.argv
    print('ground z', build(a[1], a[2], *(float(v) for v in a[3:5])))
