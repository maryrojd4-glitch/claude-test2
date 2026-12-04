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


def variables_in_script(mob_path):
    """Имена переменных, которые уже встречаются в скрипте зоны (для подсказки)."""
    fields, _ = mob_parser.parse_mob_file(mob_path)
    seen = []
    for x in new_quest._walk(fields):
        if x.name in ('ID_VSS_CHECK', 'ID_VSS_TRIGER'):
            for c in x.children:
                if c.name == 'ID_VSS_COMMANDS':
                    for v in re.findall(r'GS[GgSs]et[Vv]ar(?:Max)?\(0,"([^"]+)"', c.value):
                        if v not in seen:
                            seen.append(v)
    return seen


def presence_rules(mob_path):
    """[(заголовок, условие, действие)] — правила со скрытием/показом (HideObject) в скрипте зоны."""
    fields, _ = mob_parser.parse_mob_file(mob_path)
    nodes, links = {}, []
    for x in new_quest._walk(fields):
        if x.name in ('ID_VSS_CHECK', 'ID_VSS_TRIGER'):
            d = {c.name: c.value for c in x.children}
            nodes[d['ID_VSS_ID']] = d
        elif x.name == 'ID_VSS_PATH':
            d = {c.name: c.value for c in x.children}
            links.append((d['ID_VSS_SRC_ID'], d['ID_VSS_DST_ID']))
    out = []
    for s, t in links:
        if s in nodes and t in nodes and 'HideObject' in nodes[t]['ID_VSS_COMMANDS']:
            out.append((nodes[t]['ID_VSS_TITLE'], nodes[s]['ID_VSS_COMMANDS'].replace('\r\n', ' И '),
                        nodes[t]['ID_VSS_COMMANDS'].replace('\r\n', '; ')))
    return out


def condition(var, value, op='='):
    if op == '=':
        return 'IsEqual(GSGetVar(0,"%s"),%d)' % (var, value)
    if op == '>=':
        return 'Not(IsLess(GSGetVar(0,"%s"),%d))' % (var, value)
    if op == '<':
        return 'IsLess(GSGetVar(0,"%s"),%d)' % (var, value)
    raise ValueError(op)


def add_presence_rule(mob_path, out_path, npc, hide, conditions, title=None):
    """conditions = [(переменная, значение, операция '='|'>='|'<'), ...] — все сразу. hide=True спрятать, False показать."""
    if not re.match(r'^[\w .\-]+$', npc):
        raise new_quest.QuestError('странное имя существа: %r' % npc)
    if not conditions:
        raise new_quest.QuestError('нужно хотя бы одно условие')
    names = [n for n, _ in unit_names(mob_path)]
    if npc not in names:
        raise new_quest.QuestError('в зоне нет существа «%s»' % npc)
    title = title or ('%s %s' % ('Hide' if hide else 'Show', npc))
    conds = [condition(*c) for c in conditions]
    cmd = 'HideObject(GetObjectByName("%s"),%d)' % (npc, 1 if hide else 0)
    return new_quest.add_script_chain(mob_path, out_path, [
        {'start': True, 'check': (title + ' if', conds), 'action': (title, [cmd])}])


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
    return new_quest.add_script_chain(mob_path, out_path, [
        {'check': ('%s ready if' % briefing, [condition(*c) for c in conditions]),
         'action': ('Brief %s' % briefing, ['GSSetVarMax(0,"%s",%d)' % (var, value)])}])
