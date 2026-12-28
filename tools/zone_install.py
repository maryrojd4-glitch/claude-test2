"""Ставит сгенерированную зону в КОПИЮ игры.

  python zone_install.py <папка игры> <описание.json> [--test-start]

--test-start: только для проверки — старт «Новой игры» (зона gz1g) перенаправляется на новую зону.
Оригиналы textures.res и texts.res сохраняются рядом как .bak."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import briefing_zone
import safesave
import zone_factory
from resfile import ResFile


def read_map_txt(texts_res):
    return briefing_zone._text_of(texts_res, 'map.txt')


def write_res_text(res_path, name, text):
    safesave.backup_once(res_path)
    with ResFile(res_path, 'a') as res:
        with res.open(name, 'w') as f:
            f.write(text.encode('cp1251'))
    assert briefing_zone._text_of(res_path, name) == text, 'проверка записи map.txt не прошла'


def redirect_start(text, name, deploy, view):
    """gz1g: '#res zone1 zone1' -> новая зона, прямоугольник входа выхода 1 -> точка появления."""
    start, end, blk = briefing_zone.split_zone_block(text, 'gz1g')
    out = list(blk)
    eol = '\r\n' if out[0].endswith('\r\n') else '\n'
    i = next(i for i, l in enumerate(out) if l.strip() == '#res')
    out[i + 1] = '%s %s%s' % (name, name, eol)
    e = next(i for i, l in enumerate(out) if l.split()[:2] == ['#exit', '1'])
    d = next(i for i in range(e, len(out)) if out[i].strip() == '#deploy')
    out[d + 1] = ' '.join('%g' % v for v in deploy) + eol
    v = next(i for i in range(e, len(out)) if out[i].strip() == '#view')
    out[v + 1] = '%g%s' % (view, eol)
    lines = text.splitlines(keepends=True)
    return ''.join(lines[:start] + out + lines[end:])


def main(game, spec_path, test_start):
    with open(spec_path, encoding='utf-8') as f:
        spec = json.load(f)
    sub = {n.lower(): os.path.join(game, n) for n in os.listdir(game)}
    maps, res = sub['maps'], sub['res']
    name = spec['name']
    tex, texts = os.path.join(res, 'textures.res'), os.path.join(res, 'texts.res')
    zone_factory.create_zone(maps, spec.get('template', 'zone1'), name, spec['size'][0], spec['size'][1],
                             spec.get('level', 8.0), textures_res=tex)
    cx, cy = spec['size'][0] * 16, spec['size'][1] * 16
    deploy = spec.get('deploy', [cx - 4, cy - 4, cx + 4, cy + 4])
    if test_start:
        write_res_text(texts, 'map.txt', redirect_start(read_map_txt(texts), name, deploy, spec.get('view', 90)))
    print('зона %s установлена, вход %s' % (name, deploy))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], '--test-start' in sys.argv)
