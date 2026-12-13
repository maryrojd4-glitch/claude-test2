"""Usage: probe_quest.py GAME_DIR OUT_DIR  -- диагностика «не стартует квест»: на копии zone1.mob
   1) сразу при старте выдаёт НАСТОЯЩИЙ квест оригинала q1g («Убить белого волка», у него уже есть тексты и строка в базе);
      если он появился в журнале - скрипты карты работают, а виноваты наша строка/текст нового квеста;
   2) свечение колонны №6 скриптом (проверка, что скрипты вообще исполняются)."""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import new_quest as Q
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import add_column_glow as G


def build(game, out):
    os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
    mob = os.path.join(out, 'Maps', 'zone1.mob')
    shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), mob)
    Q.add_script_chain(mob, mob, [{
        'start': True,
        'check': ('Probe q1g', ['IsLess(GSGetVar(0,"q.gz1g.q1g"),1)']),
        'action': ('Probe q1g give', ['GSSetVarMax(0,"q.gz1g.q1g",1)', 'GSSetVarMax(0,"q.gz1g.q1g.1",1)']),
    }])
    G.build(game, out)


if __name__ == '__main__':
    build(sys.argv[1], sys.argv[2])
