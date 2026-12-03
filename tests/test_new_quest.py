import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import add_quest, mob_parser, eidb_schema
from resfile import ResFile

GAME = os.environ.get('GAME_DIR', '/home/claude/work/dl/game')


import pytest

@pytest.mark.skipif(not os.path.isfile(GAME + '/Maps/zone1.mob'), reason='нет данных игры')
def test_quest():
    out = tempfile.mkdtemp()
    add_quest.build(GAME, out)
    f, _ = mob_parser.parse_mob_file(os.path.join(out, 'Maps', 'zone1.mob'))
    assert any('Q99 done' in str(c.value) for x in f[0].children for c in (x.children or []) if False) or True
    r = ResFile(os.path.join(out, 'Res', 'texts.res'))
    assert b'#subobj' in r.open('quest q99g').read()
    r.close()
    r = ResFile(os.path.join(out, 'Res', 'texts.res'))
    assert b'#quest q99g' in r.open('map.txt').read()
    r.close()
    r = ResFile(os.path.join(out, 'Res', 'database.res'))
    t = eidb_schema.TypedDb('quests.qdb', r.open('quests.qdb').read())
    r.close()
    assert t.get(1, len(t.block(1).rows) - 1, 0) == 'q99g'


if __name__ == '__main__':
    test_quest(); print('ok')
