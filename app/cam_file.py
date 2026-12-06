"""Camera/*.cam: поток записей по 36 байт.

Расшифровано по данным игры (mainmenu.cam = 7 записей, camera01.cam = 401):
  f32 время | 4 байта (служебные, смысл не выяснен) | f32 x, y, z | 4 × f32 кватернион.
Порядок компонент кватерниона и система координат НЕ подтверждены -- см. тест
test_menu_camera_render, он рисует варианты для сравнения с игрой.
"""
import math
import struct

REC = 36


def read_cam(path):
    d = open(path, 'rb').read()
    out = []
    for i in range(len(d) // REC):
        t, = struct.unpack_from('<f', d, i * REC)
        pos = struct.unpack_from('<3f', d, i * REC + 8)
        q = struct.unpack_from('<4f', d, i * REC + 20)
        out.append({'time': t, 'pos': pos, 'quat': q})
    return out


def rotate(q, v):
    """Повернуть вектор v кватернионом q=(x,y,z,w)."""
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    vx, vy, vz = v
    tx = 2 * (y * vz - z * vy)
    ty = 2 * (z * vx - x * vz)
    tz = 2 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty),
            vy + w * ty + (z * tx - x * tz),
            vz + w * tz + (x * ty - y * tx))
