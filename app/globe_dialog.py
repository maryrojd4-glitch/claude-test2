"""Кнопка «Глобальная карта: границы зон»: рисование жёлтых границ новой зоны на карте острова."""
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

import globe_map as G

SCALE = 1.5


class Canvas(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.o = owner
        self.setMouseTracking(True)

    def sizeHint(self):
        return self.o.pix.size() if self.o.pix else super().sizeHint()

    def paintEvent(self, _e):
        p = QPainter(self)
        if self.o.pix:
            p.drawPixmap(0, 0, self.o.pix)
        pen = QPen(Qt.red); pen.setWidth(2); p.setPen(pen)
        pts = self.o.points
        for a, b in zip(pts, pts[1:]):
            p.drawLine(QPoint(*self.o.to_view(a)), QPoint(*self.o.to_view(b)))
        for a in pts:
            x, y = self.o.to_view(a)
            p.drawEllipse(QPoint(x, y), 4, 4)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.o.points.append((e.position().x() / SCALE, e.position().y() / SCALE))
        elif e.button() == Qt.RightButton and self.o.points:
            self.o.points.pop()
        self.update()


class GlobeDialog(QDialog):
    def __init__(self, game_dir, parent=None):
        super().__init__(parent)
        self.res = Path(game_dir) / 'Res' / 'textures.res'
        self.setWindowTitle('Глобальная карта: границы зон')
        self.setModal(False)
        self.resize(900, 900)
        self.points = []
        self.history = []
        self.img = None
        self.pix = None
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.island = QComboBox()
        for k, v in G.ISLANDS.items():
            self.island.addItem(v, k)
        self.island.currentIndexChanged.connect(self._load)
        top.addWidget(QLabel('Остров:')); top.addWidget(self.island)
        self.clean = QCheckBox('показать без границ (…mapg)')
        self.clean.toggled.connect(self._refresh)
        top.addWidget(self.clean); top.addStretch(1)
        lay.addLayout(top)
        self.canvas = Canvas(self)
        sa = QScrollArea(); sa.setWidget(self.canvas); lay.addWidget(sa, 1)
        row = QHBoxLayout()
        for text, fn in (('Нарисовать границу (замкнуть контур)', lambda: self._commit(True)),
                         ('Нарисовать как линию (не замыкать)', lambda: self._commit(False)),
                         ('Отменить последнюю границу', self._undo),
                         ('Сохранить в textures.res', self._save)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel('Левая кнопка — добавить вершину, правая — убрать последнюю. Затем «Нарисовать границу». '
                      'Границы зон нарисованы прямо в текстуре острова (gipatmap = gipatmapg + жёлтые линии), поэтому '
                      'для новой зоны контур дорисовывается здесь. Зелёная подсветка выбранной зоны в игре, судя по '
                      'всему, строится отдельно — как именно, я не выяснила. Положение маркера зоны задаётся в '
                      'окне «Зоны: подземелье и глобус» (формат x y z соответствует модели острова; перевод в пиксели '
                      'этой карты не выяснен). Работайте на КОПИИ игры; при первой перезаписи рядом создаётся .bak. '
                      'Как игра покажет дорисованную границу, не проверялось.')
        note.setWordWrap(True); lay.addWidget(note)
        self._load()

    def to_view(self, p):
        return int(p[0] * SCALE), int(p[1] * SCALE)

    def _load(self):
        isl = self.island.currentData()
        try:
            self.img, _fmt = G.load(self.res, G.tex_names(isl)[0])
            self.base_clean, _ = G.load(self.res, G.tex_names(isl)[1])
        except Exception as ex:
            self.status.setText('Не удалось прочитать карту острова: %s' % ex)
            self.img = None; self.pix = None; return
        self.history = []; self.points = []
        self._refresh()

    def _refresh(self):
        if self.img is None:
            return
        src = self.base_clean if self.clean.isChecked() else self.img
        bg = Image.new('RGBA', src.size, (255, 0, 255, 255)); bg.alpha_composite(src)
        v = bg.resize((int(src.width * SCALE), int(src.height * SCALE)), Image.BILINEAR)
        q = QImage(v.tobytes(), v.width, v.height, v.width * 4, QImage.Format_RGBA8888).copy()
        self.pix = QPixmap.fromImage(q)
        self.canvas.setFixedSize(self.pix.size())
        self.canvas.update()

    def _commit(self, closed):
        if len(self.points) < 2:
            self.status.setText('Нужно хотя бы две вершины.'); return
        self.history.append(self.img)
        self.img = G.draw_border(self.img, self.points, closed=closed)
        self.points = []
        self.clean.setChecked(False)
        self._refresh()
        self.status.setText('Граница нарисована (пока только в окне). Нажмите «Сохранить в textures.res».')

    def _undo(self):
        if self.history:
            self.img = self.history.pop()
            self._refresh()

    def _save(self):
        try:
            G.save(self.res, self.island.currentData(), self.img)
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.status.setText('Записано: %s.mmp в %s (рядом .bak при первой перезаписи).' % (
            G.tex_names(self.island.currentData())[0], self.res))
