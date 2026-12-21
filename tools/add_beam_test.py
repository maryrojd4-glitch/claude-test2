"""УСТАРЕЛО: пишет в графовую секцию VSS (0x1E00), которую игра НЕ исполняет (подтверждено в игре 2026-12-20). Рабочий путь - app/mob_script_text.py (текстовый чанк).
Usage: add_beam_test.py GAME_DIR OUT_DIR [steady|pulse] -- тест «лучей» как в загадке с зеркалами (Dungeon Siege 2).
Средство игры: скриптовая функция CreateLightning(id, x1,y1,z1, x2,y2,z2, ширина) (молния между двумя точками; в оригинале
её использует только зона 3 для удара пирамиды) + CreatePointLight для свечения в углах. Лучи тянутся между развалинами колонн
в zone1 (КОПИЯ карты). steady - создаются один раз и не удаляются; pulse - обновляются непрерывно, пока герой рядом."""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import mpr_parser
import new_quest as Q
import terrain_edit

# «зеркала» = обломки колонн в развалинах; лучи идут по ломаной №2 -> №5 -> №6 -> №7 -> №11 (номера из схемы)
POINTS = [(51.6, 132.7), (57.6, 135.0), (60.6, 136.2), (62.2, 141.0), (70.5, 143.9)]
WIDTHS = [1, 2, 4, -7]      # ширина каждого луча: сравниваем вид
LIFT = 1.1                  # высота над землёй
FLAG = 'BEAMTEST'
STEP = 0.7
GLOW_EFFECTS = [('Portal', 0.3), ('PortalStar', 0.25), ('Teleport', 0.3), ('StartTrans', 0.5)]   # по звену на эффект


def build(game, out, mode='steady'):
    os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
    mob = os.path.join(out, 'Maps', 'zone1.mob')
    if not os.path.exists(mob):
        shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), mob)
    mpr = mpr_parser.parse(os.path.join(game, 'Maps', 'zone1.mpr'))
    pts = [(x, y, round(terrain_edit.get_height(mpr, int(round(x)), int(round(y))) + LIFT, 2)) for x, y in POINTS]
    create, delete = [], []
    for i in range(len(pts) - 1):
        (x1, y1, z1), (x2, y2, z2) = pts[i], pts[i + 1]
        lid = 9200 + i
        create.append('CreateLightning(%d,%g,%g,%g,%g,%g,%g,%d)' % (lid, x1, y1, z1, x2, y2, z2, WIDTHS[i]))
        delete.append('DeleteLightning(%d)' % lid)
    for i, (x, y, z) in enumerate(pts):
        create.append('CreatePointLight(%d,%g,%g,%g,12,120,160,255)' % (9300 + i, x, y, z))
        delete.append('DeletePointLight(%d)' % (9300 + i))
    if mode == 'glow':      # луч из цепочки частиц «синего свечения»: по одному источнику каждые STEP единиц вдоль звена
        import math
        lines = ['GSSetVar(0,"%s",1)' % FLAG]
        pid = 9400
        for i in range(len(pts) - 1):
            (x1, y1, z1), (x2, y2, z2) = pts[i], pts[i + 1]
            name, scale = GLOW_EFFECTS[i]
            n = max(2, int(math.hypot(x2 - x1, y2 - y1) / STEP))
            for k in range(n + 1):
                t = k / n
                pid += 1
                lines.append('CreateParticleSource(%d,%g,%g,%g,%g,"%s")' % (
                    pid, round(x1 + (x2 - x1) * t, 2), round(y1 + (y2 - y1) * t, 2), round(z1 + (z2 - z1) * t, 2), scale, name))
        near = 'IsLess(DistanceUnitPoint(GetUnitOfPlayer(0,0),60.6,136.2),30)'
        return Q.add_script_chain(mob, mob, [{'start': True, 'check': ('Beam glow', ['Not(IsEqual(GSGetVar(0,"%s"),1))' % FLAG, near]),
                                              'action': ('Beam glow create', lines)}]), pts
    near = 'IsLess(DistanceUnitPoint(GetUnitOfPlayer(0,0),60.6,136.2),30)'
    if mode == 'steady':
        check = ('Beam test steady', ['Not(IsEqual(GSGetVar(0,"%s"),1))' % FLAG, near])
        action = ('Beam test create', ['GSSetVar(0,"%s",1)' % FLAG] + create)
    else:
        check = ('Beam test pulse', [near])
        action = ('Beam test pulse', create + ['Sleep(40)'] + delete + ['Sleep(2)'])
    return Q.add_script_chain(mob, mob, [{'start': True, 'check': check, 'action': action}]), pts


if __name__ == '__main__':
    print(build(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else 'steady'))
