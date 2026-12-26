"""Тест текстур экрана лагеря: рисует на каждой текстуре камп-экрана своё имя и свой цвет и пишет textures.res в КОПИЮ.
Использование: python tools/make_camp_texture_test.py <Res/textures.res исходный> <выходной textures.res>
Прозрачность сохраняется, размер 256x256, формат ARGB8. Оригинал не меняется."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import mmp_writer
import new_object
import texture_io
from resfile import ResFile

NAMES = ['campslots', 'campinfo', 'inventory01', 'inventory02', 'inventorym01', 'inventorym02',
         'camp1', 'camp2', 'camp3', 'camp4', 'campm1', 'campm2', 'campm3', 'campm4', 'changehero', 'paneltent00']
COLORS = [(255, 0, 0), (0, 200, 0), (0, 80, 255), (255, 220, 0), (255, 0, 255), (0, 220, 220), (255, 128, 0), (140, 0, 255),
          (160, 255, 0), (255, 100, 150), (0, 140, 90), (120, 120, 255), (200, 120, 40), (255, 255, 255), (90, 90, 90), (255, 160, 160)]


def font(size):
    for p in ('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 'C:/Windows/Fonts/arialbd.ttf'):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def tinted(img, color, label):
    a = np.asarray(img.convert('RGBA'), dtype=np.float32)
    col = np.array(color, dtype=np.float32)
    a[..., :3] = a[..., :3] * 0.35 + col * 0.65
    out = Image.fromarray(a.astype(np.uint8), 'RGBA')
    mask = np.asarray(img.convert('RGBA'))[..., 3] > 0
    layer = Image.new('RGBA', out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f = font(30)
    for y in range(8, out.size[1], 64):
        d.text((6, y), label, fill=(0, 0, 0, 255), font=f)
        d.text((4, y - 2), label, fill=(255, 255, 255, 255), font=f)
    arr = np.asarray(layer).copy()
    arr[..., 3] = np.where(mask, arr[..., 3], 0)
    return Image.alpha_composite(out, Image.fromarray(arr, 'RGBA'))


def main(src, dst):
    res = ResFile(src)
    repl = {}
    try:
        for n, col in zip(NAMES, COLORS):
            fn = n + '.mmp'
            with res.open(fn) as f:
                im = texture_io.mmp_to_image(f.read())
            repl[fn] = mmp_writer.write_mmp(tinted(im, col, n), 'argb8')
    finally:
        res.close()
    new_object._rewrite_res(src, dst, repl)
    print('готово: %d текстур -> %s' % (len(repl), dst))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
