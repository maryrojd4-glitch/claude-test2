"""Перенос текстуры земли из другой зоны (лава, болото, снег…) в открытую карту."""
from collections import Counter
from pathlib import Path

from PIL import Image
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QLabel, QMessageBox, QPushButton, QRadioButton,
                               QVBoxLayout)

import mmp_parser
import mpr_parser
import terrain_texture
import tile_transfer
from resfile import ResFile


def _name(t):
    return mpr_parser.TILE_TYPE_NAMES[t] if t < len(mpr_parser.TILE_TYPE_NAMES) else str(t)


class TransferDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.vp = viewport
        self.dst = viewport.terrain.mpr
        self.res_path = viewport._find_textures_res(Path(viewport.mpr_path))
        self.setWindowTitle('Перенос текстуры земли из другой зоны')
        self.setModal(False)
        self.src = None
        lay = QVBoxLayout(self)
        if not self.res_path:
            lay.addWidget(QLabel('textures.res не найден рядом с картой (ожидается Res/textures.res копии игры).'))
            return
        form = QFormLayout()
        self.zone = QComboBox()
        maps = Path(viewport.mpr_path).parent
        for p in sorted(maps.glob('*.mpr')):
            if p.stem.lower() != self.dst.zone_name.lower():
                self.zone.addItem(p.stem, str(p))
        self.zone.currentIndexChanged.connect(self._load_src)
        form.addRow('Зона-источник:', self.zone)
        self.tex = QComboBox()
        self.tex.currentIndexChanged.connect(self._preview)
        form.addRow('Текстура:', self.tex)
        lay.addLayout(form)
        self.pic = QLabel(); lay.addWidget(self.pic)
        self.new = QRadioButton('Добавить новой текстурой (сейчас в зоне %d из %d)' % (
            self.dst.n_texture, tile_transfer.MAX_TEXTURES))
        self.rep = QRadioButton('Заменить текстуру в зоне:')
        self.slot = QComboBox()
        use = tile_transfer.slot_usage(self.dst)
        for i in range(self.dst.n_texture):
            self.slot.addItem('№%d (плиток на карте: %d)' % (i, use.get(i, 0)), i)
        full = self.dst.n_texture >= tile_transfer.MAX_TEXTURES
        self.new.setEnabled(not full)
        (self.rep if full else self.new).setChecked(True)
        lay.addWidget(self.new); lay.addWidget(self.rep); lay.addWidget(self.slot)
        go = QPushButton('Перенести'); go.clicked.connect(self._go); lay.addWidget(go)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel('Файл текстуры копируется в Res/textures.res КОПИИ игры (рядом .bak) под именем этой зоны, '
                      '64 типа плиток — в таблицу карты. Карту затем сохраните кнопкой «Сохранить рельеф». '
                      'Пока карта не сохранена, при замене текстура в textures.res уже новая. Принимает ли игра '
                      'девятую/добавленную текстуру, не проверялось (в оригинале от 3 до 8).')
        note.setWordWrap(True); lay.addWidget(note)
        self._load_src()

    def _load_src(self):
        self.tex.clear()
        p = self.zone.currentData()
        if not p:
            return
        self.src = mpr_parser.parse(p)
        for i in range(self.src.n_texture):
            types = Counter(self.src.tile_types[i * 64:(i + 1) * 64])
            self.tex.addItem('№%d: %s' % (i, ', '.join('%s×%d' % (_name(t), n) for t, n in types.most_common(4))), i)

    def _preview(self):
        i = self.tex.currentData()
        if self.src is None or i is None:
            return
        try:
            data = tile_transfer.read_texture_bytes(self.res_path, self.src.zone_name, i)
            w, h, rgba = mmp_parser.parse(data).rgba_mip0()
            im = Image.frombytes('RGBA', (w, h), rgba).resize((256, 256))
            q = QImage(im.tobytes(), 256, 256, 1024, QImage.Format_RGBA8888).copy()
            self.pic.setPixmap(QPixmap.fromImage(q))
        except Exception as ex:
            self.pic.setText('Не удалось показать: %s' % ex)

    def _go(self):
        i = self.tex.currentData()
        if self.src is None or i is None:
            return
        slot = None if self.new.isChecked() else self.slot.currentData()
        if slot is not None and QMessageBox.question(
                self, 'Замена текстуры', 'Плитки карты с текстурой №%d поменяют вид. Заменить?' % slot) != QMessageBox.Yes:
            return
        try:
            self.vp.close_object_textures()
            try:
                got = tile_transfer.transfer(self.src, i, self.dst, self.res_path, replace_slot=slot)
            finally:
                self.vp.reopen_object_textures()
            self.vp.reload_ground_textures()
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        par = self.parent()
        if par is not None and hasattr(par, '_refresh_after_transfer'):
            par._refresh_after_transfer()
        self.status.setText('Готово: текстура зоны %s №%d стала текстурой №%d этой карты. Откройте «Кисть: плитки…» '
                            'и красьте. Не забудьте «Сохранить рельеф».' % (self.src.zone_name, i, got))
