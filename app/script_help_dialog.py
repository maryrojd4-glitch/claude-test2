"""Справочник команд MOB-скриптов: поиск по имени и смыслу, сигнатура с ролями аргументов и описание.
Данные -- каталог Malachite (автор Samolleg), см. script_catalog и malachite_data/NOTICE.txt."""
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QTextBrowser, QVBoxLayout)

import script_catalog


class ScriptHelpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Справочник команд скриптов')
        self.cat = script_catalog.load()
        lay = QVBoxLayout(self)
        if self.cat is None:
            lay.addWidget(QLabel('Каталог команд не найден (папка malachite_data).'))
            return
        self.search = QLineEdit()
        self.search.setPlaceholderText('Поиск по имени или описанию…')
        lay.addWidget(self.search)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.view = QTextBrowser()
        row.addWidget(self.list, 1)
        row.addWidget(self.view, 2)
        lay.addLayout(row)
        credit = QLabel('Каталог команд — проект Malachite, автор Samolleg (github.com/Samolleg/Malachite).')
        credit.setWordWrap(True)
        lay.addWidget(credit)
        self.names = sorted({c['name'] for c in list(self.cat.native.values()) + list(self.cat.addon.values())},
                            key=str.lower)
        self.search.textChanged.connect(self._fill)
        self.list.currentTextChanged.connect(self._show)
        self.resize(860, 560)
        self._fill()

    def _fill(self, *_):
        q = self.search.text().strip().lower()
        self.list.clear()
        for n in self.names:
            desc = (self.cat.help.get(n.lower()) or ('', ''))[0].lower()
            if not q or q in n.lower() or q in desc:
                self.list.addItem(n)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.view.setHtml('Ничего не найдено.')

    def _show(self, name):
        if not name:
            return
        low = name.lower()
        c = self.cat.native.get(low)
        a = self.cat.addon.get(low)
        h = self.cat.help.get(low)
        sig = c['signature'] if c else ('%s(…)  — команда аддона' % name)
        kind = 'штатная команда игры' if c else 'команда аддона'
        out = ['<h3>%s</h3><p><code>%s</code><br><i>%s</i></p>' % (name, sig, kind)]
        if c:
            out.append('<p>Возвращает: %s</p>' % c['return_type'])
        if h:
            out.append('<p>%s</p>' % h[0])
            if h[1]:
                roles = h[1].split(';')
                out.append('<p><b>Аргументы:</b> ' + '; '.join('%d — %s' % (i + 1, r) for i, r in enumerate(roles)) + '</p>')
        else:
            out.append('<p>Описания в каталоге нет.</p>')
        if a and a.get('debug'):
            out.append('<p><b>Только для отладочной сборки.</b></p>')
        self.view.setHtml(''.join(out))
