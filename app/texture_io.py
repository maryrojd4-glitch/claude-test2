"""Обмен текстурами между форматами: игровой .mmp, .dds и .png (чтение и запись во все стороны).

DDS пишем двух видов: DXT1 (без прозрачности, с мип-уровнями, как в игре) и несжатый ARGB8 (с прозрачностью).
Читаем DDS через Pillow (DXT1/3/5 и несжатые)."""
import struct

import numpy as np
from PIL import Image

import mmp_parser
import mmp_writer

FORMATS = ('png', 'dds', 'mmp')


def mmp_to_image(data):
    w, h, rgba = mmp_parser.parse(data).rgba_mip0()
    return Image.frombytes('RGBA', (w, h), bytes(rgba))


def _has_alpha(img):
    return np.asarray(img.convert('RGBA'))[..., 3].min() < 255


def dds_bytes(img, fmt=None):
    """fmt: 'dxt1' | 'argb8' | None (авто: DXT1, если нет прозрачности и размеры кратны 4)."""
    img = img.convert('RGBA')
    w, h = img.size
    if fmt is None:
        fmt = 'argb8' if _has_alpha(img) or w % 4 or h % 4 else 'dxt1'
    sizes = mmp_writer._mip_sizes(w, h, 4 if fmt == 'dxt1' else 1)
    body = bytearray()
    for mw, mh in sizes:
        m = img if (mw, mh) == (w, h) else img.resize((mw, mh), Image.BOX)
        a = np.asarray(m, dtype=np.uint8)
        body += mmp_writer.encode_dxt1(a[..., :3]) if fmt == 'dxt1' else a[..., [2, 1, 0, 3]].tobytes()
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000                      # CAPS|HEIGHT|WIDTH|PIXELFORMAT|MIPMAPCOUNT
    if fmt == 'dxt1':
        flags |= 0x80000                                            # LINEARSIZE
        pitch = max(1, w // 4) * max(1, h // 4) * 8
        pf = struct.pack('<2I4s5I', 32, 0x4, b'DXT1', 0, 0, 0, 0, 0)
    else:
        flags |= 0x8
        pitch = w * 4
        pf = struct.pack('<2I4s5I', 32, 0x41, b'\0\0\0\0', 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    head = b'DDS ' + struct.pack('<7I', 124, flags, h, w, pitch, 0, len(sizes)) + b'\0' * 44 + pf + \
        struct.pack('<5I', 0x1000 | 0x400000 | 0x8, 0, 0, 0, 0)
    return head + bytes(body)


def load_image(path):
    """PNG/JPG/DDS/MMP -> PIL RGBA."""
    low = str(path).lower()
    if low.endswith('.mmp'):
        with open(path, 'rb') as f:
            return mmp_to_image(f.read())
    im = Image.open(path)
    im.load()
    return im.convert('RGBA')


def save_image(img, path, mmp_format='argb8'):
    """Сохраняет по расширению: .png, .dds или .mmp. Возвращает байты/формат для информации."""
    low = str(path).lower()
    if low.endswith('.mmp'):
        data = mmp_writer.write_mmp(img, mmp_format)
    elif low.endswith('.dds'):
        data = dds_bytes(img)
    else:
        buf = __import__('io').BytesIO()
        img.convert('RGBA').save(buf, 'PNG')
        data = buf.getvalue()
    with open(path, 'wb') as f:
        f.write(data)
    return len(data)


def export_all(img, base):
    """base без расширения -> base.png, base.dds, base.mmp."""
    return {ext: save_image(img, '%s.%s' % (base, ext)) for ext in FORMATS}
