"""Кисть «вода»: уровень воды и материал (цвет) задаются здесь, рисуется мышью по карте."""
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout)

import terrain_edit


class WaterDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.vp = viewport
        self.setWindowTitle('Кисть: вода')
        self.setModal(False)
        mpr = viewport.terrain.mpr
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.level = QDoubleSpinBox(); self.level.setRange(0, max(1.0, mpr.max_z)); self.level.setDecimals(2)
        self.level.setSingleStep(0.1)
        start = getattr(viewport, 'water_level', None)
        if start is None:
            start = viewport.terrain.height_at_world(viewport.target[0], viewport.target[2]) + 0.3
        self.level.setValue(start)
        row = QHBoxLayout(); row.addWidget(self.level)
        b = QPushButton('Взять высоту кликом'); b.clicked.connect(self._pick); row.addWidget(b)
        form.addRow('Уровень воды (высота над нулём карты):', row)
        self.mat = QComboBox()
        for i, (r, g, b_) in terrain_edit.water_materials(mpr):
            pm = QPixmap(24, 14); pm.fill(QColor(int(r * 255), int(g * 255), int(b_ * 255)))
            self.mat.addItem(QIcon(pm), 'вода №%d' % i, i)
        form.addRow('Материал воды:', self.mat)
        lay.addLayout(form)
        go = QPushButton('Рисовать водой (левая кнопка; [ ] — радиус)')
        go.clicked.connect(self._go); lay.addWidget(go)
        off = QPushButton('Кисть «убрать воду»')
        off.clicked.connect(lambda: self.vp.set_terrain_mode('unwater')); lay.addWidget(off)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel('Вода ставится на плитки 2×2 в круге кисти: плоскость на выбранной высоте. Сохраняйте кнопкой '
                      '«Сохранить рельеф». Как игра обходится с глубиной воды, не проверялось.')
        note.setWordWrap(True); lay.addWidget(note)

    def _pick(self):
        self.hide()

        def got(x, y):
            self.level.setValue(self.vp.terrain.height_at_world(x, y) + 0.3)
            self.show(); self.raise_()
        self.vp.pick_callback = got

    def _go(self):
        if self.mat.currentData() is None:
            self.status.setText('В карте нет водных материалов.'); return
        self.vp.set_water(self.level.value(), self.mat.currentData())
        self.status.setText('Кисть включена: уровень %.2f.' % self.level.value())
