"""Входы и выходы зоны в map.txt (блоки '#exit N').

Как это устроено в игре (по map.txt оригинала):
  #exit N            номер выхода этой зоны
  <зона> <k>         куда ведёт: зона и НОМЕР ЕЁ выхода (k); «none 0» — односторонний вход, как старт игры
  #deploy x1 y1 x2 y2  где появляется отряд, когда приходит в эту зону через выход N
  #remove x1 y1 x2 y2  область, войдя в которую, отряд уходит в <зону> <k>
Вход = блок с #deploy; выход = блок с #remove (и обычно ещё #deploy для возвращения).
"""
import briefing_zone as B


class ExitError(Exception):
    pass


def zones_in(text):
    """Имена зон блоков '#zone'."""
    out = []
    for ln in text.splitlines():
        p = ln.split()
        if len(p) >= 2 and p[0] == '#zone':
            out.append(p[1])
    return out


def list_exits(text, zone):
    """[{'no', 'to', 'to_exit', 'deploy', 'remove'}] — только действующие (не закомментированные '##') выходы."""
    found = B.split_zone_block(text, zone)
    out, cur, nxt, kind = [], None, False, None
    if not found:
        return out
    for l in found[2]:
        w = l.split()
        if not w or l.startswith('##'):
            continue
        if w[0] == '#exit':
            cur = {'no': int(w[1]), 'to': None, 'to_exit': None, 'deploy': None, 'remove': None}
            out.append(cur)
            nxt, kind = True, None
        elif cur is None:
            continue
        elif w[0] in ('#deploy', '#remove'):
            kind = w[0][1:]
        elif w[0].startswith('#'):
            kind = None
        elif nxt and len(w) == 2:
            cur['to'], cur['to_exit'] = w[0], int(w[1]) if w[1].isdigit() else 0
            nxt = False
        elif kind and len(w) >= 4:
            cur[kind] = tuple(float(x) for x in w[:4])
            kind = None
    return out


def _rect(r):
    x1, y1, x2, y2 = r
    return ' '.join('%g' % round(v, 1) for v in (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)))


def add_exit(text, zone, to, to_exit, deploy=None, remove=None, title=None, view=None):
    """Добавляет в блок зоны новый '#exit' (номер = следующий свободный). -> (новый_текст, номер)."""
    if not deploy and not remove:
        raise ExitError('нужна хотя бы одна область: вход (deploy) или выход (remove)')
    found = B.split_zone_block(text, zone)
    if found is None:
        raise ExitError('в map.txt нет зоны «%s»' % zone)
    if to != 'none' and to not in zones_in(text):
        raise ExitError('в map.txt нет зоны «%s»' % to)
    start, end, _ = found
    nums = [e['no'] for e in list_exits(text, zone)]
    no = max(nums + [0]) + 1
    eol = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines(keepends=True)
    cut = end
    while cut > start and not lines[cut - 1].strip():
        cut -= 1
    add = [eol, '## %s%s' % (title or ('%s -> %s' % (zone, to)), eol), '#exit %d%s' % (no, eol),
           '%s %d%s' % (to, to_exit, eol)]
    if deploy:
        add += ['#deploy' + eol, _rect(deploy) + eol]
    if remove:
        add += ['#remove' + eol, _rect(remove) + eol]
    if view is not None:
        add += ['#view' + eol, '%g%s' % (view, eol)]
    return ''.join(lines[:cut] + add + lines[cut:]), no
