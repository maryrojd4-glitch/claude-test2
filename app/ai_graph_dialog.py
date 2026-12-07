"""Окно «Граф ИИ»: показывает AI-граф зоны поверх карты (слой 0..7) и сравнивает оригинальный граф из .mob
с тем, что строит наш генератор по рельефу и объектам. Ничего не записывает в файлы."""
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider,
                               QVBoxLayout)

import ai_graph as A
import ai_graph_export as E
import ai_overlay as O
import mob_parser as M


class _Job(QObject):
    done = Signal(object, str)

    def run(self, game, zone, h, w):
        def work():
            try:
                self.done.emit(O.from_built(E.build_graph(game, zone, w, h), h, w), '')
            except Exception as ex:      # показываем причину в окне, а не роняем программу
                self.done.emit(None, str(ex))
        threading.Thread(target=work, daemon=True).start()


class AiGraphDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.vp = viewport
        mob = Path(viewport.mob_doc.path)
        self.mob, self.zone, self.game = mob, mob.stem, mob.parent.parent
        self.setWindowTitle('Граф ИИ: %s' % self.zone)
        self.setModal(False)
        self.orig = self.gen = None
        self._job = None
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.layer = QComboBox()
        for i in range(8):
            self.layer.addItem('слой %d' % i, i)
        self.mode = QComboBox()
        self.mode.addItems(['Оригинал (из .mob)', 'Сгенерированный', 'Различия'])
        self.alpha = QSlider(Qt.Horizontal)
        self.alpha.setRange(10, 100)
        self.alpha.setValue(45)
        form.addRow('Слой', self.layer)
        form.addRow('Показать', self.mode)
        form.addRow('Прозрачность', self.alpha)
        lay.addLayout(form)
        self.show_box = QCheckBox('Показывать на карте')
        self.show_box.setChecked(True)
        lay.addWidget(self.show_box)
        self.build_btn = QPushButton('Построить сгенерированный граф (до минуты)')
        self.build_btn.clicked.connect(self._build)
        lay.addWidget(self.build_btn)
        self.info = QLabel('')
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.info)
        legend = QLabel('Оригинал/сгенерированный: красный — клетка закрыта, жёлтый — закрыта частично, '
                        'зелёный — открыта.\nРазличия: синий — закрыто только в оригинале, красный — только в '
                        'сгенерированном, фиолетовый — по-разному, серый — другая цена пути.')
        legend.setWordWrap(True)
        lay.addWidget(legend)
        self.resize(430, 380)
        try:
            ai = [f for f in M.parse_chunks(self.mob.read_bytes()) if f.name == 'ID_AIGRAPH'][0]
            self.orig = O.to_array(A.decode(ai.payload))
        except Exception as ex:
            self.info.setText('В .mob нет читаемого графа: %s' % ex)
        for w in (self.layer, self.mode):
            w.currentIndexChanged.connect(self._apply)
        self.alpha.valueChanged.connect(self._apply)
        self.show_box.toggled.connect(self._apply)
        self._apply()

    def _build(self):
        if self.orig is None or self._job is not None:
            return
        _l, h, w, _d = self.orig.shape
        self.build_btn.setEnabled(False)
        self.info.setText('Строю граф из рельефа и объектов…')
        self._job = _Job()
        self._job.done.connect(self._built)
        self._job.run(str(self.game), self.zone, h, w)

    def _built(self, arr, err):
        self._job = None
        self.build_btn.setEnabled(True)
        if arr is None:
            self.info.setText('Не получилось построить: %s' % err)
            return
        self.gen = arr
        self.mode.setCurrentIndex(2)
        self._apply()

    def _apply(self, *_):
        if not self.show_box.isChecked() or self.orig is None:
            self.vp.set_ai_overlay(None)
            return
        L, m = self.layer.currentData(), self.mode.currentIndex()
        a = self.orig[L]
        if m == 0:
            rgba = O.colors_single(a)
            self.info.setText('Оригинал, слой %d: закрытых рёбер %.1f%%.' % (L, 100 * float((a < 0).mean())))
        else:
            if self.gen is None:
                self.info.setText('Сначала нажмите «Построить сгенерированный граф».')
                self.vp.set_ai_overlay(None)
                return
            b = self.gen[L]
            if m == 1:
                rgba = O.colors_single(b)
                self.info.setText('Сгенерированный, слой %d: закрытых рёбер %.1f%%.' % (L, 100 * float((b < 0).mean())))
            else:
                rgba = O.colors_diff(a, b)
                s = O.stats(a, b)
                self.info.setText('Слой %d. Закрытых рёбер: оригинал %.1f%%, сгенерированный %.1f%%. Совпадает '
                                  'открыто/закрыто: %.1f%%. Цена открытых рёбер в пределах 10%%: %.1f%%.'
                                  % (L, 100 * s['blocked_a'], 100 * s['blocked_b'], 100 * s['same_blocked_state'],
                                     100 * s['cost_close']))
        self.vp.set_ai_overlay(rgba, self.alpha.value() / 100.0)

    def closeEvent(self, e):
        self.vp.set_ai_overlay(None)
        super().closeEvent(e)
