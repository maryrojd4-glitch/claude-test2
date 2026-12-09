"""Каталог команд MOB-скриптов (штатные команды игры + команды аддона) с русскими описаниями.

Данные берутся из проекта Malachite (Data/commands.json, Data/addon.json, Data/help.tsv, Data/addon-help.tsv).
Копия лежит в app/malachite_data (включена с разрешения автора Samolleg, см. NOTICE.txt). Можно подменить своей
папкой через переменную MODMAKER_MALACHITE."""
import json
import os
import re
import sys


def _dirs():
    here = os.path.dirname(os.path.abspath(__file__))
    exe = os.path.dirname(sys.executable)
    meipass = getattr(sys, '_MEIPASS', '')
    cand = [os.environ.get('MODMAKER_MALACHITE', ''), os.path.join(here, 'malachite_data'),
            os.path.join(meipass, 'malachite_data') if meipass else '',
            os.path.join(here, '..', 'malachite_data'), os.path.join(exe, 'malachite_data'),
            os.path.join(os.getcwd(), 'malachite_data')]
    return [c for c in cand if c and os.path.isfile(os.path.join(c, 'commands.json'))]


class Catalog:
    def __init__(self, folder):
        self.native, self.addon, self.help = {}, {}, {}
        j = json.load(open(os.path.join(folder, 'commands.json'), encoding='utf-8-sig'))
        for c in j['commands']:
            self.native[c['name'].lower()] = c
        p = os.path.join(folder, 'addon.json')
        if os.path.isfile(p):
            for c in json.load(open(p, encoding='utf-8-sig'))['commands']:
                self.addon[c['name'].lower()] = c
        for fn in ('help.tsv', 'addon-help.tsv'):
            p = os.path.join(folder, fn)
            if os.path.isfile(p):
                for line in open(p, encoding='utf-8-sig'):
                    parts = line.rstrip('\r\n').split('|')
                    if len(parts) >= 2:
                        self.help[parts[0].lower()] = (parts[1], parts[2] if len(parts) > 2 else '')

    def known(self, name):
        n = name.lower()
        return n in self.native or n in self.addon

    def describe(self, name):
        """-> (сигнатура или None, описание или None)."""
        n = name.lower()
        c = self.native.get(n)
        h = self.help.get(n)
        return (c['signature'] if c else None, h[0] if h else None)


def load():
    for d in _dirs():
        try:
            return Catalog(d)
        except Exception:
            continue
    return None


def calls(text):
    """Вызовы команд в тексте скрипта: [(имя, число аргументов верхнего уровня)]. Строки и вложенные скобки учтены."""
    out = []
    for m in re.finditer(r'\b([A-Za-z_][A-Za-z0-9_]*)\(', text):
        i, depth, n, inq, empty = m.end(), 1, 1, False, True
        while i < len(text) and depth:
            ch = text[i]
            if inq:
                inq = ch != '"'
            elif ch == '"':
                inq, empty = True, False
            elif ch == '(':
                depth += 1
                empty = False
            elif ch == ')':
                depth -= 1
            elif ch == ',' and depth == 1:
                n += 1
            elif not ch.isspace():
                empty = False
            i += 1
        out.append((m.group(1), 0 if empty else n))
    return out
