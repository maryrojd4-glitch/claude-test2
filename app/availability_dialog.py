"""Кнопка «Когда доступен диалог»: правило «если квест/реплика в таком-то состоянии, то диалог существа включается»."""
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox,
                               QVBoxLayout)

import npc_presence
from resfile import ResFile


class AvailabilityDialog(QDialog):
    def __init__(self, viewport, parent=None, on_mob_changed=None):
        super().__init__(parent)
        self.vp = viewport
        self.on_mob_changed = on_mob_changed
        self.mob = Path(viewport.mob_doc.path)
        self.setWindowTitle('Когда доступен диалог')
        self.setModal(False)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.npc = QComboBox()
        self.dlg = QComboBox(); self.dlg.setEditable(True)
        try:
            for n, t in npc_presence.unit_names(str(self.mob)):
                self.npc.addItem('%s  (%s)' % (n, t), n)
        except Exception as ex:
            lay.addWidget(QLabel('Не прочитала зону: %s' % ex))
        texts = self.mob.parent.parent / 'Res' / 'texts.res'
        if texts.is_file():
            res = ResFile(str(texts))
            try:
                for n in sorted(res.get_filename_list()):
                    if n.startswith('briefing '):
                        self.dlg.addItem(n[len('briefing '):])
            finally:
                res.close()
        form.addRow('С кем разговор (существо):', self.npc)
        form.addRow('Диалог (имя из «Диалоги»):', self.dlg)
        lay.addLayout(form)
        lay.addWidget(QLabel('становится доступным, когда выполнены ВСЕ условия:'))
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
        lay.addWidget(QLabel('переменная: квест q.<зона>.<квест> (2 = выполнен) или другая реплика b.<существо>.<имя> '
                             '(2 = пройдена); пустая вторая строка не учитывается'))
        go = QPushButton('Записать правило в скрипт .mob (сначала сохраните .mob)')
        go.clicked.connect(self._save); lay.addWidget(go)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel('Флаг называется b.<существо>.<диалог>: 1 — доступен, 2 — пройден (так в оригинале). '
                      'Работайте на КОПИИ игры; рядом создаётся .bak. Для зон с зашифрованным текстовым скриптом '
                      'правка может не подействовать. В игре не проверялось.')
        note.setWordWrap(True); lay.addWidget(note)

    def _save(self):
        if self.vp.mob_is_dirty():
            self.status.setText('В .mob есть несохранённые правки: сначала «Сохранить .mob».'); return
        conds = []
        for var, op, val in self.rows:
            v = var.currentText().strip()
            if v:
                conds.append((v, val.value(), op.currentText()))
        try:
            npc_presence.add_dialog_rule(str(self.mob), str(self.mob), self.npc.currentData(),
                                         self.dlg.currentText().strip(), conds)
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.status.setText('Правило записано (копия — .bak). .mob перечитан.')
        if self.on_mob_changed:
            self.on_mob_changed(str(self.mob))
