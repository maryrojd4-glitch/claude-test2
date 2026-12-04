"""Кнопки «Сделать вход» / «Сделать выход»: области (прямоугольники) выбираются двумя кликами по карте."""
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QVBoxLayout)

import briefing_zone
import new_object
import new_quest
import zone_exits


class ExitDialog(QDialog):
    def __init__(self, viewport, mode, parent=None):
        super().__init__(parent)
        self.vp = viewport
        self.mode = mode                              # 'entrance' | 'exit'
        self.setModal(False)
        self.setWindowTitle('Сделать вход' if mode == 'entrance' else 'Сделать выход')
        self.mob = Path(viewport.mob_doc.path)
        self.texts = self.mob.parent.parent / 'Res' / 'texts.res'
        self.zone = new_quest.zone_name_for(self.texts, self.mob.stem) if self.texts.is_file() else None
        self.text = briefing_zone._text_of(str(self.texts), 'map.txt') if self.zone else None
        self.rects = {}
        lay = QVBoxLayout(self)
        if not self.zone or self.text is None:
            lay.addWidget(QLabel('Не нашла эту зону в map.txt (Res/texts.res рядом с Maps).'))
            return
        form = QFormLayout()
        form.addRow('Зона:', QLabel(self.zone))
        self.to = QComboBox()
        if mode == 'entrance':
            self.to.addItem('none (односторонний вход, как старт игры)', 'none')
        for z in zone_exits.zones_in(self.text):
            if z != self.zone:
                self.to.addItem(z, z)
        self.to.currentIndexChanged.connect(self._fill_exits)
        form.addRow('Откуда пришли (вход)' if mode == 'entrance' else 'Куда ведёт (зона):', self.to)
        self.to_exit = QComboBox(); self.to_exit.setEditable(True)
        form.addRow('Номер выхода в той зоне:', self.to_exit)
        self.title = QLineEdit(); form.addRow('Подпись (комментарий в map.txt):', self.title)
        self.view = QSpinBox(); self.view.setRange(-1, 359); self.view.setValue(-1)
        self.view.setSpecialValueText('не задавать')
        form.addRow('Куда смотрит отряд при появлении (угол):', self.view)
        lay.addLayout(form)
        self.deploy_btn = QPushButton('Область появления отряда (deploy): два клика по карте')
        self.deploy_btn.clicked.connect(lambda: self._pick('deploy'))
        lay.addWidget(self.deploy_btn)
        if mode == 'exit':
            self.remove_btn = QPushButton('Область выхода (remove): два клика по карте')
            self.remove_btn.clicked.connect(lambda: self._pick('remove'))
            lay.addWidget(self.remove_btn)
        self.rect_lbl = QLabel('области не выбраны'); lay.addWidget(self.rect_lbl)
        save = QPushButton('Записать в map.txt (texts.res)'); save.clicked.connect(self._save); lay.addWidget(save)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel('Правило игры: выход N ведёт в «зона k» — на область появления выхода k той зоны. '
                      'У той зоны этот выход должен существовать (иначе сначала сделайте там вход). '
                      'Работайте на КОПИИ игры; рядом создаётся .bak. В игре не проверялось.')
        note.setWordWrap(True); lay.addWidget(note)
        self._fill_exits()
        self._overlay()

    def _fill_exits(self):
        self.to_exit.clear()
        z = self.to.currentData()
        if z and z != 'none':
            for e in zone_exits.list_exits(self.text, z):
                tag = 'есть deploy' if e['deploy'] else 'нет deploy'
                self.to_exit.addItem('%d  (%s, ведёт в %s)' % (e['no'], tag, e['to']), e['no'])
        if self.to_exit.count() == 0:
            self.to_exit.addItem('0', 0)

    def _exit_no(self):
        d = self.to_exit.currentData()
        if d is not None and self.to_exit.currentText().startswith(str(d)):
            return int(d)
        return int(self.to_exit.currentText().split()[0])

    def _overlay(self):
        rects = [(l, k, *r) for l, k, *r in briefing_zone.parse_exits(self.text, self.zone)]
        for k, r in self.rects.items():
            rects.append(('новый', k, *r))
        self.vp.set_zone_exits(rects)

    def _pick(self, kind):
        if self.vp.terrain is None:
            self.status.setText('Сначала откройте зону (.mpr).'); return
        self.status.setText('Кликните первый угол области «%s»…' % kind)
        self.hide()
        pts = []

        def got(x, y):
            pts.append((x, y))
            if len(pts) == 1:
                self.vp.pick_callback = got
                self.vp.statusChanged.emit('Теперь второй угол области «%s»' % kind)
                return
            (x1, y1), (x2, y2) = pts
            self.rects[kind] = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            self.rect_lbl.setText('; '.join('%s: %.1f %.1f – %.1f %.1f' % (k, *r) for k, r in self.rects.items()))
            self._overlay()
            self.show(); self.raise_()
            self.status.setText('Область «%s» выбрана.' % kind)
        self.vp.pick_callback = got

    def _save(self):
        deploy, remove = self.rects.get('deploy'), self.rects.get('remove')
        if self.mode == 'entrance' and not deploy:
            self.status.setText('Выберите область появления (deploy).'); return
        if self.mode == 'exit' and not remove:
            self.status.setText('Выберите область выхода (remove).'); return
        try:
            to = self.to.currentData()
            text, no = zone_exits.add_exit(
                self.text, self.zone, to, self._exit_no() if to != 'none' else 0, deploy, remove,
                self.title.text().strip() or None, self.view.value() if self.view.value() >= 0 else None)
            new_object._rewrite_res(str(self.texts), str(self.texts), {'map.txt': text.encode('cp1251')})
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.text = text
        self.rects = {}
        self.rect_lbl.setText('области не выбраны')
        self._overlay()
        self.status.setText('Записано: выход № %d зоны %s.' % (no, self.zone))
