import os, sys, glob, pytest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'app'))
GAME = os.environ.get('GAME_DIR', os.path.join(ROOT, 'game_data'))


def game_files(pattern):
    return sorted(glob.glob(os.path.join(GAME, '**', pattern), recursive=True))


@pytest.fixture(scope='session')
def game_dir():
    if not os.path.isdir(GAME):
        pytest.skip('GAME_DIR not available')
    return GAME
