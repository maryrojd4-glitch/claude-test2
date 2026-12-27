"""Достаёт из textures.res картинку с узлом (inventorym01) и кладёт отдельным файлом textures/eigrid.bmp для подложки сетки.
Использование: python tools/extract_grid_texture.py <Res/textures.res (оригинал)> <папка textures>"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import texture_io
from resfile import ResFile


def main(src, outdir):
    res = ResFile(src)
    try:
        with res.open('inventorym01.mmp') as f:
            data = f.read()
    finally:
        res.close()
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, 'eigrid.bmp')
    texture_io.mmp_to_image(data).convert('RGB').transpose(1).save(out)   # игра сначала ищет textures\\<имя>.bmp
    print('eigrid.bmp: %d байт' % os.path.getsize(out))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
