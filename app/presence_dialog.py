"""Кнопка «Присутствие НПС»: правило «если <переменная квеста/реплики> = N, то спрятать/показать существо»."""
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
                               QSpinBox, QVBoxLayout)

import new_quest
import npc_presence


class PresenceDialog(QDialog):
    def __init__(self, viewport, parent=None, on_mob_changed=None):
        super().__init__(parent)
        self.vp = viewport
        self.on_mob_changed = on_mob_changed
        self.mob = Path(viewport.mob_doc.path)
        self.setWindowTitle('Присутствие НПС в зоне')
        self.setModal(False)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.npc = QComboBox()
        self.zone = None
        try:
            for n, t in npc_presence.unit_names(str(self.mob)):
                self.npc.addItem('%s  (%s)' % (n, t), n)
        except Exception as ex:
            lay.addWidget(QLabel('Не прочитала зону: %s' % ex))
        form.addRow('Существо:', self.npc)
        self.action = QComboBox()
        self.action.addItem('спрятать (его нет в зоне)', True)
        self.action.addItem('показать', False)
        form.addRow('Что сделать:', self.action)
        lay.addLayout(form)
        lay.addWidget(QLabel('когда выполнены ВСЕ условия (при входе в зону):'))
        try:
            known = npc_presence.variables_in_script(str(self.mob))
        except Exception:
            known = []
        self.rows = []
        for i in range(2):
            r = QHBoxLayout()
            var = QComboBox(); var.setEditable(True); var.addItems(known)
            var.setCurrentText('' if i else (known[0] if known else ''))
            op = QComboBox(); op.addItems(['=', '>=', '<'])
            val = QSpinBox(); val.setRange(0, 99); val.setValue(2 if not i else 0)
            r.addWidget(var, 3); r.addWidget(op); r.addWidget(val)
            lay.addLayout(r)
            self.rows.append((var, op, val))
        lay.addWidget(QLabel('переменная: квест q.<зона>.<квест> (1 дан, 2 выполнен) или реплика b.<зона>.<имя>; '
                             'пустая вторая строка не учитывается'))
        go = QPushButton('Записать правило в скрипт .mob (сначала сохраните .mob)')
        go.clicked.connect(self._save); lay.addWidget(go)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        lay.addWidget(QLabel('Уже есть в скрипте зоны (скрыть/показать):'))
        self.rules = QPlainTextEdit(); self.rules.setReadOnly(True); self.rules.setFixedHeight(130)
        lay.addWidget(self.rules)
        note = QLabel('Работайте на КОПИИ игры; рядом создаётся .bak. В зонах с зашифрованным текстовым скриптом '
                      'правка визуальной части может не подействовать (см. чистку скриптов). В игре не проверялось.')
        note.setWordWrap(True); lay.addWidget(note)
        self._refresh()

    def _refresh(self):
        try:
            self.rules.setPlainText('\n'.join('%s:  если %s  →  %s' % r for r in npc_presence.presence_rules(str(self.mob))))
        except Exception as ex:
            self.rules.setPlainText('(не прочитано: %s)' % ex)

    def _save(self):
        if self.vp.mob_is_dirty():
            self.status.setText('В .mob есть несохранённые правки: сначала «Сохранить .mob».'); return
        if self.npc.currentData() is None:
            self.status.setText('В зоне нет именованных существ.'); return
        conds = []
        for var, op, val in self.rows:
            v = var.currentText().strip()
            if v:
                conds.append((v, val.value(), op.currentText()))
        try:
            npc_presence.add_presence_rule(str(self.mob), str(self.mob), self.npc.currentData(),
                                           self.action.currentData(), conds)
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.status.setText('Правило записано (копия — .bak). .mob перечитан.')
        if self.on_mob_changed:
            self.on_mob_changed(str(self.mob))
        self._refresh()
