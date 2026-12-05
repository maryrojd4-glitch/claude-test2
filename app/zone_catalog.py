"""Свойства зоны в map.txt: тип неба (normal/cave — «подземелье»), погода, фигура и позиция на глобусе.

Формат (из заголовка map.txt игры): после '#zone имя остров тип' идут теги, у каждого значение на следующей строке:
  #res (карта и mob) · #maps (размер в секторах; миникарта и картинка заданий) · #camera · #figure (фигура зоны на
  глобальной карте, только одиночная игра) · #position (x y z на глобусе) · #weather none|rain|snow|tornado
  (по умолчанию rain) · #sky normal|cave (по умолчанию normal) · #restrict · затем #exit …
Подземелья оригинала: 9 зон (gz5g, gz10g, gz14k, gz16h, gz20g и брифинги bz7g, bz11k, bz14h, bz18h) —
у всех '#sky cave' и '#weather none'; ничего специфичного для подземелий в самих .mob/.mpr не найдено
(ID_WORLD_SET одинаков: ambient 0.2, sun 0.6), так что стены/темнота — содержимое карты, а режим «пещера» — тег неба."""
import briefing_zone

SINGLE_TAGS = ('#res', '#maps', '#camera', '#figure', '#position', '#weather', '#sky', '#restrict', '#passtime')
HEADER_TAGS = {'#res': 1, '#maps': 2, '#camera': 1, '#figure': 1, '#position': 1, '#weather': 1, '#sky': 1,
               '#restrict': 1}
WEATHERS = ('rain', 'none', 'snow', 'tornado')
SKIES = ('normal', 'cave')


class CatalogError(Exception):
    pass


def _header_span(lines):
    """Индексы (первая строка после '#zone', конец заголовка): заголовок кончается на первом '#exit'/комментарии '##'."""
    end = len(lines)
    for i in range(1, len(lines)):
        s = lines[i].strip()
        if s.startswith('#exit') or s.startswith('##') or s.startswith('#quest'):
            end = i
            break
    return 1, end


def get_props(text, zone):
    sp = briefing_zone.split_zone_block(text, zone)
    if sp is None:
        raise CatalogError('зона %s не найдена в map.txt' % zone)
    _s, _e, block = sp
    zi = next(i for i, ln in enumerate(block) if ln.split()[:1] == ['#zone'])
    head = block[zi:]
    a, b = _header_span(head)
    props = {'zone_line': head[0].split()}
    i = a
    while i < b:
        tag = head[i].strip()
        if tag in HEADER_TAGS:
            n = HEADER_TAGS[tag]
            props[tag[1:]] = [head[i + 1 + k].strip() for k in range(n) if i + 1 + k < b]
            i += 1 + n
        else:
            i += 1
    return props


def set_prop(text, zone, tag, values):
    """Записывает тег зоны (values — список строк значения; None — убрать тег). Остальной текст не трогается."""
    tag = tag if tag.startswith('#') else '#' + tag
    if tag not in HEADER_TAGS:
        raise CatalogError('тег %s не поддерживается' % tag)
    sp = briefing_zone.split_zone_block(text, zone)
    if sp is None:
        raise CatalogError('зона %s не найдена в map.txt' % zone)
    start, end, block = sp
    zi = next(i for i, ln in enumerate(block) if ln.split()[:1] == ['#zone'])
    nl = '\r\n' if block[zi].endswith('\r\n') else '\n'
    a, b = _header_span(block[zi:])
    a += zi; b += zi
    i = a
    found = None
    while i < b:
        if block[i].strip() == tag:
            found = i
            break
        i += 1
    n = HEADER_TAGS[tag]
    new = [] if values is None else [tag + nl] + [v.strip() + nl for v in values]
    if found is not None:
        block[found:found + 1 + n] = new
    elif new:
        # вставка после последнего значения заголовка (до первой пустой/комментарной строки)
        pos = a
        j = a
        while j < b:
            if block[j].strip() in HEADER_TAGS:
                pos = j + 1 + HEADER_TAGS[block[j].strip()]
                j = pos
            else:
                j += 1
        block[pos:pos] = new
    lines = text.splitlines(keepends=True)
    return ''.join(lines[:start] + block + lines[end:])


def set_cave(text, zone, cave):
    """Подземелье: '#sky cave' + '#weather none'; обычная зона: sky normal убирается, погода по умолчанию (rain)."""
    if cave:
        text = set_prop(text, zone, '#weather', ['none'])
        return set_prop(text, zone, '#sky', ['cave'])
    text = set_prop(text, zone, '#sky', None)
    return text


def set_globe(text, zone, figure=None, position=None):
    if figure is not None:
        text = set_prop(text, zone, '#figure', [figure] if figure else None)
    if position is not None:
        text = set_prop(text, zone, '#position', ['%g %g %g' % tuple(position)])
    return text


def all_zone_info(text):
    """[(зона, остров, тип, sky, weather, figure, position)] для всех '#zone' map.txt."""
    out = []
    for ln in text.splitlines():
        p = ln.split()
        if len(p) >= 4 and p[0] == '#zone':
            try:
                pr = get_props(text, p[1])
            except Exception:
                pr = {}
            out.append((p[1], p[2], p[3], (pr.get('sky') or ['normal'])[0], (pr.get('weather') or ['rain'])[0],
                        (pr.get('figure') or [''])[0], (pr.get('position') or [''])[0]))
    return out
