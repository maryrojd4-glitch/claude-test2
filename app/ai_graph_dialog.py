"""Окно «Граф ИИ»: показывает AI-граф зоны поверх карты (слой 0..7) и сравнивает оригинальный граф из .mob
с тем, что строит наш генератор по рельефу и объектам. Ничего не записывает в файлы."""
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSlider, QSpinBox, QVBoxLayout)

import ai_graph as A
import ai_graph_edit as GE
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
        # ---- правка кистью ----
        lay.addWidget(QLabel('<b>Правка графа кистью</b> (сначала нажмите «Кисть», потом рисуйте левой кнопкой по карте; '
                             'Ctrl+левая — вращать камеру; радиус [ ] или здесь)'))
        brow = QHBoxLayout()
        self.close_btn = QPushButton('Кисть: НЕЛЬЗЯ ходить')
        self.open_btn = QPushButton('Кисть: МОЖНО ходить')
        self.off_btn = QPushButton('Выключить кисть')
        for b, f in ((self.close_btn, lambda: self._brush('ai_close')), (self.open_btn, lambda: self._brush('ai_open')),
                     (self.off_btn, lambda: self._brush(None))):
            b.clicked.connect(f)
            brow.addWidget(b)
        lay.addLayout(brow)
        row2 = QHBoxLayout()
        self.radius = QSpinBox()
        self.radius.setRange(1, 40)
        self.radius.setValue(8)
        self.radius.setSuffix(' ед. радиус')
        self.radius.valueChanged.connect(lambda v: self.vp.set_brush(radius=float(v)))
        self.all_layers = QCheckBox('во всех 8 слоях')
        self.all_layers.setChecked(True)
        row2.addWidget(self.radius)
        row2.addWidget(self.all_layers)
        lay.addLayout(row2)
        row3 = QHBoxLayout()
        self.apply_btn = QPushButton('Записать граф в .mob (в памяти)')
        self.apply_btn.setToolTip('Кладёт изменённый граф в открытый документ .mob; на диск попадёт кнопкой «Сохранить .mob» '
                                  'ниже (и в автосохранение).')
        self.apply_btn.clicked.connect(self._apply_to_doc)
        self.save_btn = QPushButton('Сохранить .mob')
        self.save_btn.clicked.connect(self._save_mob)
        self.revert_btn = QPushButton('Откатить правки')
        self.revert_btn.clicked.connect(self._revert)
        for b in (self.apply_btn, self.save_btn, self.revert_btn):
            row3.addWidget(b)
        lay.addLayout(row3)
        self.use_gen_btn = QPushButton('Заменить весь граф сгенерированным (после «Построить»)')
        self.use_gen_btn.clicked.connect(self._use_generated)
        lay.addWidget(self.use_gen_btn)
        self.resize(460, 560)
        self.g = self._snapshot = None
        self._ai_field = None
        self._edited = False
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.timeout.connect(self._redraw_edit)
        try:
            doc = self.vp.mob_doc
            self._ai_field = M.find_first(doc.fields, 'ID_AIGRAPH')
            self._snapshot = bytes(self._ai_field.payload)
            self.g = A.decode(self._snapshot)
            self.orig = O.to_array(self.g)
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

    # ---- правка ----

    def _layers(self):
        return range(8) if self.all_layers.isChecked() else [self.layer.currentData()]

    def _brush(self, mode):
        if self.g is None:
            return
        self.vp.graph_brush_cb = self._stroke
        self.vp.set_brush(radius=float(self.radius.value()))
        if mode is None:
            self.vp.set_terrain_mode(None)
        else:
            self.mode.setCurrentIndex(0)
            self.vp.set_terrain_mode(mode)
        self._apply()

    def _stroke(self, mode, x, y, radius):
        cells = GE.cells_in_circle(x, y, radius, self.g.w, self.g.h)
        if not cells:
            return
        L = list(self._layers())
        if mode == 'ai_close':
            GE.close_cells(self.g, L, cells)
        else:
            GE.open_cells(self.g, L, cells, sample=self.gen)
        self._edited = True
        self._pending_layers = set(getattr(self, '_pending_layers', set())) | set(L)
        self._refresh.start(120)

    def _redraw_edit(self):
        GE.refresh_labels(self.g, sorted(self._pending_layers))
        self._pending_layers = set()
        self.orig = O.to_array(self.g)
        self._apply()
        self.info.setText(self.info.text() + '\nГраф изменён (в памяти). Нажмите «Записать граф в .mob», потом «Сохранить .mob».')

    def _apply_to_doc(self):
        if self.g is None or self._ai_field is None:
            return
        self._ai_field.payload = A.encode(self.g)
        back = A.decode(self._ai_field.payload)          # перепроверка: записанное читается и совпадает
        if back.nodes != self.g.nodes:
            QMessageBox.warning(self, 'Граф ИИ', 'Проверка после записи не прошла, граф не записан.')
            self._ai_field.payload = self._snapshot
            return
        self.vp.mob_doc.dirty = True
        self.vp._edited()
        self.info.setText('Граф записан в документ .mob (проверено повторным чтением). На диск — кнопкой «Сохранить .mob».')

    def _save_mob(self):
        self._apply_to_doc()
        try:
            out = self.vp.save_mob()
        except Exception as ex:
            QMessageBox.warning(self, 'Граф ИИ', 'Не удалось сохранить .mob: %s' % ex)
            return
        self.info.setText('Сохранено: %s (копия оригинала — .bak рядом). Проходимость в игре НЕ проверена.' % out)

    def _revert(self):
        if self._snapshot is None:
            return
        self.g = A.decode(self._snapshot)
        self._ai_field.payload = self._snapshot
        self.orig = O.to_array(self.g)
        self._apply()
        self.info.setText('Граф возвращён к состоянию при открытии окна (в документе тоже).')

    def _use_generated(self):
        if self.g is None or self.gen is None:
            self.info.setText('Сначала нажмите «Построить сгенерированный граф».')
            return
        for L in range(8):
            for y in range(self.g.h):
                for x in range(self.g.w):
                    self.g.nodes[L * self.g.h + y][x] = tuple(A.BLOCKED if int(v) < 0 else int(v)
                                                               for v in self.gen[L, y, x])
        GE.refresh_labels(self.g, range(8))
        self.orig = O.to_array(self.g)
        self._apply()
        self.info.setText('Граф заменён сгенерированным (в памяти). Позиции представителей клеток остались от оригинала. '
                          'Дальше «Записать граф в .mob» и «Сохранить .mob».')

    def closeEvent(self, e):
        self.vp.graph_brush_cb = None
        if self.vp.terrain_mode in ('ai_close', 'ai_open'):
            self.vp.set_terrain_mode(None)
        self.vp.set_ai_overlay(None)
        super().closeEvent(e)
