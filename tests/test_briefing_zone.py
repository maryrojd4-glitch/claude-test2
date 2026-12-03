import os, tempfile, pytest
from conftest import GAME


@pytest.mark.skipif(not os.path.isdir(GAME), reason='no game data')
def test_clone_bz10k():
    import briefing_zone as B, mpr_parser
    from resfile import ResFile
    out = tempfile.mkdtemp()
    done = B.clone_briefing_zone(GAME, out, 'bz10k', 'bz21k', 'Тест')
    assert any('bz21k.mob' in d for d in done)
    m = mpr_parser.parse(os.path.join(out, 'Maps', 'bz21k.mpr'))
    assert m.zone_name == 'bz21k'
    r = ResFile(os.path.join(out, 'Res', 'textures.res'))
    names = {n.lower() for n in r.get_filename_list()}
    for i in range(m.n_texture):
        assert 'bz21k%03d.mmp' % i in names
    txt = B._text_of(os.path.join(out, 'Res', 'texts.res'), 'map.txt')
    blk = B.split_zone_block(txt, 'bz21k')
    assert blk and '#exit' not in ''.join(blk[2])
    assert B.split_zone_block(txt, 'bz10k') is not None
    assert B._text_of(os.path.join(out, 'Res', 'texts.res'), 'zone bz21k') == 'Тест'
    with pytest.raises(B.BriefingError):
        B.clone_briefing_zone(GAME, out, 'bz10k', 'bz10k')
