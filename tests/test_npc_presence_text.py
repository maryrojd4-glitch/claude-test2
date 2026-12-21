import os, shutil, pytest
from conftest import GAME
import npc_presence as N, mob_script_text as T

SRC = os.path.join(GAME, 'Maps', 'bz13h.mob')
pytestmark = pytest.mark.skipif(not os.path.isfile(SRC), reason='no game data')


def test_presence_rules_text(tmp_path):
    m = str(tmp_path / 'b.mob'); shutil.copy(SRC, m)
    rules = N.presence_rules(m)
    assert rules and any('Hns59' in r[1] for r in rules)        # оригинальные цепочки читаются из текстового чанка
    npc = N.unit_names(m)[0][0]
    name = N.add_presence_rule(m, m, npc, True, [('q.bz13h.q1', 1, '=')])
    assert N.presence_rules(m)[-1][0] == name
    N.add_dialog_rule(m, m, npc, 'Zz1', [('q.bz13h.q1', 2, '>=')])
    t, _ = T.read_text(open(m, 'rb').read())
    assert t.rstrip().endswith('( NULL ) \n)') and 'b.%s.Zz1' % npc in t
