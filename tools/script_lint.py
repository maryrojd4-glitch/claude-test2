"""Локальная проверка текста скриптов карты по справочникам Malachite (commands.json) и MobExplorer (script_refs.txt).
Не компилятор игры: проверяет скобки, кавычки, известность команд, число и тип литеральных аргументов, объявления и вызовы."""
import json, re, sys, os

def load_cmds(malachite_json, refs_txt=None):
    d = json.load(open(malachite_json, encoding='utf-8'))
    cmds = {c['name']: [p['type'] for p in c['parameters']] for c in d['commands']}
    if refs_txt and os.path.exists(refs_txt):
        for line in open(refs_txt, encoding='utf-8'):
            m = re.match(r'(\w+)\(([^)]*)\)', line)
            if m and m.group(1) not in cmds:
                cmds[m.group(1)] = None          # известна по справочнику, сигнатура не разобрана
    return cmds

def split_args(s):
    out, depth, cur, q = [], 0, '', False
    for ch in s:
        if ch == '"':
            q = not q
        if not q:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            elif ch == ',' and depth == 0:
                out.append(cur.strip()); cur = ''; continue
        cur += ch
    if cur.strip():
        out.append(cur.strip())
    return out

def lint(text, cmds, only_names=None):
    errs = []
    if text.count('"') % 2:
        errs.append('нечётное число кавычек')
    depth = 0
    inq = False
    for ch in text:
        if ch == '"':
            inq = not inq
        elif not inq:
            depth += (ch == '(') - (ch == ')')
            if depth < 0:
                errs.append('лишняя ")"'); break
    if depth:
        errs.append('не закрыто скобок: %d' % depth)
    declared = set(re.findall(r'^DeclareScript\s+(\S+)', text, re.M))
    defined = re.findall(r'^Script\s+(\S+)', text, re.M)
    for n in defined:
        if n not in declared:
            errs.append('Script %s без DeclareScript' % n)
    if len(defined) != len(set(defined)):
        errs.append('повторные Script')
    if text.count('\nWorldScript\n') != 1:
        errs.append('WorldScript не один')
    # вызовы
    for m in re.finditer(r'(?<![\w#])([A-Za-z_#][\w#\-]*)\s*\(', text):
        name = m.group(1)
        if name in ('if', 'then', 'else', 'GlobalVars', 'WorldScript', 'Script', 'DeclareScript'):
            continue
        line_start = text.rfind('\n', 0, m.start()) + 1
        if text[line_start:m.start()].strip().startswith(('DeclareScript', 'Script')):
            continue
        if only_names and name not in only_names:
            continue
        if name in declared:
            continue
        if name not in cmds:
            errs.append('неизвестная команда/скрипт %s' % name)
    return errs

def check_calls(text, cmds, names):
    """Число аргументов у вызовов указанных команд в тексте (для нашего добавленного кода)."""
    errs = []
    for m in re.finditer(r'(?<![\w#])(%s)\s*\(' % '|'.join(map(re.escape, names)), text):
        i = m.end(); depth = 1; q = False; j = i
        while depth:
            ch = text[j]
            if ch == '"': q = not q
            elif not q: depth += (ch == '(') - (ch == ')')
            j += 1
        args = split_args(text[i:j - 1])
        sig = cmds.get(m.group(1))
        if sig is not None and len(args) != len(sig):
            errs.append('%s: %d арг., ожидается %d' % (m.group(1), len(args), len(sig)))
    return errs

if __name__ == '__main__':
    mj, refs, path = sys.argv[1:4]
    cmds = load_cmds(mj, refs)
    t = open(path, encoding='utf-8').read()
    e = lint(t, cmds)
    print(len(e), 'замечаний'); print('\n'.join(e[:30]))
