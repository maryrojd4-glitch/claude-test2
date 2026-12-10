"""Usage: add_quest.py GAME_DIR OUT_DIR   -- adds the quest 'q99g' (walk to the ruins) to a COPY of the game files."""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import new_quest as Q

QID = 'q99g'
ZONE = 'gz1g'
VAR = 'q.%s.%s' % (ZONE, QID)


def build(game, out, hut_xy=(60.6, 136.2), hut_r=6.0, exp=100):
    os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
    os.makedirs(os.path.join(out, 'Res'), exist_ok=True)
    mob = os.path.join(out, 'Maps', 'zone1.mob')
    if not os.path.exists(mob):
        shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), mob)
    for r in ('texts.res', 'database.res'):
        p = os.path.join(out, 'Res', r)
        if not os.path.exists(p):
            shutil.copy(os.path.join(game, 'Res', r), p)
    # Structure copied from the original first quest of zone1 (q.gz1g.q0g):
    #   start: check "GroupSize(GroupCross(PlayerSee(0),Peasans))" -> trigger sets q=1 and q.1=1
    #   finish: check var==1 + DistanceUnitPoint -> trigger sets q.1=2, q=2, QuestComplete.
    # No custom helper variables and no Sleep (the first version used them and did not start).
    chains = [
        {'start': True, 'check': ('Q99 start', ['GroupSize(GroupCross(PlayerSee(0),Peasans))']),
         'action': ('Q99 give', ['GSSetVarMax(0,"%s",1)' % VAR, 'GSSetVarMax(0,"%s.1",1)' % VAR])},
        {'start': True, 'check': ('Q99 near ruins', ['IsEqual(GSGetVar(0,"%s"),1)' % VAR,
                                  'IsLess(DistanceUnitPoint(GetUnitOfPlayer(0,0),%g,%g),%g)' % (hut_xy + (hut_r,))]),
         'action': ('Q99 done', ['GSSetVarMax(0,"%s.1",2)' % VAR, 'GSSetVarMax(0,"%s",2)' % VAR,
                                 'QuestComplete(0,"%s")' % QID])},
    ]
    ids = Q.add_script_chain(mob, mob, chains)
    text = Q.quest_text('Дойти до развалин',
                        'Неподалёку виднеются древние развалины. Стоит взглянуть на них поближе.',
                        [('Дойти до развалин', 'Развалины с колоннами находятся недалеко от места, где вы начали путь.')])
    block = Q.map_block(QID, (-2.60, -0.25, 0.235), hut_xy)
    tx = os.path.join(out, 'Res', 'texts.res')
    Q.add_texts(tx, tx, QID, text, block)
    db = os.path.join(out, 'Res', 'database.res')
    Q.add_quest_row(db, db, QID, exp, 1, 'Дойти до развалин')
    return ids


if __name__ == '__main__':
    print(build(sys.argv[1], sys.argv[2]))
