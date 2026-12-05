"""Кисть «плитки»: палитра подплиток 8×8 из текстур зоны с подписью типа (Lava, Swamp, …)."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QVBoxLayout)

import mpr_parser
import terrain_edit

ICON = 56


def _icon(src, index):
    if src is None:
        return QIcon()
    sw, sh = src.width // 8, src.height // 8
    u, v = index % 8, 7 - index // 8
    patch = src.crop((u * sw, v * sh, (u + 1) * sw, (v + 1) * sh)).resize((ICON, ICON)).convert('RGBA')
    img = QImage(patch.tobytes(), ICON, ICON, ICON * 4, QImage.Format_RGBA8888).copy()
    return QIcon(QPixmap.fromImage(img))


def _name(t):
    return mpr_parser.TILE_TYPE_NAMES[t] if t < len(mpr_parser.TILE_TYPE_NAMES) else str(t)


class TileDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.vp = viewport
        self.mpr = viewport.terrain.mpr
        self.sources = viewport.terrain.sources
        self.setWindowTitle('Кисть: плитки (болото, лава, …)')
        self.setModal(False)
        self.resize(560, 640)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.tex = QComboBox()
        for i in range(self.mpr.n_texture):
            self.tex.addItem('текстура %d  (%s%03d.mmp)' % (i, self.mpr.zone_name, i), i)
        self.tex.currentIndexChanged.connect(self._fill)
        form.addRow('Текстура:', self.tex)
        self.kind = QComboBox()
        self.kind.addItem('все типы', -1)
        for t in sorted(set(self.mpr.tile_types)):
            self.kind.addItem('%s (%d)' % (_name(t), t), t)
        self.kind.currentIndexChanged.connect(self._fill)
        form.addRow('Показывать тип:', self.kind)
        self.rot = QComboBox()
        for r in range(4):
            self.rot.addItem('%d°' % (90 * r), r)
        form.addRow('Поворот:', self.rot)
        lay.addLayout(form)
        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(ICON, ICON))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setSpacing(4)
        lay.addWidget(self.grid, 1)
        go = QPushButton('Красить выбранной плиткой (левая кнопка; [ ] — радиус)')
        go.clicked.connect(self._go); lay.addWidget(go)
        pick = QPushButton('Взять плитку с карты кликом')
        pick.clicked.connect(self._pick); lay.addWidget(pick)
        tr = QPushButton('Перенести текстуру из другой зоны…')
        tr.clicked.connect(self._transfer); lay.addWidget(tr)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel('Тип плитки (лава, болото…) задан таблицей карты: у каждой из %d подплиток он свой. Рисунок '
                      'и тип меняются вместе. Что игра делает на лаве/болоте (урон, проходимость), не проверялось. '
                      'Сохраняйте кнопкой «Сохранить рельеф».' % len(self.mpr.tile_types))
        note.setWordWrap(True); lay.addWidget(note)
        self._fill()

    def _fill(self):
        self.grid.clear()
        tex = self.tex.currentData()
        want = self.kind.currentData()
        if tex is None:
            return
        src = self.sources[tex % len(self.sources)] if self.sources else None
        for idx in range(64):
            t = terrain_edit.tile_type(self.mpr, tex, idx)
            if want is not None and want >= 0 and t != want:
                continue
            it = QListWidgetItem(_icon(src, idx), '%d %s' % (idx, _name(t)))
            it.setData(Qt.UserRole, idx)
            it.setToolTip('плитка %d, тип %s' % (idx, _name(t)))
            self.grid.addItem(it)
        if self.grid.count():
            self.grid.setCurrentRow(0)

    def _transfer(self):
        from transfer_dialog import TransferDialog
        self._tr = TransferDialog(self.vp, self)
        self._tr.finished.connect(self._refresh_after_transfer)
        self._tr.show()

    def _refresh_after_transfer(self, *_):
        self.sources = self.vp.terrain.sources
        self.tex.blockSignals(True)
        self.tex.clear()
        for i in range(self.mpr.n_texture):
            self.tex.addItem('текстура %d  (%s%03d.mmp)' % (i, self.mpr.zone_name, i), i)
        self.tex.blockSignals(False)
        self.kind.blockSignals(True)
        self.kind.clear(); self.kind.addItem('все типы', -1)
        for t in sorted(set(self.mpr.tile_types)):
            self.kind.addItem('%s (%d)' % (_name(t), t), t)
        self.kind.blockSignals(False)
        self._fill()

    def _go(self):
        it = self.grid.currentItem()
        if it is None:
            self.status.setText('Выберите плитку в палитре.'); return
        idx, tex, rot = it.data(Qt.UserRole), self.tex.currentData(), self.rot.currentData()
        self.vp.set_paint(tex, idx, rot)
        self.status.setText('Кисть включена: текстура %d, плитка %d (%s).' % (
            tex, idx, _name(terrain_edit.tile_type(self.mpr, tex, idx))))

    def _pick(self):
        self.hide()

        def got(x, y):
            sx, sy = int(x) // 32, int(y) // 32
            sec = self.mpr.sectors.get((sx, sy))
            if sec is not None:
                t = sec.land_tiles[(int(y) - sy * 32) // 2][(int(x) - sx * 32) // 2]
                self.tex.setCurrentIndex(self.tex.findData(t.texture))
                self.kind.setCurrentIndex(0)
                self._fill()
                for r in range(self.grid.count()):
                    if self.grid.item(r).data(Qt.UserRole) == t.index:
                        self.grid.setCurrentRow(r)
                self.rot.setCurrentIndex(t.rotation)
            self.show(); self.raise_()
        self.vp.pick_callback = got
