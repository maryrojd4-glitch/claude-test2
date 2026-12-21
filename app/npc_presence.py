"""Присутствие НПС в зоне в зависимости от состояния игры.

В игре это делает скрипт зоны: узел-проверка со значком «старт» (выполняется при входе в зону) проверяет переменную
(квест q.<зона>.<квест> или реплику b.<зона>.<имя>), а узел-действие вызывает HideObject(GetObjectByName("Имя"),1|0)
(1 = спрятать, 0 = показать). Так сделана, например, зона bz13h.
"""
import re

import mob_parser
import new_quest


def unit_names(mob_path):
    """[(имя, шаблон)] именованных существ зоны."""
    fields, _ = mob_parser.parse_mob_file(mob_path)
    out = []
    for x in new_quest._walk(fields):
        if x.name == 'ID_UNIT':
            d = {c.name: c.value for c in x.children}
            if d.get('ID_OBJNAME'):
                out.append((d['ID_OBJNAME'], d.get('ID_PARENTTEMPLATE') or d.get('ID_OBJTEMPLATE') or ''))
    return out


def _text(mob_path):
    import mob_script_text
    return mob_script_text.read_text(open(mob_path, 'rb').read())[0]


_BLOCK = re.compile(r'^Script (\S+)\n\(\n  if\n  \(\n(.*?)  \)\n  then\n  \(\n(.*?)\n  \)\n\)\n', re.M | re.S)


def variables_in_script(mob_path):
    """Имена переменных, которые уже встречаются в скрипте зоны (текстовый чанк - то, что исполняет игра)."""
    seen = []
    for v in re.findall(r'GS[GgSs]et[Vv]ar(?:Max)?\(\s*0,\s*"([^"]+)"', _text(mob_path)):
        if v not in seen:
            seen.append(v)
    return seen


def presence_rules(mob_path):
    """[(имя скрипта, условие, действие)] — правила со скрытием/показом (HideObject) в скрипте зоны."""
    out = []
    blocks = list(_BLOCK.finditer(_text(mob_path)))
    caller = {}                 # скрипт-действие -> условие скрипта-проверки, который его вызывает (цепочка как в оригинале)
    for m in blocks:
        cond = ' И '.join(' '.join(c.split()) for c in m.group(2).split('\n') if c.strip())
        for callee in re.findall(r'^\s*(\S+)\( this \)', m.group(3), re.M):
            caller[callee] = cond
    for m in blocks:
        name, cond, act = m.group(1), m.group(2), m.group(3)
        if 'HideObject' not in act:
            continue
        conds = ' И '.join(' '.join(c.split()) for c in cond.split('\n') if c.strip()) or caller.get(name) or 'всегда (при входе)'
        acts = '; '.join(' '.join(a.split()) for a in act.split('\n') if a.strip() and 'KillScript' not in a)
        out.append((name, conds, acts))
    return out


def condition(var, value, op='='):
    """Условие в написании оригинальных скриптов (с пробелами)."""
    g = 'GSGetVar( 0, "%s" )' % var
    if op == '=':
        return 'IsEqual( %s , %d ) ' % (g, value)
    if op == '>=':
        return 'Not( IsLess( %s , %d )  ) ' % (g, value)
    if op == '<':
        return 'IsLess( %s , %d ) ' % (g, value)
    raise ValueError(op)


def _unique_name(text, base):
    base = re.sub(r'\W', '', base) or 'Rule'
    i = 1
    while re.search(r'^(?:Declare)?Script %s%d\b' % (re.escape(base), i), text, re.M):
        i += 1
    return '%s%d' % (base, i)


def _add(mob_path, out_path, base, conds, actions):
    """Одноразовое правило в ТЕКСТОВЫЙ чанк скриптов (его исполняет игра; VSS-узлы игра не исполняет)."""
    import mob_script_text as T
    raw = open(mob_path, 'rb').read()
    text, _ = T.read_text(raw)
    name = _unique_name(text, base)
    new = T.add_script(text, name, T.one_shot(name, actions, condition='\n'.join(conds)), call=True)
    data = T.write_text(raw, new)
    with open(out_path + '.tmp', 'wb') as f:
        f.write(data)
    import os
    os.replace(out_path + '.tmp', out_path)
    return name


def add_presence_rule(mob_path, out_path, npc, hide, conditions, title=None):
    """conditions = [(переменная, значение, операция '='|'>='|'<'), ...] — все сразу. hide=True спрятать, False показать."""
    if not re.match(r'^[\w .\-]+$', npc):
        raise new_quest.QuestError('странное имя существа: %r' % npc)
    if not conditions:
        raise new_quest.QuestError('нужно хотя бы одно условие')
    names = [n for n, _ in unit_names(mob_path)]
    if npc not in names:
        raise new_quest.QuestError('в зоне нет существа «%s»' % npc)
    conds = [condition(*c) for c in conditions]
    cmd = 'HideObject( GetObjectByName( "%s" ) , %d ) ' % (npc, 1 if hide else 0)
    return _add(mob_path, out_path, ('MmHide' if hide else 'MmShow') + npc, conds, [cmd])


def add_dialog_rule(mob_path, out_path, npc, briefing, conditions, value=1):
    """Правило «когда доступен диалог»: если выполнены все условия, флаг b.<существо>.<диалог> становится value
    (1 = диалог доступен, 2 = пройден; GSSetVarMax только повышает, пройденный диалог не вернётся в 1).
    Так сделано в оригинале (bz10k: «Yc47 And q50b» -> b.YCF.Yc50 = 1)."""
    if not re.match(r'^[\w]{1,24}$', briefing):
        raise new_quest.QuestError('странное имя диалога: %r' % briefing)
    if npc not in [n for n, _ in unit_names(mob_path)]:
        raise new_quest.QuestError('в зоне нет существа «%s»' % npc)
    if not conditions:
        raise new_quest.QuestError('нужно хотя бы одно условие')
    var = 'b.%s.%s' % (npc, briefing)
    return _add(mob_path, out_path, 'MmBrief' + briefing, [condition(*c) for c in conditions],
                ['GSSetVarMax( 0, "%s", %d ) ' % (var, value)])
