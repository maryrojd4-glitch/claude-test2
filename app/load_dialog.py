"""Zone load report + thinning (step 23)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDoubleSpinBox, QHBoxLayout, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

import zone_load_report as ZR


class LoadDialog(QDialog):
    """Table of model templates by cost. Select rows, choose how many % to
    keep, press the button: an even share is removed from the open zone.
    Nothing is saved here -- use the normal save button afterwards."""

    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.viewport = viewport
        self.setWindowTitle('Нагрузка зоны')
        self.resize(820, 560)
        lay = QVBoxLayout(self)
        self.head = QLabel('')
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['Модель', 'Штук', 'Частей на штуку', 'Частей всего', 'Треугольников всего', 'Тип (юниты не удаляются)'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel('Оставить, % от выбранных моделей:'))
        self.keep = QDoubleSpinBox()
        self.keep.setRange(0, 100)
        self.keep.setValue(50)
        row.addWidget(self.keep)
        btn = QPushButton('Прорядить выбранные')
        btn.clicked.connect(self._thin)
        row.addWidget(btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.note = QLabel('Удаляются только обычные объекты (не юниты, не рычаги и факелы), '
                           'равномерно по карте. Потом нажми обычное «Сохранить»; рядом останется .bak. '
                           'Прирост скорости в самой игре не проверен.')
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.refresh()

    def refresh(self):
        doc = self.viewport.mob_doc
        if doc is None:
            self.head.setText('Сначала открой зону (.mob).')
            return
        rep = ZR.analyze(doc, self.viewport._figures_res_path)
        self.head.setText(ZR.summarize(rep))
        self.table.setRowCount(len(rep['rows']))
        for i, r in enumerate(rep['rows']):
            vals = [r['template'], r['count'], '%.1f' % r['parts_each'], r['parts'], r['tris'], 'юнит' if r['kind'] == 'unit' else 'объект']
            for j, v in enumerate(vals):
                it = QTableWidgetItem()
                if isinstance(v, int):
                    it.setData(Qt.DisplayRole, v)
                else:
                    it.setText(str(v))
                self.table.setItem(i, j, it)

    def _thin(self):
        doc = self.viewport.mob_doc
        if doc is None:
            return
        names = {self.table.item(i.row(), 0).text() for i in self.table.selectionModel().selectedRows()}
        if not names:
            self.note.setText('Выбери в таблице одну или несколько моделей.')
            return
        victims = ZR.pick_to_remove(doc, names, self.keep.value())
        n = self.viewport.remove_objects(victims)
        self.note.setText('Удалено объектов: %d. Не забудь сохранить зону.' % n)
        self.refresh()
