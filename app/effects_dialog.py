"""Кнопка «Эффекты и заклинания»: просмотр заклинаний, листов спрайтов (сетка 4×4, анимация кадров), света заклинания;
подмена листа своим PNG. Поведение частиц (скорость, размер…) здесь НЕ редактируется: оно, судя по документам
EI Rebuild, зашито в exe игры."""
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QTableWidget, QTableWidgetItem, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
                               QPushButton, QVBoxLayout)

import effects_info
import mmp_parser
import mmp_writer
import new_object
from resfile import ResFile


class EffectsDialog(QDialog):
    def __init__(self, game_dir, parent=None):
        super().__init__(parent)
        self.res = Path(game_dir) / 'Res'
        self.setWindowTitle('Эффекты и заклинания')
        self.setModal(False)
        self.resize(900, 560)
        self.spells = effects_info.spells_list(self.res / 'database.res')
        self.names = effects_info.texture_names(self.res / 'textures.res')
        self.frame = 0
        self.sheet = None
        lay = QHBoxLayout(self)
        self.list = QListWidget()
        for s in self.spells:
            self.list.addItem('%s — %s' % (s['name'], s['code']))
        self.list.currentRowChanged.connect(self._spell)
        lay.addWidget(self.list, 2)
        right = QVBoxLayout()
        self.info = QLabel(''); self.info.setWordWrap(True)
        right.addWidget(self.info)
        self.icon = QLabel(); self.icon.setFixedSize(64, 64)
        right.addWidget(self.icon)
        self.light = QLabel(); self.light.setFixedHeight(18)
        right.addWidget(self.light)
        self.tex = QComboBox(); self.tex.currentTextChanged.connect(self._load_tex)
        right.addWidget(QLabel('Лист спрайтов (подбор по имени — подсказка, не знание игры):'))
        right.addWidget(self.tex)
        row = QHBoxLayout()
        self.sheet_lbl = QLabel(); self.sheet_lbl.setFixedSize(512, 512)
        self.frame_lbl = QLabel(); self.frame_lbl.setFixedSize(128, 128)
        self.frame_lbl.setStyleSheet('background:#222')
        row.addWidget(self.sheet_lbl); row.addWidget(self.frame_lbl)
        right.addLayout(row)
        self.play = QCheckBox('Листать кадры'); self.play.setChecked(True)
        right.addWidget(self.play)
        b = QPushButton('Типы частиц в картах…'); b.clicked.connect(self._particles)
        right.addWidget(b)
        b = QPushButton('Заменить лист своим PNG…'); b.clicked.connect(self._replace)
        right.addWidget(b)
        self.status = QLabel(''); self.status.setWordWrap(True); right.addWidget(self.status)
        note = QLabel('Замена пишется в Res/textures.res КОПИИ игры (рядом .bak), размер сохраняется, формат — ARGB8. '
                      'В игре не проверялось.')
        note.setWordWrap(True); right.addWidget(note)
        lay.addLayout(right, 5)
        self.timer = QTimer(self); self.timer.timeout.connect(self._tick); self.timer.start(120)
        if self.spells:
            self.list.setCurrentRow(0)

    def _spell(self, i):
        if i < 0:
            return
        s = self.spells[i]
        self.info.setText('%s  [%s]\nшкола: %s   мана: %g   дальность: %g\nсвет: радиус %g, затухание %g'
                          % (s['name'], s['code'], s['school'], s['mana'], s['range'], s['light_radius'], s['fadeout']))
        r, g, b = s['light']
        self.light.setStyleSheet('background: rgb(%d,%d,%d); color:#fff' % (r, g, b))
        self.light.setText('  цвет света RGB %d %d %d' % (r, g, b))
        self._show_icon(i)
        self.tex.blockSignals(True)
        self.tex.clear()
        self.tex.addItems(effects_info.candidates(s['code'], self.names))
        self.tex.blockSignals(False)
        self._load_tex(self.tex.currentText())

    def _show_icon(self, row):
        self.icon.clear()
        n = effects_info.spell_icon_index(row, 37)
        if n is None:
            return
        res = ResFile(str(self.res / 'textures.res'))
        try:
            with res.open('spell%04d.mmp' % n) as f:
                m = mmp_parser.parse(f.read())
        except Exception:
            return
        finally:
            res.close()
        w, h, data = m.rgba_mip0()
        qi = QImage(bytes(data), w, h, QImage.Format_RGBA8888)
        self.icon.setPixmap(QPixmap.fromImage(qi.copy()))
        self.icon.setToolTip('значок spell%04d — подбор по порядку строки, не проверен' % n)

    def _particles(self):
        d = QDialog(self); d.setWindowTitle('Типы частиц в картах'); d.resize(640, 420)
        lay = QVBoxLayout(d)
        types = effects_info.particle_types(self.res.parent / 'Maps')
        tbl = QTableWidget(len(types), 5)
        tbl.setHorizontalHeaderLabels(['Тип', 'Имя', 'Штук', 'Масштабы', 'Карты'])
        for r, (t, e) in enumerate(sorted(types.items(), key=lambda kv: (kv[0] is None, kv[0]))):
            name = effects_info.KNOWN_PARTICLE_NAMES.get(t, '?')
            maps = ', '.join('%s×%d' % kv for kv in sorted(e['maps'].items(), key=lambda kv: -kv[1])[:8])
            for c, v in enumerate(['0x%X (%s)' % (t, t) if t is not None else '-', name, e['count'],
                                   ', '.join('%g' % x for x in sorted(e['scales'])), maps]):
                tbl.setItem(r, c, QTableWidgetItem(str(v)))
        tbl.resizeColumnsToContents()
        lay.addWidget(tbl)
        lay.addWidget(QLabel('Тип — номер встроенного эффекта игры (0x2000 + n). Эффекты зашиты в exe, их поведение здесь '
                             'не правится. Имя известно только там, где его подтверждает документ EI Rebuild (FireStar = '
                             '0x2041); остальные «?».'))
        d.exec()

    def _load_tex(self, name):
        self.sheet = None
        if not name:
            self.sheet_lbl.clear(); return
        res = ResFile(str(self.res / 'textures.res'))
        try:
            with res.open(name + '.mmp') as f:
                m = mmp_parser.parse(f.read())
        finally:
            res.close()
        w, h, data = m.rgba_mip0()
        self.sheet = Image.frombytes('RGBA', (w, h), bytes(data))
        self.frame = 0
        self._draw()

    def _draw(self):
        if self.sheet is None:
            return
        im = self.sheet.copy()
        bg = Image.new('RGBA', im.size, (40, 40, 40, 255)); bg.alpha_composite(im)
        qi = QImage(bg.tobytes('raw', 'RGBA'), bg.width, bg.height, QImage.Format_RGBA8888)
        pm = QPixmap.fromImage(qi).scaled(512, 512, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p = QPainter(pm); p.setPen(QPen(QColor(255, 255, 0, 120)))
        n = effects_info.FRAMES_COLS
        cw = pm.width() / n; ch = pm.height() / n
        for k in range(1, n):
            p.drawLine(int(k * cw), 0, int(k * cw), pm.height()); p.drawLine(0, int(k * ch), pm.width(), int(k * ch))
        c, r = self.frame % n, self.frame // n
        p.setPen(QPen(QColor(255, 80, 80), 2)); p.drawRect(int(c * cw), int(r * ch), int(cw), int(ch))
        p.end()
        self.sheet_lbl.setPixmap(pm)
        fw, fh = self.sheet.width // n, self.sheet.height // n
        fr = bg.crop((c * fw, r * fh, (c + 1) * fw, (r + 1) * fh)).resize((128, 128))
        self.frame_lbl.setPixmap(QPixmap.fromImage(QImage(fr.tobytes('raw', 'RGBA'), 128, 128, QImage.Format_RGBA8888)))

    def _tick(self):
        if self.sheet is not None and self.play.isChecked():
            self.frame = (self.frame + 1) % (effects_info.FRAMES_COLS ** 2)
            self._draw()

    def _replace(self):
        name = self.tex.currentText()
        if not name or self.sheet is None:
            self.status.setText('Сначала выберите лист.'); return
        path, _ = QFileDialog.getOpenFileName(self, 'PNG вместо «%s»' % name, '', 'PNG (*.png)')
        if not path:
            return
        try:
            im = Image.open(path).convert('RGBA').resize(self.sheet.size, Image.LANCZOS)
            data = mmp_writer.write_mmp(im, 'argb8')
            tx = str(self.res / 'textures.res')
            new_object.add_texture(tx, name, data)
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.status.setText('Лист «%s» заменён (копия — textures.res.bak).' % name)
        self._load_tex(name)
