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
