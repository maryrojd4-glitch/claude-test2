"""Constructor for the zone script (tab 5 of the quest editor); see mq_zone."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QSpinBox,
                               QVBoxLayout, QWidget)

import mq_zone as Z


def _rect_row(vals):
    row, spins = QHBoxLayout(), []
    for v in vals:
        s = QSpinBox(); s.setRange(0, 100000); s.setValue(v); spins.append(s); row.addWidget(s)
    w = QWidget(); w.setLayout(row); row.setContentsMargins(0, 0, 0, 0)
    return w, spins


class ZoneDialog(QDialog):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Конструктор скрипта зоны')
        self.z = Z.ZoneScript(text)
        z = self.z
        lay = QVBoxLayout(self)
        f = QFormLayout(); lay.addLayout(f)
        self.title = QLineEdit(z.title or ''); f.addRow('Название зоны (можно пустое):', self.title)
        q, b, mode = z.zone_line()
        self.mode = mode
        self.quest = QLineEdit(q); f.addRow('Квест:', self.quest)
        self.biome = QComboBox(); self.biome.setEditable(True); self.biome.addItems(Z.BIOMES); self.biome.setEditText(b)
        f.addRow('Местность:', self.biome)
        self.res = QLineEdit(z.res().split()[0]); f.addRow('Карта (имя .mpr / .mob):', self.res)
        nx, ny = z.maps()
        self.nx = QSpinBox(); self.nx.setRange(1, 64); self.nx.setValue(nx)
        self.ny = QSpinBox(); self.ny.setRange(1, 64); self.ny.setValue(ny)
        f.addRow('Размер карты, секторов по X:', self.nx); f.addRow('… по Y:', self.ny)
        self.pics = QLineEdit(z.pictures()); f.addRow('Картинки карты (имена текстур):', self.pics)
        w, s = z.weather()
        self.weather = QComboBox(); self.weather.setEditable(True)
        self.weather.addItem('')
        self.weather.addItems(Z.WEATHERS); self.weather.setEditText(w or '')
        f.addRow('Погода (пусто — без погоды):', self.weather)
        self.sky = QComboBox(); self.sky.setEditable(True); self.sky.addItems(Z.SKIES); self.sky.setEditText(s or 'normal')
        f.addRow('Небо:', self.sky)
        self.etitle = QLineEdit(z.exit_title); f.addRow('Название выхода:', self.etitle)
        en, et = z.exit()
        self.en = QSpinBox(); self.en.setRange(0, 99); self.en.setValue(en); f.addRow('Номер выхода:', self.en)
        self.target = QLineEdit(et); f.addRow('Куда ведёт (зона и число, напр. bz1mpg 1):', self.target)
        dw, self.dep = _rect_row(z.rect('#deploy')); f.addRow('Область высадки x1 y1 x2 y2:', dw)
        rm = z.rect('#remove')
        self.has_rm = QCheckBox('есть область «убрать» (#remove)'); self.has_rm.setChecked(rm is not None); f.addRow(self.has_rm)
        rw, self.rem = _rect_row(rm or (0, 0, 0, 0)); f.addRow('Область «убрать» x1 y1 x2 y2:', rw)
        self.view = QDoubleSpinBox(); self.view.setRange(0, 100000); self.view.setDecimals(3)
        self.view.setValue(z.view()); f.addRow('Дальность обзора (#view):', self.view)
        lay.addWidget(QLabel('Координаты областей — в мировых единицах карты (сектор = 32). '
                             'Меняется только то, что ты правишь; остальной текст сохраняется как был.'))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject); lay.addWidget(bb)
        self.resize(560, 700)

    def _ok(self):
        z = self.z
        try:
            quest, biome, res = self.quest.text().strip(), self.biome.currentText().strip(), self.res.text().strip()
            if not quest or not biome or not res or ' ' in quest + biome + res:
                raise ValueError('квест, местность и имя карты — одно слово без пробелов')
            if len(self.target.text().split()) != 2:
                raise ValueError('«Куда ведёт»: зона и число, например bz1mpg 1')
            dep = [s.value() for s in self.dep]
            rem = [s.value() for s in self.rem]
            for name, r in (('высадки', dep), ('«убрать»', rem if self.has_rm.isChecked() else None)):
                if r and (r[0] > r[2] or r[1] > r[3]):
                    raise ValueError('область %s: x1 ≤ x2 и y1 ≤ y2' % name)
            z.set_title(self.title.text().strip())
            z.set_zone(quest, biome, self.mode)
            z.set_res(res); z.set_maps(self.nx.value(), self.ny.value()); z.set_pictures(self.pics.text())
            z.set_weather(self.weather.currentText().strip(), self.sky.currentText().strip() or 'normal')
            z.set_exit_title(self.etitle.text().strip() or 'Exit')
            z.set_exit(self.en.value(), self.target.text().strip())
            z.set_rect('#deploy', dep)
            z.set_rect('#remove', rem if self.has_rm.isChecked() else None)
            z.set_view(self.view.value())
        except ValueError as ex:
            QMessageBox.warning(self, 'Не принято', str(ex)); return
        self.accept()

    def result_text(self):
        return self.z.text()
