"""Карта острова на глобальной карте: <остров>map.mmp (512×512, A1RGB5, с жёлтыми границами зон) и
<остров>mapg.mmp (та же без границ). Границы зон нарисованы прямо в текстуре, поэтому для новой зоны границу
дорисовывают в ней (проверено по данным игры: gipatmap = gipatmapg + жёлтые линии)."""
import struct

from PIL import Image, ImageDraw

import items_info
import mmp_parser
import new_object

ISLANDS = {'gipat': 'Гипат', 'ingos': 'Ингос', 'suslanger': 'Суслангер'}
HEADER = 76
DEFAULT_BORDER = (255, 221, 0)


def tex_names(island):
    return island + 'map', island + 'mapg'


def load(res_path, name):
    raw = items_info.read_res(res_path, name + '.mmp')
    m = mmp_parser.parse(raw)
    w, h, px = m.rgba_mip0()
    return Image.frombytes('RGBA', (w, h), px), m.format


def pack_a1rgb5(img):
    """PIL RGBA -> bytes A1RGB5 (little endian)."""
    px = img.convert('RGBA').tobytes()
    out = bytearray(len(px) // 2)
    for i in range(0, len(px), 4):
        r, g, b, a = px[i:i + 4]
        v = ((1 if a >= 128 else 0) << 15) | ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3)
        out[i // 2] = v & 255
        out[i // 2 + 1] = v >> 8
    return bytes(out)


def build_mmp(original, img):
    """Файл .mmp с теми же заголовком и мип-уровнями (512 и 256), но новыми пикселями; формат только A1RGB5."""
    m = mmp_parser.parse(original)
    if m.format != 'a1rgb5':
        raise ValueError('ожидался A1RGB5, а формат %s' % m.format)
    w, h = img.size
    levels = [img.convert('RGBA')]
    levels.append(levels[0].resize((w // 2, h // 2), Image.BOX))
    body = b''.join(pack_a1rgb5(l) for l in levels)
    if HEADER + len(body) != len(original):
        raise ValueError('размер не совпал с оригиналом (%d != %d)' % (HEADER + len(body), len(original)))
    return original[:HEADER] + body


def border_color(img):
    """Средний цвет существующих жёлтых границ (нужен, чтобы новые не отличались)."""
    px = img.convert('RGB').tobytes()
    sel = [(px[i], px[i + 1], px[i + 2]) for i in range(0, len(px), 3)
           if px[i] > 220 and 170 < px[i + 1] < 245 and px[i + 2] < 60]
    if not sel:
        return DEFAULT_BORDER
    n = len(sel)
    return tuple(sum(c[k] for c in sel) // n for k in range(3))


def draw_border(img, pts, color=None, width=4, closed=True):
    """Рисует границу по вершинам pts (в пикселях текстуры) поверх копии img."""
    out = img.copy()
    if len(pts) < 2:
        return out
    color = color or border_color(img)
    d = ImageDraw.Draw(out)
    seq = list(pts) + ([pts[0]] if closed else [])
    d.line(seq, fill=tuple(color) + (255,), width=width, joint='curve')
    for p in seq:   # скруглённые стыки
        r = width / 2.0
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=tuple(color) + (255,))
    return out


def save(res_path, island, img):
    name = tex_names(island)[0]
    original = items_info.read_res(res_path, name + '.mmp')
    new_object._rewrite_res(str(res_path), str(res_path), {name + '.mmp': build_mmp(original, img)})


def parse_points(map_txt, island):
    """Опорные точки острова из map.txt: [(метка, x, y, z)] — зоны с ненулевой '#position' и '#quest'."""
    import re
    sfx = {'gipat': 'g', 'ingos': 'k', 'suslanger': 'h'}[island]
    out = []
    for m in re.finditer(r'(?m)^#zone\s+(\S+)\s+%s\s+(game|brief|edge)[\s\S]*?#position\s*\n\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)' % island, map_txt):
        x, y, z = float(m.group(3)), float(m.group(4)), float(m.group(5))
        if (x, y, z) != (0, 0, 0):
            out.append(('зона ' + m.group(1), x, y, z))
    for m in re.finditer(r'(?m)^#quest\s+(\S+)\s*\n\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)', map_txt):
        if m.group(1).endswith(sfx):
            out.append(('квест ' + m.group(1), float(m.group(2)), float(m.group(3)), float(m.group(4))))
    return out


def solve_affine(refs):
    """refs: [((x, y), (px, py))] — минимум 2. Возвращает (ax, bx, ay, by): px = ax*x + bx, py = ay*y + by
    (метод наименьших квадратов по каждой оси отдельно, оси не смешиваются)."""
    def fit(pairs):
        n = len(pairs)
        sx = sum(a for a, _ in pairs); sy = sum(b for _, b in pairs)
        sxx = sum(a * a for a, _ in pairs); sxy = sum(a * b for a, b in pairs)
        den = n * sxx - sx * sx
        if abs(den) < 1e-9:
            raise ValueError('опорные точки совпадают по одной из осей')
        a = (n * sxy - sx * sy) / den
        return a, (sy - a * sx) / n
    ax, bx = fit([(r[0][0], r[1][0]) for r in refs])
    ay, by = fit([(r[0][1], r[1][1]) for r in refs])
    return ax, bx, ay, by


def to_pixel(aff, x, y):
    return aff[0] * x + aff[1], aff[2] * y + aff[3]


def to_world(aff, px, py):
    if abs(aff[0]) < 1e-9 or abs(aff[2]) < 1e-9:
        raise ValueError('вырожденная привязка')
    return (px - aff[1]) / aff[0], (py - aff[3]) / aff[2]
