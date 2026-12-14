"""Тестовые двери на zone1 КОПИИ игры: ряд стандартных дверей/рычагов с разными строками levers.ldb.
usage: add_door_test.py GAME_DIR OUT_DIR"""
import os, sys, shutil, math
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import new_object as N, mpr_parser, terrain_edit, mob_parser, mob_scene, eidb_schema
from resfile import ResFile

game, out = sys.argv[1:3]
# (шаблон, карта-источник) - у каждой своя строка levers.ldb (поля 2 и 3 разные)
DOORS = [('stst58', 'bz13h.mob'), ('stga8', 'zone15.mob'), ('stga6', 'bz13h.mob'), ('stga5', 'zone11.mob'),
         ('stst57', 'bz11k.mob'), ('stwa7', 'zone11.mob'), ('stga2', 'zone20.mob'), ('stst27', 'z9q1.mob')]
ZREL = {'stst57': -0.5, 'stwa7': -0.45, 'stga8': 0.0}
X0, Y, STEP = 52.0, 126.0, 4.0
os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
mob = os.path.join(out, 'Maps', 'zone1.mob')
if not os.path.exists(mob):
    shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), mob)
mpr = mpr_parser.parse(os.path.join(game, 'Maps', 'zone1.mpr'))
res = ResFile(os.path.join(game, 'Res', 'database.res'))
with res.open('levers.ldb') as f:
    t = eidb_schema.TypedDb('levers.ldb', f.read())
res.close()
blk = t.file.block(1)
rows = {t.get(1, i, 0): i for i in range(len(blk.rows))}
lines = []
for k, (tpl, src) in enumerate(DOORS):
    x = X0 + k * STEP
    z = ZREL.get(tpl, 0.0)    # z в .mob = высота ОТНОСИТЕЛЬНО земли (у оригинальных дверей от -1.2 до 0.2), не абсолютная
    i = rows[tpl]
    try:
        lid = N.place_lever_in_mob(mob, tpl, None, os.path.join(game, 'Maps', src), tpl, x, Y, z, 0.0,
                                   keep_original=True, complection=(0.0, 0.0, 0.0), require_door=False,
                                   name='doortest%d-%s' % (k + 1, tpl))
    except Exception as e:
        print('SKIP', tpl, e)
        continue
    lines.append('  %d) %-7s x=%5.1f y=%5.1f   levers.ldb: точек=%s, поле3=%s, поле4=%s   (id %d)' % (
        k + 1, tpl, x, Y, t.get(1, i, 2), t.get(1, i, 3), t.get(1, i, 4), lid))
print('\n'.join(lines))
open(os.path.join(out, 'README.txt'), 'w', encoding='utf-8').write(
    'ТЕСТ ДВЕРЕЙ (zone1): 8 стандартных дверей/рычагов с разными настройками, ряд с запада на восток вдоль y=126, '
    'шаг 4 м, левая = №1.\nЧтобы посмотреть сразу все: команда в консоли не нужна, просто иди на юг от домика охотника.\n'
    'Щёлкни по каждой и напиши: герой присаживается/толкает/проходит сквозь стену, на каком расстоянии встаёт, '
    'открылась ли дверь.\n' + '\n'.join(lines) + '\nСтавить в КОПИЮ игры (Maps/zone1.mob), НОВАЯ игра.\n')
