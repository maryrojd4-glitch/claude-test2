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
        pen2 = QPen(Qt.cyan); pen2.setWidth(2); p.setPen(pen2)
        for label, (px, py), kind in self.o.markers():
            x, y = self.o.to_view((px, py))
            p.drawRect(x - 4, y - 4, 8, 8) if kind == 'zone' else p.drawEllipse(QPoint(x, y), 3, 3)
            if kind == 'zone' or self.o.show_quests.isChecked():
                p.drawText(x + 6, y - 4, label)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            pt = self.o.from_view(e.position().x(), e.position().y())
            if self.o.pending is not None:
                self.o.pending(pt)
            else:
                self.o.points.append(pt)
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
        self.pending = None
        self.aff = None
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
        top.addWidget(self.clean)
        self.show_quests = QCheckBox('точки квестов'); self.show_quests.toggled.connect(lambda *_: self.canvas.update())
        top.addWidget(self.show_quests); top.addStretch(1)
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
        row2 = QHBoxLayout()
        for text, fn in (('Привязка: показать опорные точки по карте…', self._calibrate),
                         ('Поставить зоне позицию кликом…', self._place_zone)):
            b = QPushButton(text); b.clicked.connect(fn); row2.addWidget(b)
        lay.addLayout(row2)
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

    # Игра показывает карту перевёрнутой по вертикали относительно файла (верное положение — по вашему скриншоту):
    # точки хранятся в координатах ТЕКСТУРЫ, на экране y отражается.
    def to_view(self, p):
        h = self.img.height if self.img else 512
        return int(p[0] * SCALE), int((h - p[1]) * SCALE)

    def from_view(self, x, y):
        h = self.img.height if self.img else 512
        return x / SCALE, h - y / SCALE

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

    # ---- привязка позиций map.txt к пикселям карты ------------------------------
    def _map_text(self):
        import briefing_zone
        return briefing_zone._text_of(str(self.res.parent / 'texts.res'), 'map.txt')

    def refs(self):
        return G.parse_points(self._map_text(), self.island.currentData())

    def markers(self):
        if self.aff is None:
            return []
        out = []
        import zone_catalog as C
        for label, x, y, _z in self.refs():
            out.append((label.replace('зона ', '').replace('квест ', ''), G.to_pixel(self.aff, x, y),
                        'zone' if label.startswith('зона') else 'quest'))
        return out

    def _calibrate(self):
        """Две и более опорные точки: выбираете точку из списка, кликаете, где она лежит на карте."""
        from PySide6.QtWidgets import QInputDialog
        refs = self.refs()
        if len(refs) < 2:
            self.status.setText('Для этого острова в map.txt меньше двух опорных точек.'); return
        self._cal = []
        self._cal_refs = refs

        def ask():
            names = ['%s  (%g %g)' % (r[0], r[1], r[2]) for r in self._cal_refs]
            name, ok = QInputDialog.getItem(self, 'Привязка', 'Опорная точка №%d — выберите, где она на карте:'
                                            % (len(self._cal) + 1), names, 0, False)
            if not ok:
                self.pending = None; self.status.setText('Привязка отменена.'); return
            r = self._cal_refs[names.index(name)]
            self.status.setText('Кликните по карте место «%s».' % r[0])

            def got(pt):
                self._cal.append(((r[1], r[2]), pt))
                self.pending = None
                if len(self._cal) < 2:
                    ask(); return
                try:
                    self.aff = G.solve_affine(self._cal)
                except ValueError as ex:
                    self._cal = self._cal[:-1]; self.status.setText('Ошибка: %s Выберите другую точку.' % ex); ask(); return
                self.canvas.update()
                self.status.setText('Привязка готова по %d точкам. Голубое — зоны, «точки квестов» — квесты. Чем дальше '
                                    'друг от друга опорные точки, тем точнее; проверьте по знакомым местам.' % len(self._cal))
            self.pending = got
        ask()

    def _place_zone(self):
        if self.aff is None:
            self.status.setText('Сначала сделайте привязку.'); return
        import zone_catalog as C
        from PySide6.QtWidgets import QInputDialog
        info = [z for z in C.all_zone_info(self._map_text()) if z[1] == self.island.currentData()]
        zones = [z[0] for z in info]
        name, ok = QInputDialog.getItem(self, 'Позиция зоны', 'Какой зоне поставить позицию:', zones, 0, False)
        if not ok:
            return
        self.status.setText('Кликните по карте место зоны «%s».' % name)

        def got(pt):
            self.pending = None
            import new_object
            try:
                x, y = G.to_world(self.aff, *pt)
                text = self._map_text()
                old = C.get_props(text, name).get('position', ['0 0 0'])[0].split()
                z = float(old[2]) if len(old) == 3 and float(old[2]) else 0.3
                text = C.set_globe(text, name, None, (round(x, 3), round(y, 3), z))
                new_object._rewrite_res(str(self.res.parent / 'texts.res'), str(self.res.parent / 'texts.res'),
                                        {'map.txt': text.encode('cp1251')})
            except Exception as ex:
                self.status.setText('Ошибка: %s' % ex); return
            self.canvas.update()
            self.status.setText('Зоне %s записана позиция %.3f %.3f %.3f в map.txt.' % (name, x, y, z))
        self.pending = got

    def _refresh(self):
        if self.img is None:
            return
        src = self.base_clean if self.clean.isChecked() else self.img
        bg = Image.new('RGBA', src.size, (255, 0, 255, 255)); bg.alpha_composite(src)
        v = bg.transpose(Image.FLIP_TOP_BOTTOM).resize((int(src.width * SCALE), int(src.height * SCALE)), Image.BILINEAR)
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
