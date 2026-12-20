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
    # One connected chain like the original first quest of zone1 (197 -> 199 -> 201 -> 203 -> 209 -> 210 ...):
    #   start check (always true at the beginning) -> give the quest (q=1, step 1 active)
    #   -> check "near the ruins" -> step 1 done, step 2 active
    #   -> check "near the peasants' place" -> step 2 done, quest done.
    # Variables as in the original: q.<zone>.<quest> and q.<zone>.<quest>.<step> (1 = active, 2 = done).
    # Отдельная цепочка пишет в консоль (тильда) 'Q99: scripts of this map run' - признак, что скрипты карты вообще работают.
    pt1, pt2 = hut_xy, (75.0, 139.0)
    chains = [{
        'start': True,
        'check': ('Q99 start', ['IsLess(GSGetVar(0,"%s"),1)' % VAR]),
        'action': ('Q99 give', ['GSSetVarMax(0,"%s",1)' % VAR, 'GSSetVarMax(0,"%s.1",1)' % VAR]),
        'more': [
            (('Q99 step 1', ['IsLess(DistanceUnitPoint(GetUnitOfPlayer(0,0),%g,%g),%g)' % (pt1 + (hut_r,))]),
             ('Q99 step 1 done', ['GSSetVarMax(0,"%s.1",2)' % VAR, 'GSSetVarMax(0,"%s.2",1)' % VAR])),
            (('Q99 step 2', ['IsLess(DistanceUnitPoint(GetUnitOfPlayer(0,0),%g,%g),%g)' % (pt2 + (4.0,))]),
             ('Q99 done', ['GSSetVarMax(0,"%s.2",2)' % VAR, 'GSSetVarMax(0,"%s",2)' % VAR,
                           'QuestComplete(0,"%s")' % QID])),
        ],
    }, {   # отдельная диагностическая цепочка: если консольная функция не примется, основной квест всё равно работает
        'start': True,
        'check': ('Q99 alive?', ['Not(IsEqual(GSGetVar(0,"Q99ALIVE"),1))']),
        'action': ('Q99 alive', ['GSSetVar(0,"Q99ALIVE",1)', 'ConsoleString("Q99: scripts of this map run")']),
    }]
    ids = None   # скрипты квеста теперь пишет tools/add_text_scripts.py В ТЕКСТОВЫЙ чанк (граф 0x1E00 игра не исполняет)
    text = Q.quest_text('Дойти до развалин',
                        'Неподалёку виднеются древние развалины. Стоит взглянуть на них поближе.',
                        [('Дойти до развалин', 'Развалины с колоннами находятся недалеко от места, где вы начали путь.'),
                         ('Подойти к месту у деревьев', 'Теперь стоит дойти до места, где виднеются следы людей, чуть восточнее развалин.')])
    block = Q.map_block(QID, (-2.60, -0.25, 0.235), hut_xy)
    tx = os.path.join(out, 'Res', 'texts.res')
    Q.add_texts(tx, tx, QID, text, block)
    db = os.path.join(out, 'Res', 'database.res')
    Q.add_quest_row(db, db, QID, exp, 1, 'Дойти до развалин', insert_after=('q5dg' if os.environ.get('QUEST_GROUP') else None))
    return ids


if __name__ == '__main__':
    print(build(sys.argv[1], sys.argv[2]))
