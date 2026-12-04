"""Кнопка «Клон брифинговой зоны»: копия bz-зоны под новым именем (рельеф, объекты, камера, текстуры, map.txt)."""
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QComboBox)

import briefing_zone


class CloneBzDialog(QDialog):
    def __init__(self, game_dir, parent=None):
        super().__init__(parent)
        self.game = Path(game_dir)
        self.setWindowTitle('Клон брифинговой зоны')
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.src = QComboBox()
        for p in sorted((self.game / 'Maps').glob('bz*.mpr')):
            if not p.stem.endswith('-lmp'):
                self.src.addItem(p.stem)
        form.addRow('Что копировать:', self.src)
        self.name = QLineEdit(); self.name.setPlaceholderText('например bz22k')
        form.addRow('Имя новой зоны:', self.name)
        self.title = QLineEdit(); form.addRow('Название:', self.title)
        self.clean = QCheckBox('Очистить скрипты (пустой скрипт вместо скрипта образца)')
        self.clean.setChecked(True)
        form.addRow(self.clean)
        self.out = QLineEdit(str(self.game.parent / (self.game.name + '_mod')))
        row = QHBoxLayout(); row.addWidget(self.out)
        b = QPushButton('…'); b.clicked.connect(self._browse); row.addWidget(b)
        form.addRow('Папка для результата:', row)
        lay.addLayout(form)
        go = QPushButton('Клонировать'); go.clicked.connect(self._go); lay.addWidget(go)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel('Файлы игры не меняются: всё пишется в выбранную папку (Maps, Camera, Res). Выход из другой зоны '
                      'в клон этой кнопкой не делается (пока скриптом tools/clone_bz.py). В игре не проверялось.')
        note.setWordWrap(True); lay.addWidget(note)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, 'Папка для результата', self.out.text())
        if d:
            self.out.setText(d)

    def _go(self):
        out = self.out.text().strip()
        if not self.name.text().strip() or not out:
            self.status.setText('Укажите имя новой зоны и папку.'); return
        if Path(out).resolve() == self.game.resolve():
            self.status.setText('Папка результата должна отличаться от папки игры.'); return
        try:
            done = briefing_zone.clone_briefing_zone(
                str(self.game), out, self.src.currentText(), self.name.text().strip(),
                self.title.text().strip() or None, clean_scripts=self.clean.isChecked())
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.status.setText('Готово (%s):\n%s' % (out, '\n'.join(done)))
