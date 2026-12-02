"""Export a game model to .obj (Blender) / import an edited .obj back (step 24)."""
import os
from pathlib import Path

from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QPushButton, QVBoxLayout)

import model_io


class ModelDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.viewport = viewport
        self.setWindowTitle('Модели: экспорт / импорт .obj (Blender)')
        self.resize(560, 560)
        lay = QVBoxLayout(self)

        self.res_path = self._guess_figures_res()
        self.res_label = QLabel('')
        self.res_label.setWordWrap(True)
        lay.addWidget(self.res_label)
        pick = QPushButton('Выбрать figures.res...')
        pick.clicked.connect(self._pick_res)
        lay.addWidget(pick)

        self.filter = QLineEdit()
        self.filter.setPlaceholderText('Фильтр по имени модели')
        self.filter.textChanged.connect(self._apply_filter)
        lay.addWidget(self.filter)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)

        row = QHBoxLayout()
        b1 = QPushButton('Экспорт в .obj...')
        b1.clicked.connect(self._export)
        b2 = QPushButton('Импорт из .obj...')
        b2.clicked.connect(self._import)
        row.addWidget(b1)
        row.addWidget(b2)
        lay.addLayout(row)
        self.note = QLabel(
            'Экспорт: части модели — отдельные группы o, текстуры сохраняются в PNG рядом (если известны). '
            'Импорт: группы .obj с теми же именами заменяют части; нужны UV у всех граней. '
            'Пересобирается только базовая форма. Результат пишется в выбранный figures.res '
            '(при первой перезаписи рядом остаётся .bak) — работай с копией игры. '
            'После импорта заново открой зону. В самой игре не проверено.')
        self.note.setWordWrap(True)
        lay.addWidget(self.note)

        self._all = []
        self._reload()

    # -- helpers
    def _guess_figures_res(self):
        p = getattr(self.viewport, '_figures_res_path', None)
        if p and Path(p).is_file():
            return str(p)
        doc = self.viewport.mob_doc
        if doc is not None:
            cand = Path(doc.path).parent.parent / 'Res' / 'figures.res'
            if cand.is_file():
                return str(cand)
        return None

    def _pick_res(self):
        p, _ = QFileDialog.getOpenFileName(self, 'figures.res', self.res_path or '', 'figures.res (*.res)')
        if p:
            self.res_path = p
            self._reload()

    def _reload(self):
        self._all = []
        if self.res_path:
            self.res_label.setText('Файл моделей: %s' % self.res_path)
            try:
                self._all = model_io.list_models(self.res_path)
            except Exception as ex:
                self.res_label.setText('Не удалось прочитать %s: %s' % (self.res_path, ex))
        else:
            self.res_label.setText('figures.res не найден — выбери вручную.')
        self._apply_filter()
        sel = getattr(self.viewport, 'selected_obj', None)
        if sel is not None and sel.template:
            self.filter.setText(sel.template)

    def _apply_filter(self):
        t = self.filter.text().strip().lower()
        self.list.clear()
        for n in self._all:
            if t in n.lower():
                self.list.addItem(n)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _current(self):
        it = self.list.currentItem()
        return it.text() if it else None

    # -- actions
    def _export(self):
        name = self._current()
        if not name or not self.res_path:
            self.note.setText('Выбери модель в списке.')
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Сохранить .obj', name + '.obj', 'Wavefront OBJ (*.obj)')
        if not path:
            return
        tex = Path(self.res_path).parent / 'textures.res'
        try:
            r = model_io.export_obj(self.res_path, name, path, str(tex) if tex.is_file() else None)
        except Exception as ex:
            QMessageBox.warning(self, 'Экспорт', str(ex))
            return
        self.note.setText('Готово: частей %d, треугольников %d. Файлы: %s' % (
            r['parts'], r['triangles'], ', '.join(os.path.basename(f) for f in r['files'])))

    def _import(self):
        name = self._current()
        if not name or not self.res_path:
            self.note.setText('Выбери в списке модель, чьи части заменить.')
            return
        obj, _ = QFileDialog.getOpenFileName(self, 'Открыть .obj', '', 'Wavefront OBJ (*.obj)')
        if not obj:
            return
        out, _ = QFileDialog.getSaveFileName(self, 'Куда записать figures.res', self.res_path, 'figures.res (*.res)')
        if not out:
            return
        try:
            r = model_io.import_obj(obj, self.res_path, name, out)
        except Exception as ex:
            QMessageBox.warning(self, 'Импорт', str(ex))
            return
        msg = 'Заменено частей: %d.' % len(r['replaced'])
        if r['untouched']:
            msg += ' Не тронуты: %d.' % len(r['untouched'])
        if r['unknown_groups']:
            msg += ' Группы без пары (пропущены): %s.' % ', '.join(r['unknown_groups'][:6])
        self.note.setText(msg + ' Записано: %s. Заново открой зону.' % r['path'])
