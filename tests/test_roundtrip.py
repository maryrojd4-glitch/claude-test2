import os, glob, pytest
import mob_parser
from conftest import game_files


def test_mob_roundtrip(game_dir):
    files = game_files('*.mob')
    assert files, 'no .mob files found'
    bad = []
    for p in files:
        fields, data = mob_parser.parse_mob_file(p)
        if mob_parser.write_chunks(fields) != data:
            bad.append(os.path.basename(p))
    print('mob files:', len(files))
    assert not bad, bad


def test_reg_roundtrip(game_dir):
    import reg_file
    files = game_files('*.reg')
    ok = 0
    for p in files:
        d = open(p, 'rb').read()
        assert reg_file.RegFile(d).to_bytes() == d, p
        ok += 1
    print('reg files:', ok)
