"""Ставит сгенерированную зону в КОПИЮ игры.

  python zone_install.py <папка игры> <описание.json> [--world] [--test-map | --test-start]

--world: подключить зону к глобальной карте (раздел "world" описания).

--test-start: только для проверки — старт «Новой игры» (зона gz1g) перенаправляется на новую зону.
Оригиналы textures.res и texts.res сохраняются рядом как .bak."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import briefing_zone
import minimap
import mmp_writer
import mpr_parser
import safesave
import zone_gen
import zone_picture
import zone_world
import mob_parser
import mob_scene
from resfile import ResFile


def read_map_txt(texts_res):
    return briefing_zone._text_of(texts_res, 'map.txt')


def write_res_text(res_path, name, text):
    safesave.backup_once(res_path)
    with ResFile(res_path, 'a') as res:
        with res.open(name, 'w') as f:
            f.write(text.encode('cp1251'))
    assert briefing_zone._text_of(res_path, name) == text, 'проверка записи map.txt не прошла'


def redirect_start(text, spec):
    """Только для проверки: зона gz1g (туда ведёт «Новая игра») показывает на новую зону.
    Выход 1 — точка появления, выход 2 (в игре — «to base») — выход из новой зоны."""
    start, end, blk = briefing_zone.split_zone_block(text, 'gz1g')
    out = list(blk)
    eol = '\r\n' if out[0].endswith('\r\n') else '\n'
    rect = lambda r: ' '.join('%g' % v for v in r) + eol

    def after(tag, frm=0):
        return next(i for i in range(frm, len(out)) if out[i].strip() == tag) + 1
    name = spec['name']
    out[after('#res')] = '%s %s%s' % (name, name, eol)
    m = after('#maps')
    out[m] = '%d %d%s' % (spec['size'][0], spec['size'][1], eol)
    out[m + 1] = '%smap zone1quest%s' % (name, eol)
    e1 = next(i for i, l in enumerate(out) if l.split()[:2] == ['#exit', '1'])
    out[after('#deploy', e1)] = rect(spec['deploy'])
    out[after('#view', e1)] = '%g%s' % (spec.get('view', 0), eol)
    exits = spec.get('exits') or []
    if len(exits) > 1:                   # два выхода из картинки: первый (он же старт) и второй
        for n, e in enumerate(exits[:2], 1):
            i = next(i for i, l in enumerate(out) if l.split()[:2] == ['#exit', str(n)])
            out[i + 1] = '%s %d%s' % (e.get('to', 'bz1g'), e.get('to_exit', 1), eol)
            d = after('#deploy', i)
            out[d] = rect(e['deploy'])
            if n == 1:
                v = after('#view', i)
                if e.get('remove'):
                    out[v + 1:v + 1] = ['#remove' + eol, rect(e['remove'])]
            elif e.get('remove'):
                out[after('#remove', i)] = rect(e['remove'])
            else:                                  # выход «никуда»: прямоугольника перехода нет
                r = after('#remove', i)
                del out[r - 1:r + 1]
    ex = spec.get('exit')
    if ex:
        e2 = next(i for i, l in enumerate(out) if l.split()[:2] == ['#exit', '2'])
        out[after('#deploy', e2)] = rect(ex['deploy'])
        out[after('#remove', e2)] = rect(ex['remove'])
    lines = text.splitlines(keepends=True)
    return ''.join(lines[:start] + out + lines[end:])


def peaceful(mob_path):
    """Только для проверки проходов: убирает из копии соседней локации существ, всех существ (они убивают начального героя)."""
    with open(mob_path, 'rb') as f:
        fields = mob_parser.parse_chunks(f.read())
    sec = mob_scene._find_objsection(fields)
    gone = [c for c in sec.children if c.name == 'ID_UNIT']
    sec.children = [c for c in sec.children if c not in gone]
    with open(mob_path, 'wb') as f:
        f.write(mob_parser.write_chunks(fields))
    print('TEST ONLY: removed', len(gone), 'units from', os.path.basename(mob_path))


def move_deploy(text, zone, num, rect):
    """Только для проверки: переносит точку появления у выхода num зоны."""
    start, end, blk = briefing_zone.split_zone_block(text, zone)
    out = list(blk)
    head = next(i for i, l in enumerate(out) if l.split()[:2] == ['#exit', num])
    d = next(i for i in range(head, len(out)) if out[i].strip() == '#deploy')
    out[d + 1] = ' '.join('%g' % v for v in rect) + ('\r\n' if out[d + 1].endswith('\r\n') else '\n')
    lines = text.splitlines(keepends=True)
    return ''.join(lines[:start] + out + lines[end:])


def walk_to_map(text):
    """Только для проверки: в gz1g герой появляется рядом с выходом, а выход ведёт сразу на глобальную карту."""
    start, end, blk = briefing_zone.split_zone_block(text, 'gz1g')
    out = list(blk)
    eol = '\r\n' if out[0].endswith('\r\n') else '\n'
    e1 = next(i for i, l in enumerate(out) if l.split()[:2] == ['#exit', '1'])
    d = next(i for i in range(e1, len(out)) if out[i].strip() == '#deploy')
    out[d + 1] = '184 101 190 108' + eol
    v = next(i for i in range(e1, len(out)) if out[i].strip() == '#view')
    out[v + 1] = '0' + eol                          # камера на север: выход - «вверх» по экрану
    e2 = next(i for i, l in enumerate(out) if l.split()[:2] == ['#exit', '2'])
    out[e2 + 1] = 'gz1g_bz1g 1' + eol
    lines = text.splitlines(keepends=True)
    return ''.join(lines[:start] + out + lines[end:])


def add_minimap(game_res, maps, name, spec=None, base_dir='.'):
    tex = os.path.join(game_res, 'textures.res')
    if spec and spec.get('picture'):
        img = zone_picture.minimap(zone_picture.Frame(spec, base_dir))
    else:
        mpr = mpr_parser.parse(os.path.join(maps, name + '.mpr'))
        with ResFile(tex) as res:
            img = minimap.render(mpr, res)
    data = mmp_writer.write_mmp(img, 'dxt1')
    with ResFile(tex, 'a') as res:
        with res.open(name + 'map.mmp', 'w') as f:
            f.write(data)


def main(game, spec_path, test_start, spawn='', world=False, test_map=False):
    spec = zone_gen.load_spec(spec_path)
    sub = {n.lower(): os.path.join(game, n) for n in os.listdir(game)}
    maps, res = sub['maps'], sub['res']
    texts = os.path.join(res, 'texts.res')
    base_dir = os.path.dirname(os.path.abspath(spec_path))
    prev = spec.get('after')                     # зона продолжает другую свою зону - сначала ставим её
    if prev and not os.path.isfile(os.path.join(maps, zone_gen.load_spec(os.path.join(base_dir, prev + '.json'))['name'] + '.mpr')):
        main(game, os.path.join(base_dir, prev + '.json'), False, world=True)
    if 'deploy' not in spec and 'picture' not in spec:
        cx, cy = spec['size'][0] * 16, spec['size'][1] * 16
        spec['deploy'] = [cx - 4, cy - 4, cx + 4, cy + 4]
    original = spec
    report = zone_gen.generate(spec, game, base_dir)
    add_minimap(res, maps, spec['name'], spec, base_dir)
    if spec.get('picture'):                      # в map.txt идут уже мировые координаты
        r = report['rects']
        spec = dict(spec, deploy=r['deploy'], exits=[dict(e, remove=a, deploy=d)
                    for e, (a, d) in zip(spec['exits'], r['exits'])])
    if test_start:
        if spawn and ':' not in spawn:             # проверка: поставить Зака в другую точку (зона та же)
            x, y = (float(v) for v in spawn.split(','))
            spec = dict(spec, deploy=[x - 3, y - 3, x + 3, y + 3])
            if spec.get('exits'):
                spec['exits'] = [dict(spec['exits'][0], deploy=spec['deploy'])] + spec['exits'][1:]
        write_res_text(texts, 'map.txt', redirect_start(read_map_txt(texts), spec))
    if world:
        for line in zone_world.connect(game, original, base_dir):
            print(line)
    if test_start and ':' in spawn:                # проверка: "зона:выход:x,y" - куда прибывать через этот выход
        zone, num, xy = spawn.split(':')
        x, y = (float(v) for v in xy.split(','))
        write_res_text(texts, 'map.txt', move_deploy(read_map_txt(texts), zone, num, [x - 2, y - 2, x + 2, y + 2]))
    if '--test-peaceful' in sys.argv:
        peaceful(os.path.join(game, 'Maps', 'zone4.mob'))
    if test_map:                                   # проверка: «Новая игра» - у выхода из Развалин на глобальную карту
        write_res_text(texts, 'map.txt', walk_to_map(read_map_txt(texts)))
    print('ZONE', spec['name'], json.dumps(report))
    if report.get('exit_reachable') is False:
        raise SystemExit('выход недостижим из точки появления')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], '--test-start' in sys.argv,
         next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--spawn=')), ''),
         '--world' in sys.argv, '--test-map' in sys.argv)
