"""Убирает рисунок пустых ячеек нижней полосы экрана «Экипировка» (рамка с гербом) в текстурах inventory01/02 и inventorym01/02:
область ячейки (атлас 0..128 x 128..256, ячейка 100x100 с отступом ~14) закрашивается «чистым камнем», собранным из кусочков поля вокруг рамки.
Пишет textures.res в КОПИЮ. Использование: python tools/make_strip_plain.py <textures.res исходный> <выходной textures.res>"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import numpy as np
from PIL import Image, ImageFilter

import mmp_writer
import new_object
import texture_io
from resfile import ResFile

NAMES = ['inventory01', 'inventory02', 'inventorym01', 'inventorym02']
TX, TY = 0, 128            # плитка ячейки в атласе
HOLE = (8, 8, 120, 120)    # что закрашиваем внутри плитки


def plain(im):
    im = im.convert('RGBA')
    px = np.asarray(im).copy()
    tile = px[TY:TY + 128, TX:TX + 128].copy()
    rnd = random.Random(7)
    # чистое поле: левый и нижний/верхний пояс вне рамки
    donors = [(4, 30, 20, 98), (30, 112, 100, 126), (30, 1, 100, 12)]
    x0, y0, x1, y1 = HOLE
    B = 10
    out = tile.copy()
    for by in range(y0, y1, B):
        for bx in range(x0, x1, B):
            a, b, c, d = rnd.choice(donors)
            sx = rnd.randint(a, max(a, c - B)); sy = rnd.randint(b, max(b, d - B))
            patch = tile[sy:sy + B, sx:sx + B]
            h = min(B, y1 - by); w = min(B, x1 - bx)
            out[by:by + h, bx:bx + w] = patch[:h, :w]
    img = Image.fromarray(out, 'RGBA')
    soft = img.filter(ImageFilter.GaussianBlur(1.6))
    m = np.zeros((128, 128), np.uint8); m[y0 + 4:y1 - 4, x0 + 4:x1 - 4] = 255
    mask = Image.fromarray(m, 'L').filter(ImageFilter.GaussianBlur(4))
    res = Image.composite(soft, Image.fromarray(tile, 'RGBA'), mask)
    px[TY:TY + 128, TX:TX + 128] = np.asarray(res)
    return Image.fromarray(px, 'RGBA')


def main(src, dst):
    res = ResFile(src)
    repl = {}
    try:
        for n in NAMES:
            fn = n + '.mmp'
            with res.open(fn) as f:
                im = texture_io.mmp_to_image(f.read())
            repl[fn] = mmp_writer.write_mmp(plain(im), 'argb8')
    finally:
        res.close()
    new_object._rewrite_res(src, dst, repl)
    print('готово: %s -> %s' % (', '.join(NAMES), dst))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
