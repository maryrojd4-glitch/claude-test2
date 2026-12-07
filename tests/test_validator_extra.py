import glob, os, shutil, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import validator, mob_parser, ai_graph


def _game():
    g = os.environ.get('GAME_DIR')
    return g if g and os.path.isdir(os.path.join(g, 'Maps')) else None


def test_originals_have_no_extra_issues():
    g = _game()
    if not g:
        return
    bad = []
    for p in sorted(glob.glob(os.path.join(g, 'Maps', '*.mob')))[:25]:
        bad += validator.validate_extra(p)
    assert bad == []


def test_detects_wrong_graph_size_and_dangling_path(tmp_path):
    g = _game()
    if not g:
        return
    for ext in ('mob', 'mpr'):
        shutil.copy(os.path.join(g, 'Maps', 'bz10k.' + ext), tmp_path / ('t.' + ext))
    fields = mob_parser.parse_chunks(open(tmp_path / 't.mob', 'rb').read())
    ai = [f for f in fields if f.name == 'ID_AIGRAPH'][0]
    ai.payload = struct.pack('<II', 8, 8) + ai.payload[8:]
    sec = [f for f in validator._walk(fields) if f.name == 'ID_VSS_SECTION'][0]
    for x in sec.children:
        if x.name == 'ID_VSS_PATH':
            for c in x.children:
                if c.name == 'ID_VSS_DST_ID':
                    c.value = 999999
                    c.payload = struct.pack('<I', 999999)
            break
    open(tmp_path / 't.mob', 'wb').write(mob_parser.write_chunks(fields))
    msgs = ' | '.join(i.message for i in validator.validate_extra(str(tmp_path / 't.mob')))
    assert 'AI-граф' in msgs and 'несуществующий узел' in msgs, msgs
