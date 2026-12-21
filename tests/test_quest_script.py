import os, sys, pytest
from conftest import GAME
import mob_script_text as T
import quest_script as Q

MOB = os.path.join(GAME, 'Maps', 'zone1.mob')
pytestmark = pytest.mark.skipif(not os.path.isfile(MOB), reason='no game data')


def test_add_quest_scripts_roundtrip(tmp_path):
    out = str(tmp_path / 'z.mob')
    names = Q.add_to_mob(MOB, out, 'qtest', 'gz1g', (60.6, 136.2), 3.0)
    assert names == list(Q.script_names('qtest').values())
    raw = open(MOB, 'rb').read()
    o, _ = T.read_text(raw)
    n, _ = T.read_text(open(out, 'rb').read())
    assert Q.has_quest(n, 'qtest') and not Q.has_quest(o, 'qtest')
    assert n.count('DeclareScript') == o.count('DeclareScript') + 4
    assert n.rstrip().endswith('QsQtestGive( NULL ) \n)')          # вызван из WorldScript только старт
    # все старые строки на месте и в том же порядке
    it = iter(n.split('\n'))
    assert all(any(l == m for m in it) for l in o.split('\n'))
    with pytest.raises(ValueError):
        Q.add_to_text(n, 'qtest', 'gz1g', (1, 1))
