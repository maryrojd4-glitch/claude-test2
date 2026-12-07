"""Освещение по времени суток для просмотра в модмейкере (только предпросмотр: в игровые файлы не пишется;
настоящая погода и свет задаются игрой/зоной, здесь просто удобная модель)."""
import math


def _lerp(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def lighting(hour):
    """hour 0..24 -> dict(dir=(x, y, z, 0), diffuse, ambient, sky). Солнце всходит на востоке (+x) в 6, в зените в 12,
    садится на западе в 18; ночью светит слабая «луна»."""
    h = hour % 24.0
    a = (h - 6.0) / 12.0 * math.pi                      # 0..pi днём
    elev = math.sin(a)                                   # высота солнца -1..1
    day = max(0.0, min(1.0, elev * 3.0))                 # 0 у горизонта и ночью, 1 выше ~20 градусов
    warm = max(0.0, 1.0 - abs(elev) * 4.0)               # рассвет/закат
    if elev > -0.05:
        d = (math.cos(a), max(elev, 0.05), 0.35, 0.0)
        diffuse = _lerp((0.9, 0.55, 0.3), (1.0, 1.0, 0.95), day) if elev > 0 else (0.35, 0.2, 0.15)
        diffuse = tuple(c * (0.25 + 0.75 * min(1.0, elev * 4.0 + 0.2)) for c in diffuse)
    else:
        d = (-math.cos(a) * 0.5, 0.6, -0.3, 0.0)         # луна
        diffuse = (0.12, 0.14, 0.24)
    ambient = _lerp((0.08, 0.09, 0.16), (0.35, 0.35, 0.4), day)
    sky = _lerp((0.03, 0.04, 0.09), (0.53, 0.72, 0.90), day)
    sky = _lerp(sky, (0.85, 0.5, 0.3), warm * 0.55)
    return {'dir': d, 'diffuse': diffuse + (1.0,), 'ambient': ambient + (1.0,), 'sky': sky + (1.0,)}
