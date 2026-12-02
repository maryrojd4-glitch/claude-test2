import os, importlib, pytest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODS = sorted(f[:-3] for f in os.listdir(os.path.join(ROOT, 'app')) if f.endswith('.py'))


@pytest.mark.parametrize('mod', MODS)
def test_import(mod):
    importlib.import_module(mod)
