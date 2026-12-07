"""Окно «Фильтр объектов»: какие виды объектов показывать на карте и поиск по имени/шаблону/ID.
Влияет только на показ (скрытые объекты нельзя выбрать мышью); в файл ничего не пишется."""
import collections

from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout)

KIND_NAMES = {'object': 'Объекты и здания', 'unit': 'Существа и НПС', 'lever': 'Рычаги', 'torch': 'Факелы',
              'light': 'Свет', 'sound': 'Звуки', 'particle': 'Частицы', 'trap': 'Ловушки'}


class ObjectFilterDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.vp = viewport
        self.setWindowTitle('Фильтр объектов')
        self.setModal(False)
        cnt = collections.Counter(o.kind for o in viewport.mob_doc.objects)
        lay = QVBoxLayout(self)
        self.boxes = {}
        for kind, n in sorted(cnt.items(), key=lambda kv: -kv[1]):
            b = QCheckBox('%s (%d)' % (KIND_NAMES.get(kind, kind), n))
            b.setChecked(True)
            b.toggled.connect(self._apply)
            self.boxes[kind] = b
            lay.addWidget(b)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Поиск по имени, шаблону или ID…')
        self.search.textChanged.connect(self._apply)
        lay.addWidget(self.search)
        row = QHBoxLayout()
        for text, fn in (('Показать всё', self._all), ('Только выбранный вид', self._only)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.info = QLabel('')
        lay.addWidget(self.info)
        self.resize(320, 120 + 26 * len(self.boxes))
        self._apply()

    def _all(self):
        self.search.clear()
        for b in self.boxes.values():
            b.setChecked(True)

    def _only(self):
        first = next((k for k, b in self.boxes.items() if b.isChecked()), None)
        for k, b in self.boxes.items():
            b.setChecked(k == first)

    def _apply(self, *_):
        kinds = {k for k, b in self.boxes.items() if b.isChecked()}
        shown = self.vp.set_object_filter(None if len(kinds) == len(self.boxes) else kinds, self.search.text())
        self.info.setText('Показано объектов: %d' % shown)

    def closeEvent(self, e):
        self.vp.set_object_filter(None, '')
        super().closeEvent(e)
