import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import daylight as D


def test_noon_bright_night_dark_and_sun_moves():
    noon, night = D.lighting(12), D.lighting(0)
    assert sum(noon['sky'][:3]) > 3 * sum(night['sky'][:3])
    assert sum(noon['diffuse'][:3]) > 2 * sum(night['diffuse'][:3])
    assert D.lighting(8)['dir'][0] > 0 > D.lighting(16)['dir'][0]      # утром солнце на востоке, вечером на западе
    assert D.lighting(12)['dir'][1] > D.lighting(7)['dir'][1]           # в полдень выше
    assert D.lighting(6.0 + 24)['dir'] == D.lighting(6.0)['dir']
