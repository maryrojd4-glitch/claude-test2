"""УСТАРЕЛО: пишет в графовую секцию VSS (0x1E00), которую игра НЕ исполняет (подтверждено в игре 2026-12-20). Рабочий путь - app/mob_script_text.py (текстовый чанк).
Usage: add_glow_test.py GAME_DIR OUT_DIR  -- test mod on a COPY of zone1: near the ruin column 'DgunColoumn01-1856'
the built-in particle effects used by the original maps are played one after another (each with its name in the console)."""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import mpr_parser
import new_quest as Q
import terrain_edit

COLUMN = (60.6, 136.2)        # DgunColoumn01-1856 in zone1
FLAG = 'GLOWTEST'
# name, scale: the same scales the original maps use
EFFECTS = [('Portal', 0.75), ('PortalStar', 0.5), ('Teleport', 1), ('StartTrans', 2),
           ('Mushroom', 4), ('Fireblast', 0.6), ('PoisonFog', 5)]
PAUSE = 200


def build(game, out, pause=PAUSE):
    os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
    mob = os.path.join(out, 'Maps', 'zone1.mob')
    if not os.path.exists(mob):
        shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), mob)
    mpr = mpr_parser.parse(os.path.join(game, 'Maps', 'zone1.mpr'))
    z = round(terrain_edit.get_height(mpr, int(round(COLUMN[0])), int(round(COLUMN[1]))) + 0.1, 2)
    x, y = COLUMN
    lines = ['GSSetVar(0,"%s",1)' % FLAG]
    for i, (name, scale) in enumerate(EFFECTS, 1):
        pid = 9100 + i
        lines += ['ConsoleString("glow test %d: %s")' % (i, name),
                  'CreateParticleSource(%d,%g,%g,%g,%g,"%s")' % (pid, x, y, z, scale, name),
                  'Sleep(%d)' % pause,
                  'DeleteParticleSource(%d)' % pid]
    lines.append('ConsoleString("glow test: end")')
    chains = [{'start': True,
               'check': ('Glow test near column',
                         ['Not(IsEqual(GSGetVar(0,"%s"),1))' % FLAG,
                          'IsLess(DistanceUnitPoint(GetUnitOfPlayer(0,0),%g,%g),25)' % (x, y)]),
               'action': ('Glow test play', lines)}]
    return Q.add_script_chain(mob, mob, chains), z


if __name__ == '__main__':
    print(build(sys.argv[1], sys.argv[2]))
