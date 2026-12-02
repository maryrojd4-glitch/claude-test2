"""Step 27: "Новый объект из .obj" - model + texture into figures.res/textures.res, optionally placed on the map."""
import os
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

import new_object


class NewObjectDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.viewport = viewport
        self.setWindowTitle('Новый объект из .obj')
        self.resize(620, 420)
        lay = QVBoxLayout(self)
        self.res_label = QLabel('')
        self.res_label.setWordWrap(True)
        lay.addWidget(self.res_label)

        form = QFormLayout()
        self.obj_edit = QLineEdit()
        b = QPushButton('Выбрать .obj...')
        b.clicked.connect(self._pick_obj)
        r = QHBoxLayout(); r.addWidget(self.obj_edit, 1); r.addWidget(b)
        form.addRow('Модель (.obj):', r)
        self.tex_edit = QLineEdit()
        self.tex_edit.setPlaceholderText('пусто = взять из .mtl; нет картинки — текстура default0')
        b2 = QPushButton('Выбрать PNG...')
        b2.clicked.connect(self._pick_tex)
        r2 = QHBoxLayout(); r2.addWidget(self.tex_edit, 1); r2.addWidget(b2)
        form.addRow('Текстура (PNG):', r2)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText('латиница, цифры, _ ; до 16 знаков, например flor001')
        form.addRow('Имя шаблона:', self.name_edit)
        self.height = QDoubleSpinBox()
        self.height.setRange(0.05, 60.0)
        self.height.setDecimals(2)
        self.height.setValue(0.7)
        self.height.setSuffix(' м')
        form.addRow('Высота в игре:', self.height)
        self.yup = QCheckBox('Ось «вверх» в .obj — Y (Blender 2.79 / обычный экспорт .obj)')
        self.yup.setChecked(True)
        form.addRow('', self.yup)
        self.place = QCheckBox('Поставить на карту в точку, куда смотрит камера')
        self.place.setChecked(True)
        form.addRow('', self.place)
        lay.addLayout(form)

        self.go = QPushButton('Добавить в игру')
        self.go.clicked.connect(self._add)
        lay.addWidget(self.go)
        self.note = QLabel(
            'Добавляется только статичная модель из одной части (цветы, камни, кусты, мелкий декор): '
            'запись в figures.res, текстура DXT1 в textures.res (нужная часть картинки вырезается). '
            'Первая перезапись файла оставляет рядом .bak — работай с копией игры. Карту после постановки '
            'сохрани кнопкой сохранения объектов. В самой игре проверено на одном цветке.')
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.figures_res, self.textures_res = self._guess()
        self._refresh_paths()

    def _guess(self):
        p = getattr(self.viewport, '_figures_res_path', None)
        doc = self.viewport.mob_doc
        if (not p or not Path(p).is_file()) and doc is not None:
            p = Path(doc.path).parent.parent / 'Res' / 'figures.res'
        if p and Path(p).is_file():
            t = Path(p).parent / 'textures.res'
            return str(p), (str(t) if t.is_file() else None)
        return None, None

    def _refresh_paths(self):
        if self.figures_res:
            self.res_label.setText('figures.res: %s\ntextures.res: %s' % (self.figures_res, self.textures_res or 'не найден'))
        else:
            self.res_label.setText('Открой зону (.mob) из папки игры — оттуда возьмутся figures.res и textures.res.')

    def _pick_obj(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Модель', '', 'Wavefront OBJ (*.obj)')
        if p:
            self.obj_edit.setText(p)
            if not self.name_edit.text():
                import re
                self.name_edit.setText(re.sub(r'[^a-z0-9_]', '', Path(p).stem.lower())[:16])
            tex = new_object.find_texture(p)
            if tex and not self.tex_edit.text():
                self.tex_edit.setText(tex)

    def _pick_tex(self):
        p, _ = QFileDialog.getOpenFileName(self, 'Текстура', '', 'Картинки (*.png *.jpg *.jpeg *.bmp *.tga)')
        if p:
            self.tex_edit.setText(p)

    def _add(self):
        if not self.figures_res or not self.textures_res:
            QMessageBox.warning(self, 'Новый объект', 'Не найдены figures.res / textures.res: открой зону из папки игры.')
            return
        obj = self.obj_edit.text().strip()
        if not os.path.isfile(obj):
            QMessageBox.warning(self, 'Новый объект', 'Выбери файл .obj.')
            return
        name = self.name_edit.text().strip()
        png = self.tex_edit.text().strip() or None
        v = self.viewport
        try:
            v.close_object_textures()
            try:
                info = new_object.add_new_object(self.figures_res, self.textures_res, obj, name,
                                                 height=self.height.value(), y_up=self.yup.isChecked(), png_path=png)
            finally:
                v.reopen_object_textures()
        except Exception as ex:
            QMessageBox.warning(self, 'Новый объект', str(ex))
            return
        new_object.register_in_catalog(name, info['texture'])
        msg = ('Добавлено «%s»: %d вершин, %d треугольников, %.2f×%.2f×%.2f м, текстура %s.'
               % (name, info['vertices'], info['triangles'], *info['size'],
                  ('%dx%d' % info['tex_size']) if info['tex_size'] else 'default0'))
        if self.place.isChecked():
            if v.mob_doc is None:
                msg += ' Карта не открыта — объект не поставлен.'
            else:
                try:
                    v.create_object('object', {'template': name})
                    msg += ' Поставлен на карту (не забудь сохранить объекты зоны).'
                except Exception as ex:
                    msg += ' Не поставлен: %s' % ex
        self.note.setText(msg)
