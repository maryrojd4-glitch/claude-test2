"""
Database editor window: pick a database file from database.res, pick a block
(Weapons, Monsters, Quests, Briefings, ...), edit cells, add/clone/delete
rows, save back into a .res.
"""
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

import copy

import db_store
import safesave
import eidb
import eidb_schema as S

_READONLY_BG = QColor(235, 235, 235)


class DbEditorDialog(QDialog):
    def __init__(self, res_path, parent=None, source_path=None):
        super().__init__(parent)
        self.setWindowTitle('База данных — %s' % os.path.basename(res_path))
        self.resize(1250, 700)
        self.archive = db_store.DbArchive(res_path, source_path=source_path)
        self.dirty = self.archive.dirty
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._autosave)
        self._filling = False

        top = QHBoxLayout()
        self.file_box = QComboBox()
        self.block_box = QComboBox()
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText('Фильтр по первой колонке (имя)...')
        top.addWidget(QLabel('Файл:'))
        top.addWidget(self.file_box)
        top.addWidget(QLabel('Таблица:'))
        top.addWidget(self.block_box)
        top.addWidget(self.filter_edit, 1)

        self.table = QTableWidget()
        self.table.setAlternatingRowColors(True)

        buttons = QHBoxLayout()
        self.btn_clone = QPushButton('Дублировать строку')
        self.btn_del = QPushButton('Удалить строку')
        self.btn_save = QPushButton('Сохранить в .res')
        self.btn_save_as = QPushButton('Сохранить как...')
        for b in (self.btn_clone, self.btn_del):
            buttons.addWidget(b)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_save)
        buttons.addWidget(self.btn_save_as)

        self.info = QLabel('')
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.info)
        lay.addLayout(buttons)

        editable = [n for n in self.archive.order if n in self.archive.dbs]
        self.file_box.addItems(editable)
        self.file_box.currentIndexChanged.connect(self._file_changed)
        self.block_box.currentIndexChanged.connect(self._fill)
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.table.itemChanged.connect(self._cell_edited)
        self.btn_clone.clicked.connect(self._clone_row)
        self.btn_del.clicked.connect(self._delete_row)
        self.btn_save.clicked.connect(lambda: self._save(None))
        self.btn_save_as.clicked.connect(self._save_as)
        self._file_changed()

    # -- current selection helpers ------------------------------------------
    def _db(self):
        return self.archive.dbs[self.file_box.currentText()]

    def _bid(self):
        return self.block_box.currentData()

    def _file_changed(self):
        db = self._db()
        self.block_box.blockSignals(True)
        self.block_box.clear()
        names = db.schema.block_names.get(db.db_name, {})
        for b in db.file.blocks:
            self.block_box.addItem('%s (%d)' % (names.get(b.id, 'Block %d' % b.id), len(b.rows)), b.id)
        self.block_box.blockSignals(False)
        self._fill()

    def _columns(self, db, block):
        ids = []
        for r in block.rows:
            for f in r.fields:
                if f.id not in ids:
                    ids.append(f.id)
        ids.sort()
        return ids

    def _fill(self):
        db = self._db()
        bid = self._bid()
        if bid is None:
            return
        block = db.block(bid)
        cols = self._columns(db, block)
        self._filling = True
        self.table.clear()
        self.table.setColumnCount(len(cols))
        self.table.setRowCount(len(block.rows))
        self.table.setHorizontalHeaderLabels([db.schema.field_title(db.db_name, bid, c) for c in cols])
        self._cols = cols
        for ri in range(len(block.rows)):
            for ci, fid in enumerate(cols):
                tn, ar = db.schema.field_type(db.db_name, bid, fid)
                v = db.get(bid, ri, fid)
                item = QTableWidgetItem('' if v is None else S.format_value(v, tn))
                if tn not in S.EDITABLE:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    item.setBackground(QBrush(_READONLY_BG))
                item.setData(Qt.UserRole, item.text())     # original text
                self.table.setItem(ri, ci, item)
        self.table.resizeColumnsToContents()
        for ci in range(len(cols)):
            if self.table.columnWidth(ci) > 260:
                self.table.setColumnWidth(ci, 260)
        self._filling = False
        self._apply_filter()
        self.info.setText('Серые ячейки (сложные вложенные типы / hex) пока только для чтения.')

    def _apply_filter(self):
        t = self.filter_edit.text().strip().lower()
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            self.table.setRowHidden(r, bool(t) and (it is None or t not in it.text().lower()))

    # -- editing --------------------------------------------------------------
    def _cell_edited(self, item):
        if self._filling:
            return
        db, bid = self._db(), self._bid()
        fid = self._cols[item.column()]
        tn, ar = db.schema.field_type(db.db_name, bid, fid)
        if item.text() == item.data(Qt.UserRole):
            return                                       # untouched: never re-encode
        try:
            val = S.parse_value(item.text(), tn)
            db.set(bid, item.row(), fid, val)
        except Exception as ex:
            self._filling = True
            item.setText(item.data(Qt.UserRole))
            self._filling = False
            self.info.setText('Не принято (%s): %s' % (tn, ex))
            return
        self._filling = True
        item.setData(Qt.UserRole, item.text())
        item.setBackground(QBrush(QColor(255, 250, 200)))
        self._filling = False
        self._changed()
        self.info.setText('Изменено (автосохранение включено). «Сохранить» — записать в .res.')

    def _selected_row(self):
        r = self.table.currentRow()
        return r if r >= 0 else None

    def _clone_row(self):
        r = self._selected_row()
        if r is None:
            return
        db, bid = self._db(), self._bid()
        block = db.block(bid)
        block.rows.insert(r + 1, copy.deepcopy(block.rows[r]))
        # Row ids in the real files are all 1 (a marker, not an index), so the
        # copy keeps it. Rows are referenced by NAME (field 0), so give the
        # copy a distinct name when field 0 is a string.
        tn, _ar = db.schema.field_type(db.db_name, bid, 0)
        if tn == 'String' and block.rows[r + 1].get(0) is not None:
            names = {db.get(bid, i, 0) for i in range(len(block.rows)) if i != r + 1}
            base = db.get(bid, r + 1, 0)
            cand, k = base + ' copy', 2
            while cand in names:
                cand, k = '%s copy %d' % (base, k), k + 1
            db.set(bid, r + 1, 0, cand)
        self._changed()
        self._fill()
        self.table.selectRow(r + 1)

    def _delete_row(self):
        r = self._selected_row()
        if r is None:
            return
        db, bid = self._db(), self._bid()
        if QMessageBox.question(self, 'Удалить', 'Удалить строку %d?' % (r + 1)) != QMessageBox.Yes:
            return
        del db.block(bid).rows[r]
        self._changed()
        self._fill()

    # -- saving ---------------------------------------------------------------
    def _changed(self):
        self.dirty = True
        self.archive.dirty = True
        self._timer.start(1000)        # debounced autosave after every edit

    def _autosave(self):
        try:
            self.archive.autosave()
        except Exception as ex:
            self.info.setText('Автосохранение не удалось: %s' % ex)

    def _save(self, path):
        try:
            out = self.archive.save(path)
        except Exception as ex:
            QMessageBox.critical(self, 'Ошибка сохранения', str(ex))
            return
        self._timer.stop()
        self.dirty = False
        self.info.setText('Сохранено: %s (копия оригинала — .bak рядом, если файл перезаписан впервые)' % out)

    def _save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Сохранить базу', self.archive.path, 'Res (*.res)')
        if path:
            self._save(path)

    def closeEvent(self, e):
        if self.dirty:
            box = QMessageBox.question(
                self, 'Не сохранено', 'Есть несохранённые изменения базы. Сохранить перед закрытием?',
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if box == QMessageBox.Cancel:
                e.ignore()
                return
            if box == QMessageBox.Save:
                self._save(None)
                if self.dirty:        # save failed
                    e.ignore()
                    return
            else:
                self._timer.stop()    # explicitly discarded: drop the autosave too
                safesave.clear_autosave(self.archive.path)
        super().closeEvent(e)
