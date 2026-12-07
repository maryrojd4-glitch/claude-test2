"""Окно «Мини-карта»: строит мини-карту открытой зоны и записывает её в textures.res (копия игры), при желании
прописывает имя в строке «#maps» блока зоны в map.txt (Res/texts.res). Перед первой перезаписью делается .bak."""
from pathlib import Path

from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout)

import briefing_zone
import minimap
import mmp_writer
import mpr_parser
import new_object
import zone_catalog
from resfile import ResFile


class MinimapDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        mob = Path(viewport.mob_doc.path)
        self.zone = mob.stem
        self.maps = mob.parent
        self.res = self.maps.parent / 'Res'
        self.setWindowTitle('Мини-карта: %s' % self.zone)
        lay = QVBoxLayout(self)
        self.preview = QLabel()
        lay.addWidget(self.preview)
        form = QFormLayout()
        self.name = QLineEdit('%smap' % self.zone)
        form.addRow('Имя текстуры (без .mmp):', self.name)
        lay.addLayout(form)
        self.info = QLabel('')
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        for text, fn in (('Пересобрать', self._build), ('Записать в textures.res и map.txt', self._write),
                         ('Сохранить PNG…', self._png)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            lay.addWidget(b)
        self.img = None
        self._build()

    def _build(self):
        try:
            mpr = mpr_parser.parse(str(self.maps / (self.zone + '.mpr')))
            res = ResFile(str(self.res / 'textures.res'))
            try:
                self.img = minimap.render(mpr, res)
            finally:
                res.close()
        except Exception as ex:
            self.info.setText('Не получилось построить: %s' % ex)
            return
        rgb = self.img.convert('RGB')
        qi = QImage(rgb.tobytes(), 256, 256, 256 * 3, QImage.Format_RGB888).copy()
        self.preview.setPixmap(QPixmap.fromImage(qi))
        self.info.setText('Мини-карта %d×%d секторов построена (256×256, DXT1).' % (mpr.n_x_sector, mpr.n_y_sector))

    def _png(self):
        if self.img is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Сохранить PNG', self.name.text() + '.png', 'PNG (*.png)')
        if path:
            self.img.save(path)

    def _write(self):
        if self.img is None:
            return
        name = self.name.text().strip().lower()
        if not name or not name.replace('_', '').isalnum():
            self.info.setText('Имя: латинские буквы, цифры и _.')
            return
        done = []
        try:
            tex = str(self.res / 'textures.res')
            new_object._rewrite_res(tex, tex, {name + '.mmp': mmp_writer.write_mmp(self.img, 'dxt1')})
            done.append('Res/textures.res: %s.mmp' % name)
            texts = str(self.res / 'texts.res')
            text = briefing_zone._text_of(texts, 'map.txt')
            props = zone_catalog.get_props(text, self.zone)
            old = props.get('maps')
            if old and len(old) >= 2:
                parts = old[1].split()
                parts[0] = name
                text = zone_catalog.set_prop(text, self.zone, '#maps', [old[0], ' '.join(parts)])
                new_object._rewrite_res(texts, texts, {'map.txt': text.encode('cp1251')})
                done.append('map.txt: «#maps» → %s' % ' '.join(parts))
            else:
                done.append('в map.txt у зоны нет строки «#maps» — имя там не менялось')
        except Exception as ex:
            self.info.setText('Ошибка: %s' % ex)
            return
        self.info.setText('Готово: ' + '; '.join(done))
