import os, sys, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from conftest import GAME
import mob_script_text as T

MOB = os.path.join(GAME, 'Maps', 'zone1.mob')
pytestmark = pytest.mark.skipif(not os.path.isfile(MOB), reason='no game data')


def test_roundtrip_identity_and_add():
    raw = open(MOB, 'rb').read()
    text, suffix = T.read_text(raw)
    assert 'WorldScript' in text and 'VCheck#0#137' in text
    assert T.write_text(raw, text) == raw            # без изменений - те же байты
    body = T.one_shot('Q99Diag', ['ConsoleString( "x" ) '])
    new = T.add_script(text, 'Q99Diag', body)
    T.check_added(text, new, 'Q99Diag')
    out = T.write_text(raw, new)
    assert T.read_text(out)[0] == new
    # до скриптового чанка и после него всё байт в байт (кроме размера корня 0xA000)
    root, sc = T._locate(raw)
    _, sc2 = T._locate(out)
    assert out[:root[1] + 4] == raw[:root[1] + 4]
    assert out[root[1] + 8:sc[1]] == raw[root[1] + 8:sc[1]]
    assert out[sc2[1] + sc2[2]:] == raw[sc[1] + sc[2]:]
