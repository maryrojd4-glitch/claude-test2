"""Dialog "Создать объект": choose what to create and its parameters.
Returns (kind, opts) via .result_spec() after exec() == Accepted."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QComboBox, QLineEdit,
                               QListWidget, QDialogButtonBox, QLabel)

import mob_catalog
import mob_scene

KINDS = [('object', 'Декорация / предмет на карте'), ('unit', 'Существо (юнит)'),
         ('lever', 'Рычаг / дверь'), ('torch', 'Факел'), ('light', 'Источник света'),
         ('sound', 'Звук'), ('particle', 'Частицы')]
PARTICLE_TYPES = [(8193, '8193 — самый частый тип в играх (костёр/огонь)'),
                  (8195, '8195'), (8196, '8196')]


class CreateDialog(QDialog):
    def __init__(self, parent=None, sound_files=(), preview_fn=None):
        super().__init__(parent)
        self._preview_fn = preview_fn
        self.setWindowTitle('Создать объект')
        self._sounds = sorted(sound_files)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.kind = QComboBox()
        for k, label in KINDS:
            self.kind.addItem(label, k)
        form.addRow('Что создать:', self.kind)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText('поиск по названию')
        form.addRow('Поиск:', self.filter)
        self.params = QLineEdit()
        form.addRow('Параметры:', self.params)
        self.ptype = QComboBox()
        for code, label in PARTICLE_TYPES:
            self.ptype.addItem(label, code)
        form.addRow('Тип частиц:', self.ptype)
        lay.addLayout(form)
        self.list = QListWidget()
        mid = QHBoxLayout()
        mid.addWidget(self.list, 1)
        self.preview = QLabel('Выбери строку —\nздесь появится картинка модели')
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(260, 260)
        self.preview.setStyleSheet('background:#28303a;color:#aab;border:1px solid #556;')
        mid.addWidget(self.preview)
        lay.addLayout(mid)
        self.list.currentItemChanged.connect(self._show_preview)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.kind.currentIndexChanged.connect(self._refill)
        self.filter.textChanged.connect(self._refill)
        self._refill()
        self.resize(820, 600)

    def _show_preview(self, *_):
        sel = self.list.currentItem()
        kind = self.kind.currentData()
        if sel is None or self._preview_fn is None or kind not in ('object', 'unit', 'lever', 'torch'):
            self.preview.setPixmap(QPixmap())
            self.preview.setText('Для этого типа картинки нет' if sel is not None else 'Выбери строку —\nздесь появится картинка модели')
            return
        img = self._preview_fn(kind, sel.text())
        if img is None or img.isNull():
            self.preview.setPixmap(QPixmap())
            self.preview.setText('Модель не нашлась')
        else:
            self.preview.setPixmap(QPixmap.fromImage(img))

    def _names(self, kind):
        if kind == 'unit':
            return sorted(mob_catalog.UNITS)
        if kind == 'sound':
            return self._sounds
        if kind in ('object', 'lever', 'torch'):
            return sorted(n for n, v in mob_catalog.OBJECTS.items() if v.get('kind') == kind)
        return []

    def _refill(self):
        kind = self.kind.currentData()
        needle = self.filter.text().strip().lower()
        self.list.clear()
        for n in self._names(kind):
            if needle in n.lower():
                self.list.addItem(n)
        has_list = kind in ('object', 'unit', 'lever', 'torch', 'sound')
        self.list.setEnabled(has_list)
        self.filter.setEnabled(has_list)
        self.ptype.setEnabled(kind == 'particle')
        self.params.setEnabled(kind in ('light', 'sound', 'particle'))
        self.params.setText({'light': '1 0.6 0.2  12', 'sound': '10 25', 'particle': '1'}.get(kind, ''))
        self.hint.setText({
            'light': 'Параметры: R G B (0..1) и радиус.', 'sound': 'Выбери файл звука; параметры: внутренний и внешний радиус.',
            'particle': 'Параметры: масштаб.',
            'object': 'Берутся только модели, которые игра сама использует (известны текстуры).',
            'unit': 'Берутся только существа, уже стоящие в играх зонах (известна модель).',
        }.get(kind, ''))

    def _accept(self):
        kind = self.kind.currentData()
        sel = self.list.currentItem()
        if kind in ('object', 'unit', 'lever', 'torch', 'sound') and sel is None:
            self.hint.setText('Сначала выбери строку из списка.')
            return
        self.accept()

    def result_spec(self):
        kind = self.kind.currentData()
        sel = self.list.currentItem().text() if self.list.currentItem() else None
        opts = {}
        if kind in ('object', 'lever', 'torch'):
            opts['template'] = sel
        elif kind == 'unit':
            opts['prototype'] = sel
        elif kind == 'light':
            opts = mob_scene.parse_marker_params('light', self.params.text())
        elif kind == 'sound':
            opts = mob_scene.parse_marker_params('sound', self.params.text())
            opts['files'] = [sel]
        elif kind == 'particle':
            opts = mob_scene.parse_marker_params('particle', self.params.text())
            opts['type_code'] = self.ptype.currentData()
        return kind, opts
