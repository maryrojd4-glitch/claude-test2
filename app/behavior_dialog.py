"""Dialog "Поведение существа": general settings, equipment, 5 AI logic slots
with patrol points. Works on a mob_scene.SceneObject of kind 'unit'."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

import unit_behavior as U


class _SlotTab(QWidget):
    def __init__(self, data, viewport):
        super().__init__()
        self.viewport = viewport
        self.points = list(data['points'])
        form = QFormLayout(self)
        self.used = QCheckBox('слот используется'); self.used.setChecked(bool(data['used']))
        form.addRow(self.used)
        self.model = QComboBox()
        for k, n in U.MODEL_NAMES.items():
            self.model.addItem('%d — %s' % (k, n), k)
        self.model.setCurrentIndex(self.model.findData(data['model']))
        form.addRow('Поведение:', self.model)
        self.aggr = QComboBox()
        for k, n in U.AGGR_NAMES.items():
            self.aggr.addItem('%d — %s' % (k, n), k)
        self.aggr.setCurrentIndex(self.aggr.findData(data['aggr']))
        form.addRow('Агрессивность:', self.aggr)
        self.alarm = QComboBox()
        for k, n in U.ALARM_NAMES.items():
            self.alarm.addItem('%d — %s' % (k, n), k)
        self.alarm.setCurrentIndex(self.alarm.findData(data['alarm_cond']))
        form.addRow('Тревога при:', self.alarm)
        self.cyclic = QCheckBox('патруль по кругу (иначе туда-обратно)'); self.cyclic.setChecked(bool(data['cyclic']))
        form.addRow(self.cyclic)
        self.active = QCheckBox('всегда активен (иначе — только рядом с игроком)'); self.active.setChecked(bool(data['active']))
        form.addRow(self.active)
        self.radius = self._dspin(data['radius']); form.addRow('Радиус охраны:', self.radius)
        self.wait = self._dspin(data['wait'], lo=-1.0); form.addRow('Ожидание на точке (тики, 15 = 1 с; -1 = нет):', self.wait)
        self.help = self._dspin(data['help']); form.addRow('Радиус вызова помощи:', self.help)
        self.nalarm = QSpinBox(); self.nalarm.setRange(0, 255); self.nalarm.setValue(int(data['nalarm']))
        form.addRow('Номер тревоги:', self.nalarm)
        self.point = QLineEdit('%g %g %g' % tuple(data['point']))
        form.addRow('Центр охраны x y z:', self.point)
        self.list = QListWidget()
        form.addRow('Точки патруля:', self.list)
        row = QHBoxLayout()
        for text, fn in (('Добавить точку (где камера)', self._add), ('Удалить выбранную', self._del),
                         ('Очистить', self._clear)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        form.addRow(row)
        self._refill()

    @staticmethod
    def _dspin(v, lo=0.0):
        s = QDoubleSpinBox(); s.setRange(lo, 100000.0); s.setDecimals(2); s.setValue(float(v)); return s

    def _refill(self):
        self.list.clear()
        for i, p in enumerate(self.points):
            self.list.addItem('%d: %.1f  %.1f  (высота %.1f)' % ((i + 1,) + tuple(p)))

    def _add(self):
        x, h, y = self.viewport.target
        t = self.viewport.terrain
        z = t.height_at_world(x, y) if t is not None else h
        self.points.append((x, y, z)); self._refill()

    def _del(self):
        r = self.list.currentRow()
        if r >= 0:
            del self.points[r]; self._refill()

    def _clear(self):
        self.points = []; self._refill()

    def values(self):
        pt = [float(v) for v in self.point.text().replace(',', ' ').split()]
        if len(pt) != 3:
            raise ValueError('центр охраны: три числа x y z')
        return dict(used=int(self.used.isChecked()), model=self.model.currentData(),
                    aggr=self.aggr.currentData(), alarm_cond=self.alarm.currentData(),
                    cyclic=int(self.cyclic.isChecked()), active=int(self.active.isChecked()),
                    radius=self.radius.value(), wait=self.wait.value(), help=self.help.value(),
                    nalarm=self.nalarm.value(), point=tuple(pt), points=list(self.points))


class BehaviorDialog(QDialog):
    def __init__(self, unit_obj, viewport, parent=None):
        super().__init__(parent)
        self.unit = unit_obj.field
        self.setWindowTitle('Поведение: %s' % (unit_obj.name or unit_obj.template))
        info = U.read_unit(self.unit)
        lay = QVBoxLayout(self)
        tabs = QTabWidget(); lay.addWidget(tabs)

        gen = QWidget(); gf = QFormLayout(gen)
        self.player = QSpinBox(); self.player.setRange(0, 255); self.player.setValue(int(info['player']))
        gf.addRow('Группа дипломатии (игрок):', self.player)
        self.in_script = QCheckBox('используется в скриптах'); self.in_script.setChecked(bool(info['in_script']))
        gf.addRow(self.in_script)
        self.comments = QLineEdit(info['comments']); gf.addRow('Комментарий:', self.comments)
        self.quest_info = QLineEdit(info['quest_info']); gf.addRow('Квестовая информация:', self.quest_info)
        tabs.addTab(gen, 'Общее')

        eq = QWidget(); ef = QFormLayout(eq)
        self.equip = {}
        for name, label in U.EQUIPMENT_FIELDS:
            e = QPlainTextEdit('\n'.join(info['equipment'][name])); e.setFixedHeight(80)
            self.equip[name] = e; ef.addRow(QLabel(label + ' — по одному в строке:'), e)
        tabs.addTab(eq, 'Снаряжение')

        self.slot_tabs = []
        for i, sd in enumerate(info['slots']):
            t = _SlotTab(sd, viewport); self.slot_tabs.append(t); tabs.addTab(t, 'Логика %d' % (i + 1))

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(560, 640)

    def _ok(self):
        try:
            slot_vals = [t.values() for t in self.slot_tabs]
            U.write_unit(self.unit, player=self.player.value(), in_script=self.in_script.isChecked(),
                         comments=self.comments.text(), quest_info=self.quest_info.text(),
                         equipment={n: e.toPlainText().split('\n') for n, e in self.equip.items()})
            for slot, vals in zip(U.slots(self.unit), slot_vals):
                U.write_slot(slot, **vals)
        except (ValueError, UnicodeEncodeError) as ex:
            QMessageBox.warning(self, 'Не принято', str(ex))
            return
        self.accept()
