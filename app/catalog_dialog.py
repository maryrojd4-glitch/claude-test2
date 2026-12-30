"""Кнопка «Зоны: подземелье и глобус»: тип неба (подземелье), погода, фигура и позиция зоны на глобальной карте."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

import briefing_zone
import new_object
import new_quest
import zone_catalog as C
import zone_gen
import zone_world


class CatalogDialog(QDialog):
    def __init__(self, mob_path=None, parent=None, texts_path=None):
        super().__init__(parent)
        self.setModal(False)
        self.setWindowTitle('Зоны: подземелье и положение на глобусе')
        self.resize(900, 640)
        self.texts = Path(texts_path) if texts_path else Path(mob_path).parent.parent / 'Res' / 'texts.res'
        lay = QVBoxLayout(self)
        if not self.texts.is_file():
            lay.addWidget(QLabel('Не нашла Res/texts.res рядом с Maps.')); return
        self.text = briefing_zone._text_of(str(self.texts), 'map.txt')
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(['Зона', 'Остров', 'Тип', 'Небо', 'Погода', 'Фигура на глобусе',
                                              'Позиция x y z'])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.currentCellChanged.connect(lambda *_: self._select())
        lay.addWidget(self.table, 3)
        form = QFormLayout()
        self.cave = QCheckBox('Подземелье (небо cave, без погоды)')
        form.addRow(self.cave)
        self.weather = QComboBox(); self.weather.addItems(C.WEATHERS)
        form.addRow('Погода в зоне:', self.weather)
        self.figure = QComboBox(); self.figure.setEditable(True)
        form.addRow('Фигура на глобусе:', self.figure)
        row = QHBoxLayout()
        self.pos = []
        for _n in range(3):
            sb = QDoubleSpinBox(); sb.setRange(-100, 100); sb.setDecimals(3); sb.setSingleStep(0.01)
            self.pos.append(sb); row.addWidget(sb)
        form.addRow('Позиция x, y, z на глобусе:', row)
        self.copy = QComboBox()
        self.copy.currentIndexChanged.connect(self._copy_pos)
        form.addRow('Поставить рядом с зоной (взять позицию):', self.copy)
        lay.addLayout(form)
        save = QPushButton('Записать выбранную зону в map.txt (texts.res)'); save.clicked.connect(self._save)
        lay.addWidget(save)
        link = QPushButton('Подключить свою зону к карте из описания (zones/*.json)…')
        link.clicked.connect(self._connect_zone)
        lay.addWidget(link)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel(
            'Подземелья оригинала — 9 зон (gz5g, gz10g, gz14k, gz16h, gz20g и брифинги bz7g, bz11k, bz14h, bz18h): '
            'у всех «#sky cave» и «#weather none». Тег неба и погоды — единственное отличие в каталоге; стены, '
            'темнота и факелы — это содержимое самой карты. Смена дня и ночи в пещере, вероятно, отключается именно '
            'небом cave, но это не проверено. Фигура и позиция — для одиночной игры: где зона нарисована на глобусе '
            '(значения берут у соседней зоны; выбор точки кликом по глобусу пока не сделан — формат фигур глобуса '
            'ingm1gipatNN отличается от FIG8). Работайте на КОПИИ игры; рядом создаётся .bak.')
        note.setWordWrap(True); lay.addWidget(note)
        self._fill()
        cur = None
        if mob_path:
            cur = new_quest.zone_name_for(self.texts, Path(mob_path).stem)
        if cur:
            for r in range(self.table.rowCount()):
                if self.table.item(r, 0).text() == cur:
                    self.table.setCurrentCell(r, 0)
                    break

    def _fill(self):
        info = C.all_zone_info(self.text)
        self.table.setRowCount(len(info))
        figs, self.zone_pos = set(), {}
        for r, row in enumerate(info):
            for c, v in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(v))
            if row[5]:
                figs.add(row[5])
            if row[6]:
                self.zone_pos[row[0]] = row[6]
        self.table.resizeColumnsToContents()
        cur = self.figure.currentText()
        self.figure.clear(); self.figure.addItems([''] + sorted(figs)); self.figure.setCurrentText(cur)
        self.copy.blockSignals(True)
        self.copy.clear(); self.copy.addItem('—', None)
        for z, p in self.zone_pos.items():
            self.copy.addItem('%s  (%s)' % (z, p), p)
        self.copy.blockSignals(False)

    def zone(self):
        r = self.table.currentRow()
        return None if r < 0 else self.table.item(r, 0).text()

    def _select(self):
        z = self.zone()
        if not z:
            return
        p = C.get_props(self.text, z)
        self.cave.setChecked((p.get('sky') or ['normal'])[0] == 'cave')
        self.weather.setCurrentText((p.get('weather') or ['rain'])[0])
        self.figure.setCurrentText((p.get('figure') or [''])[0])
        vals = (p.get('position') or ['0 0 0'])[0].split()
        for sb, v in zip(self.pos, vals):
            try:
                sb.setValue(float(v))
            except ValueError:
                sb.setValue(0.0)

    def _copy_pos(self):
        p = self.copy.currentData()
        if p:
            for sb, v in zip(self.pos, p.split()):
                sb.setValue(float(v))

    def _connect_zone(self):
        path, _f = QFileDialog.getOpenFileName(self, 'Описание зоны', '', 'Описание зоны (*.json)')
        if not path:
            return
        try:
            done = zone_world.connect(str(self.texts.parent.parent), zone_gen.load_spec(path), str(Path(path).parent))
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.text = briefing_zone._text_of(str(self.texts), 'map.txt')
        self._fill()
        self.status.setText('Записано: ' + '; '.join(done))

    def _save(self):
        z = self.zone()
        if not z:
            return
        try:
            t = self.text
            if self.cave.isChecked():
                t = C.set_prop(t, z, '#sky', ['cave'])
                t = C.set_prop(t, z, '#weather', ['none'])
            else:
                t = C.set_prop(t, z, '#sky', None)
                t = C.set_prop(t, z, '#weather', None if self.weather.currentText() == 'rain'
                               else [self.weather.currentText()])
            t = C.set_globe(t, z, self.figure.currentText().strip(), [sb.value() for sb in self.pos])
            new_object._rewrite_res(str(self.texts), str(self.texts), {'map.txt': t.encode('cp1251')})
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.text = t
        r = self.table.currentRow()
        self._fill()
        self.table.setCurrentCell(r, 0)
        self.status.setText('Записано: зона %s.' % z)
