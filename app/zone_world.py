"""Подключение своей игровой зоны к глобальной карте (Res/texts.res: map.txt и «zone <имя>»).

Зоны связаны через «дороги» - блоки «#zone <имя> <остров> edge». Выход зоны ведёт на дорогу (имя и номер выхода
дороги), выход дороги - обратно в зону. Описание берётся из раздела "world" файла zones/<name>.json:
  "world": {"id", "title", "description", "island", "position": [x,y,z], "figure",
            "exits": [ {"edge": "<существующая дорога>", "edge_exit": N},
                       {"edge": "<новая дорога>", "position": [...], "to": "<зона>", "to_exit": M,
                        "remove": [..], "deploy": [..]} ]}
  "region": {"part": "22", "polygon": [[x,y],...]} - участок на острове (см. globe_region), {"none": true} - выход
в никуда. Выходы перечислены в том же порядке, что и spec["exits"]. Во втором виде в зону <to> добавляется выход M с этими
прямоугольниками (в мировых координатах той зоны)."""
import os

import briefing_zone
import globe_region
import new_object
import zone_picture

SEPARATOR = '################################################'


class WorldError(Exception):
    pass


def _rect(r):
    return ' '.join('%g' % round(v, 2) for v in r)


def _append_to_block(text, zone, new_lines, eol):
    """Дописывает строки в конец блока зоны (до разделителя)."""
    found = briefing_zone.split_zone_block(text, zone)
    if not found:
        raise WorldError('в map.txt нет зоны «%s»' % zone)
    start, end, _ = found
    lines = text.splitlines(keepends=True)
    cut = end
    while cut > start and not lines[cut - 1].strip():
        cut -= 1
    return ''.join(lines[:cut] + [eol] + [l + eol for l in new_lines] + [eol] + lines[cut:])


def _exit_numbers(text, zone):
    found = briefing_zone.split_zone_block(text, zone)
    if not found:
        raise WorldError('в map.txt нет зоны «%s»' % zone)
    return {int(w[1]) for w in (l.split() for l in found[2]) if len(w) > 1 and w[0] == '#exit' and w[1].isdigit()}


def _open_exit(text, zone, num, new_lines, eol):
    """Заменяет выход «none 0» зоны на переход; занятый выход не трогает."""
    start, end, _ = briefing_zone.split_zone_block(text, zone)
    lines = text.splitlines(keepends=True)
    head = next(i for i in range(start, end) if lines[i].split()[:2] == ['#exit', str(num)])
    if lines[head + 1].split()[:1] != ['none']:
        raise WorldError('у зоны %s уже есть выход %d' % (zone, num))
    stop = next((i for i in range(head + 1, end) if lines[i].startswith('#exit') or lines[i].startswith('###')), end)
    return ''.join(lines[:head] + [l + eol for l in new_lines] + [eol] + lines[stop:])


def build_map_txt(text, spec, rects):
    """-> новый текст map.txt. rects = [(remove, deploy)] выходов новой зоны в мировых координатах."""
    name, world = spec['name'], spec['world']
    zid = world.get('id', name)                  # имя зоны в map.txt (gz22g); name - имена её файлов
    island = world.get('island', 'gipat')
    eol = '\r\n' if '\r\n' in text else '\n'
    if briefing_zone.split_zone_block(text, zid):
        raise WorldError('зона «%s» уже есть в map.txt' % zid)
    if len(rects) != len(world['exits']):
        raise WorldError('число выходов в "world" и в "exits" различается')
    pos = lambda p: ' '.join('%.3f' % v for v in p)

    zone = ['#zone %s %s game' % (zid, island), '#res', '%s %s' % (name, name), '#maps',
            '%d %d' % (spec['size'][0], spec['size'][1]), '%smap zone1quest' % name]
    if world.get('figure'):
        zone += ['#figure', world['figure']]
    zone += ['#position', pos(world['position'])]
    roads = []                                   # новые дороги
    for n, (link, (remove, deploy)) in enumerate(zip(world['exits'], rects), 1):
        if link.get('none'):                     # выход пока никуда не ведёт: только точка появления
            zone += ['', '#exit %d' % n, 'none 0', '#deploy', _rect(deploy), '#view', '%g' % spec.get('view', 0)]
            continue
        edge = link['edge']
        if 'to' not in link:                     # добавляем направление на существующую дорогу
            num = int(link['edge_exit'])
            if num in _exit_numbers(text, edge):
                raise WorldError('у дороги %s уже есть выход %d' % (edge, num))
            text = _append_to_block(text, edge, ['## To %s' % zid, '#exit %d' % num, '%s %d' % (zid, n)], eol)
        else:                                    # новая дорога между нашей зоной и зоной to
            num, to, m = 1, link['to'], int(link['to_exit'])
            if briefing_zone.split_zone_block(text, edge):
                raise WorldError('дорога %s уже есть' % edge)
            new = ['## To %s' % zid, '#exit %d' % m, '%s 2' % edge, '#deploy', _rect(link['deploy']),
                   '#remove', _rect(link['remove']), '#view', '%g' % link.get('view', 0)]
            if m in _exit_numbers(text, to):        # выход «никуда» у своей же зоны превращается в переход
                text = _open_exit(text, to, m, new, eol)
            else:
                text = _append_to_block(text, to, new, eol)
            roads += [SEPARATOR, '', '## WAY %s - %s' % (zid, to), '#zone %s %s edge' % (edge, island),
                      '#position', pos(link['position']), '', '#exit 1', '%s %d' % (zid, n), '',
                      '#exit 2', '%s %d' % (to, m), '']
        zone += ['', '#exit %d' % n, '%s %d' % (edge, num), '#deploy', _rect(deploy), '#remove', _rect(remove),
                 '#view', '%g' % spec.get('view', 0)]
    # новые блоки - сразу после первой дороги из описания
    anchor = next(e.get('to') or e['edge'] for e in world['exits'] if not e.get('none'))
    end = briefing_zone.split_zone_block(text, anchor)[1]
    lines = text.splitlines(keepends=True)
    block = [SEPARATOR, '', '## %s' % zid] + zone + [''] + roads
    return ''.join(lines[:end] + [l + eol for l in block] + lines[end:])


def connect(game, spec, base_dir='.'):
    """Подключает уже созданную зону в копии игры game. Оригинал texts.res сохраняется как texts.res.bak."""
    low = {n.lower(): os.path.join(game, n) for n in os.listdir(game)}
    name, world = spec['name'], spec.get('world')
    if not world:
        raise WorldError('в описании зоны нет раздела "world"')
    zid = world.get('id', name)
    if not os.path.isfile(os.path.join(low['maps'], name + '.mpr')):
        raise WorldError('сначала создайте зону: нет Maps/%s.mpr' % name)
    texts = os.path.join(low['res'], 'texts.res')
    old = briefing_zone._text_of(texts, 'map.txt')
    s = spec
    if spec.get('picture'):
        s = zone_picture.convert(spec, zone_picture.Frame(spec, base_dir))
    new = build_map_txt(old, s, [(e['remove'], e['deploy']) for e in s['exits']])
    done = []
    if world.get('region'):                      # свой участок на острове глобальной карты
        g = world['region']
        name_fig, _mid = globe_region.add_region(os.path.join(low['res'], 'figures.res'), g['polygon'], g['part'])
        if name_fig != world.get('figure'):
            raise WorldError('"figure" должен быть %s' % name_fig)
        done.append('Res/figures.res: участок %s на глобальной карте' % name_fig)
    title = '%s\r\n%s\r\n' % (world['title'], world.get('description', ''))
    new_object._rewrite_res(texts, texts, {'map.txt': new.encode('cp1251'), 'zone %s' % zid: title.encode('cp1251')})
    if briefing_zone._text_of(texts, 'map.txt') != new:
        raise WorldError('проверка записи map.txt не прошла')
    return done + ['Res/texts.res: map.txt (зона %s и дороги), «zone %s»' % (zid, zid)]
