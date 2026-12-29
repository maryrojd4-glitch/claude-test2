"""Карта-схема зоны (вид сверху, север вверху) из готовых файлов: python zone_preview.py <игра> <spec.json> <out.png>"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
from PIL import Image, ImageDraw

import minimap
import mob_scene
import mpr_parser
import zone_gen
import zone_picture
from resfile import ResFile


def preview(game, spec, out, size=640):
    mpr = mpr_parser.parse(os.path.join(game, 'Maps', spec['name'] + '.mpr'))
    with ResFile(os.path.join(game, 'Res', 'textures.res')) as res:
        img = minimap.render(mpr, res, size).transpose(Image.FLIP_TOP_BOTTOM)
    k = size / max(mpr.world_w, mpr.world_h)
    d = ImageDraw.Draw(img)
    p = lambda x, y: (x * k, size - y * k)
    for o in mob_scene.load_mob_document(os.path.join(game, 'Maps', spec['name'] + '.mob')).objects:
        x, y = p(o.x, o.y)
        t = o.template
        color = (200, 200, 200) if t.startswith('nast') else (240, 60, 240) if t.startswith('stwa') else (
            (150, 200, 60) if t.startswith('naflbu') else (10, 50, 10))
        r = 7 if t.startswith('stwa') else 3
        d.ellipse([x - r, y - r, x + r, y + r], fill=color)
    if spec.get('picture'):                      # в описании пиксели снимка - переводим в мир
        frame = zone_picture.Frame(spec, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'zones'))
        spec = zone_picture.convert(spec, frame)
    marks = [(spec.get('deploy'), (255, 230, 0)), ((spec.get('exit') or {}).get('remove'), (255, 40, 40))]
    marks += [(e.get('remove'), (255, 40, 40)) for e in spec.get('exits') or []]
    marks += [(e.get('deploy'), (255, 230, 0)) for e in (spec.get('exits') or [])[:1]]
    for rect, color in marks:
        if rect:
            d.rectangle([p(rect[0], rect[3]), p(rect[2], rect[1])], outline=color, width=3)
    img.save(out)


if __name__ == '__main__':
    preview(sys.argv[1], zone_gen.load_spec(sys.argv[2]), sys.argv[3])
