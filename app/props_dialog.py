"""Dialog "Свойства объекта": levers, torches, magic traps, and the common fields of
decorations / units. Works on a mob_scene.SceneObject."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
                               QSpinBox, QVBoxLayout)

import object_props as O


def _numbers(text, per_line):
    out = []
    for ln in text.strip().splitlines():
        v = [float(x) for x in ln.replace(',', ' ').split()]
        if not v:
            continue
        if len(v) != per_line:
            raise ValueError('в каждой строке нужно %d числа' % per_line)
        out.append(tuple(v))
    return out


class PropsDialog(QDialog):
    def __init__(self, scene_obj, parent=None):
        super().__init__(parent)
        self.obj = scene_obj
        self.kind = scene_obj.kind
        self.rec = scene_obj.field
        d = O.read(self.rec, self.kind)
        self.setWindowTitle('Свойства: %s' % (scene_obj.name or scene_obj.template))
        lay = QVBoxLayout(self)
        form = QFormLayout()
        lay.addLayout(form)
        self.name = QLineEdit(d['name'])
        self.name.setToolTip('Скрипты ссылаются на объекты по имени: переименование может их сломать.')
        form.addRow('Имя (на него ссылаются скрипты!):', self.name)
        self.player = QSpinBox(); self.player.setRange(0, 255); self.player.setValue(int(d['player']))
        form.addRow('Группа (игрок):', self.player)
        self.in_script = QCheckBox('используется в скриптах'); self.in_script.setChecked(bool(d['in_script']))
        form.addRow(self.in_script)
        self.comments = QLineEdit(d['comments']); form.addRow('Комментарий:', self.comments)
        self.quest_info = QLineEdit(d['quest_info']); form.addRow('Квестовая информация:', self.quest_info)

        if self.kind == 'lever':
            self.total = QSpinBox(); self.total.setRange(1, 255); self.total.setValue(int(d['total_state']))
            self.cur = QSpinBox(); self.cur.setRange(0, 254); self.cur.setValue(int(d['cur_state']))
            self.cycled = QCheckBox('циклический (после последнего состояния — снова первое)')
            self.cycled.setChecked(bool(d['cycled']))
            self.door = QCheckBox('это дверь'); self.door.setChecked(bool(d['door']))
            self.graph = QCheckBox('пересчитывать проходимость (AI-граф) при переключении')
            self.graph.setChecked(bool(d['recalc_graph']))
            form.addRow('Число состояний:', self.total); form.addRow('Текущее состояние:', self.cur)
            for w in (self.cycled, self.door, self.graph):
                form.addRow(w)
        elif self.kind == 'torch':
            self.strength = QDoubleSpinBox(); self.strength.setRange(-100, 100); self.strength.setDecimals(2)
            self.strength.setValue(float(d['strength']))
            form.addRow('Сила света (минус = тьма):', self.strength)
            self.link = QLineEdit('%g %g %g' % tuple(d['link']))
            form.addRow('Смещение источника x y z:', self.link)
            self.sound = QLineEdit(d['sound']); form.addRow('Звук (пусто — без звука):', self.sound)
        elif self.kind == 'trap':
            self.spell = QLineEdit(d['spell']); form.addRow('Заклинание, напр. lightning{e2;e2}:', self.spell)
            self.interval = QSpinBox(); self.interval.setRange(1, 100000); self.interval.setValue(int(d['interval']))
            form.addRow('Интервал (тики, 15 = 1 с):', self.interval)
            self.once = QCheckBox('сработать один раз'); self.once.setChecked(bool(d['once']))
            form.addRow(self.once)
            self.diplo = QSpinBox(); self.diplo.setRange(-1, 255)
            self.diplo.setValue(-1 if d['diplomacy'] == O.NO_GROUP else int(d['diplomacy']))
            form.addRow('Бьёт группу (-1 = всех):', self.diplo)
            self.areas = QPlainTextEdit('\n'.join('%g %g %g' % a for a in d['areas']))
            self.areas.setFixedHeight(80)
            form.addRow(QLabel('Зоны поражения: x y радиус — по строке:'), self.areas)
            self.targets = QPlainTextEdit('\n'.join('%g %g' % t for t in d['targets']))
            self.targets.setFixedHeight(60)
            form.addRow(QLabel('Цели: x y — по строке:'), self.targets)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _ok(self):
        v = dict(name=self.name.text().strip(), player=self.player.value(),
                 in_script=int(self.in_script.isChecked()), comments=self.comments.text(),
                 quest_info=self.quest_info.text())
        try:
            if self.kind == 'lever':
                v.update(total_state=self.total.value(), cur_state=self.cur.value(),
                         cycled=int(self.cycled.isChecked()), door=int(self.door.isChecked()),
                         recalc_graph=int(self.graph.isChecked()))
            elif self.kind == 'torch':
                link = [float(x) for x in self.link.text().replace(',', ' ').split()]
                if len(link) != 3:
                    raise ValueError('смещение: три числа')
                v.update(strength=self.strength.value(), link=tuple(link), sound=self.sound.text().strip())
            elif self.kind == 'trap':
                dp = self.diplo.value()
                v.update(spell=self.spell.text().strip(), interval=self.interval.value(),
                         once=int(self.once.isChecked()), diplomacy=O.NO_GROUP if dp < 0 else dp,
                         areas=_numbers(self.areas.toPlainText(), 3),
                         targets=_numbers(self.targets.toPlainText(), 2))
            O.write(self.rec, self.kind, **v)
        except (ValueError, UnicodeEncodeError) as ex:
            QMessageBox.warning(self, 'Не принято', str(ex))
            return
        self.accept()
