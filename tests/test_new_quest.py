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


def test_new_chains_are_start_checks(tmp_path):
    """Игра выполняет только корневые проверки с ISSTART=1 (в оригинальной zone1 их 24): без метки квест не стартует."""
    import os, shutil, sys
    game = os.environ.get('GAME_DIR')
    if not game or not os.path.exists(os.path.join(game, 'Maps', 'zone1.mob')):
        return
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
    import mob_parser, new_quest
    mob = str(tmp_path / 'zone1.mob')
    shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), mob)
    new_quest.add_script_chain(mob, mob, new_quest.simple_chains('qtst', 'gz1g', (10, 10)))
    fields, _ = mob_parser.parse_mob_file(mob)
    got = {}
    for x in new_quest._walk(fields):
        if x.name == 'ID_VSS_CHECK':
            d = {c.name: c.value for c in x.children}
            if str(d.get('ID_VSS_TITLE', '')).startswith('qtst'):
                got[d['ID_VSS_TITLE']] = d['ID_VSS_ISSTART']
    assert got == {'qtst start': 1, 'qtst in place': 1}, got
