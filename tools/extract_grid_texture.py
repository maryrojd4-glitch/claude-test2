"""Достаёт из textures.res картинку с узлом (inventorym01) и кладёт отдельным файлом textures/eigrid.mmp для подложки сетки.
Использование: python tools/extract_grid_texture.py <Res/textures.res (оригинал)> <папка textures>"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
from resfile import ResFile


def main(src, outdir):
    res = ResFile(src)
    try:
        with res.open('inventorym01.mmp') as f:
            data = f.read()
    finally:
        res.close()
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, 'eigrid.mmp'), 'wb') as f:
        f.write(data)
    print('eigrid.mmp: %d байт' % len(data))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
