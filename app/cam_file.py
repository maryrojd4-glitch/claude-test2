"""Camera/*.cam: поток записей по 36 байт.

Расшифровано по данным игры (mainmenu.cam = 7 записей, camera01.cam = 401):
  f32 время | 4 байта (служебные, смысл не выяснен) | f32 x, y, z | 4 × f32 кватернион.
Кватернион (x, y, z, w) задаёт оси камеры в мире (x вправо, y вверх, z вперёд в локальной
системе камеры): вперёд = R(q)*(0,0,1), вправо = R(q)*(1,0,0), вверх = R(q)*(0,1,0).
Мир: x, y -- плоскость карты, z -- высота. Подтверждено по скриншоту меню Дежавю: камера
(115.5, 66.3, 8.3), вперёд даёт (-1, 0.06, -0.05), вправо даёт -y (огр с y=70 слева от костра
с y=64, как на скриншоте). Проверено на одном кадре.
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


def basis(rec):
    """(позиция, вперёд, вправо, вверх) в мировых координатах игры (x, y, z-вверх)."""
    q = rec['quat']
    return (rec['pos'], rotate(q, (0, 0, 1)), rotate(q, (1, 0, 0)), rotate(q, (0, 1, 0)))


def viewport_params(rec, distance=25.0, down=None):
    """Параметры камеры нашего просмотрщика (target, distance, yaw, pitch).
    Просмотрщик: x -> x, высота -> y, y игры -> z."""
    pos, f, _r, _u = basis(rec)
    eye = (pos[0], pos[2], pos[1])
    fx, fy, fz = f[0], f[2], f[1]
    if down is not None:     # наклон из .cam почти нулевой, а в игре кадр смотрит вниз: угол подобран на глаз
        h = math.hypot(fx, fz) or 1.0
        pr = math.radians(down)
        fx, fz = fx / h * math.cos(pr), fz / h * math.cos(pr)
        fy = -math.sin(pr)
    target = [eye[0] + fx * distance, eye[1] + fy * distance, eye[2] + fz * distance]
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, -fy))))
    yaw = math.degrees(math.atan2(-fx, -fz))
    return target, distance, yaw, pitch
