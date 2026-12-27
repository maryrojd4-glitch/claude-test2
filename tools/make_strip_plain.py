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
HOLE = (21, 21, 107, 107)  # что закрашиваем внутри плитки (рамка с гербом); верхняя/нижняя тёмные полосы и поля остаются родными


def wrap_noise(rng, size, sigma):
    """Периодический (бесшовный) шум: белый шум, размытый гауссом в частотной области."""
    n = rng.standard_normal((size, size))
    fx = np.fft.fftfreq(size)[:, None]; fy = np.fft.fftfreq(size)[None, :]
    g = np.exp(-2 * (np.pi ** 2) * (sigma ** 2) * (fx ** 2 + fy ** 2))
    out = np.real(np.fft.ifft2(np.fft.fft2(n) * g))
    return (out - out.mean()) / (out.std() + 1e-9)


def plain(im):
    """Дыра в плитке заполняется бесшовным камнем: яркость/цвет берутся со статистики чистого поля вокруг рамки,
    рисунок - многооктавный периодический шум (крупные пятна + мелкое зерно). По краю дыры мягкое смешивание."""
    im = im.convert('RGBA')
    px = np.asarray(im).copy()
    tile = px[TY:TY + 128, TX:TX + 128].astype(np.float32)
    donors = [(8, 30, 19, 98), (109, 30, 120, 98)]
    sample = np.concatenate([tile[b:d, a:c, :3].reshape(-1, 3) for a, b, c, d in donors])
    mean = sample.mean(axis=0); rel = float(sample.mean(axis=1).std() / sample.mean())
    rng = np.random.default_rng(11)
    lum = 0.18 * wrap_noise(rng, 128, 16) + 0.55 * wrap_noise(rng, 128, 4.5) + 0.45 * wrap_noise(rng, 128, 1.0)
    lum = lum / lum.std()
    stone = mean[None, None, :] * (1.0 + lum[..., None] * rel * 1.1)   # множитель сохраняет оттенок
    # лёгкая тёмная «лепнина» по краю плитки не нужна: края остаются родными
    x0, y0, x1, y1 = HOLE
    m = np.zeros((128, 128), np.float32); m[y0:y1, x0:x1] = 1.0
    from PIL import ImageFilter as F
    m = np.asarray(Image.fromarray((m * 255).astype(np.uint8), 'L').filter(F.GaussianBlur(2.5))).astype(np.float32) / 255.0
    out = tile.copy()
    out[..., :3] = tile[..., :3] * (1 - m[..., None]) + stone * m[..., None]
    out = np.clip(out, 0, 255).astype(np.uint8)
    px[TY:TY + 128, TX:TX + 128] = out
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
