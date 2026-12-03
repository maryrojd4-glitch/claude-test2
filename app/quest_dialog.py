"""Вкладка «Квест»: простейший квест «дойти до места» — текст, опыт, место выбирается кликом по карте.
Три отдельных кнопки записи (скрипт .mob / текст и метка texts.res / опыт database.res), каждая безопасна и с .bak."""
import os
from pathlib import Path

from PySide6.QtWidgets import (QDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

import new_quest


class QuestDialog(QDialog):
    def __init__(self, viewport, parent=None, on_mob_changed=None):
        super().__init__(parent)
        self.vp = viewport
        self.on_mob_changed = on_mob_changed
        self.spot = None
        self.setWindowTitle('Квест: дойти до места')
        self.setModal(False)
        doc = viewport.mob_doc
        self.mob = Path(doc.path) if doc is not None else None
        self.res_dir = self.mob.parent.parent / 'Res' if self.mob else None
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.qid = QLineEdit('q99g'); form.addRow('Имя квеста (латиница, как q99g):', self.qid)
        self.zone = QLineEdit()
        if self.mob and self.res_dir and (self.res_dir / 'texts.res').is_file():
            try:
                self.zone.setText(new_quest.zone_name_for(self.res_dir / 'texts.res', self.mob.stem) or '')
            except Exception:
                pass
        form.addRow('Зона в map.txt (напр. gz1g):', self.zone)
        self.title = QLineEdit('Зайти в дом'); form.addRow('Название:', self.title)
        self.desc = QPlainTextEdit('Недалеко от развалин стоит охотничий дом. Стоит заглянуть внутрь.')
        self.desc.setFixedHeight(60); form.addRow('Описание:', self.desc)
        self.otitle = QLineEdit('Войти в дом'); form.addRow('Цель — название:', self.otitle)
        self.odesc = QPlainTextEdit('Дом стоит к востоку от развалин. Откройте дверь и войдите внутрь.')
        self.odesc.setFixedHeight(60); form.addRow('Цель — описание:', self.odesc)
        self.exp = QSpinBox(); self.exp.setRange(0, 100000); self.exp.setValue(100); form.addRow('Опыт:', self.exp)
        self.radius = QDoubleSpinBox(); self.radius.setRange(0.5, 50); self.radius.setValue(2.5)
        form.addRow('Радиус «дошла» (м):', self.radius)
        self.delay = QSpinBox(); self.delay.setRange(0, 2000); self.delay.setValue(60)
        form.addRow('Задержка выдачи после старта (тики):', self.delay)
        lay.addLayout(form)
        row = QHBoxLayout()
        self.pick_btn = QPushButton('Выбрать место кликом по карте')
        self.pick_btn.clicked.connect(self._pick)
        self.spot_lbl = QLabel('место не выбрано')
        row.addWidget(self.pick_btn); row.addWidget(self.spot_lbl)
        lay.addLayout(row)
        for text, fn in (('1. Записать скрипт в .mob (нужно сначала сохранить .mob)', self._save_script),
                         ('2. Записать текст квеста и розовую метку (texts.res)', self._save_texts),
                         ('3. Записать строку квеста и опыт (database.res)', self._save_db)):
            b = QPushButton(text); b.clicked.connect(fn); lay.addWidget(b)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        note = QLabel('Работайте на КОПИИ игры. При первой записи рядом создаётся .bak. Все три шага нужны; '
                      'порядок любой. Работа в игре не проверялась — проверяйте.')
        note.setWordWrap(True)
        lay.addWidget(note)

    # ------------------------------------------------------------------ helpers
    def _say(self, msg):
        self.status.setText(msg)

    def _pick(self):
        if self.vp.terrain is None:
            self._say('Сначала откройте зону (.mpr).')
            return
        self._say('Кликните по земле на карте…')
        self.hide()

        def got(x, y):
            self.spot = (round(x, 1), round(y, 1))
            self.spot_lbl.setText('место: x=%.1f y=%.1f' % self.spot)
            self.show(); self.raise_()
            self._say('Место выбрано.')
        self.vp.pick_callback = got

    def _check(self, need_spot=True, need_res=False):
        if self.mob is None:
            self._say('Сначала откройте .mob зоны.'); return False
        if not new_quest.re.match(r'^[a-z][a-z0-9_]{0,15}$', self.qid.text().strip()):
            self._say('Имя квеста: латиница/цифры, до 16 знаков, начинается с буквы.'); return False
        if need_spot and self.spot is None:
            self._say('Выберите место на карте.'); return False
        if need_res and not (self.res_dir / 'texts.res').is_file():
            self._say('Не найдена папка Res рядом с Maps.'); return False
        return True

    # ------------------------------------------------------------------ the three saves
    def _save_script(self):
        if not self._check() or not self.zone.text().strip():
            if self.mob is not None and not self.zone.text().strip():
                self._say('Укажите зону из map.txt.')
            return
        if self.vp.mob_is_dirty():
            self._say('В .mob есть несохранённые правки: сначала «Сохранить .mob», потом этот шаг.'); return
        qid = self.qid.text().strip()
        try:
            if new_quest.script_has_quest(str(self.mob), qid):
                self._say('В скрипте уже есть квест «%s».' % qid); return
            new_quest.add_script_chain(str(self.mob), str(self.mob), new_quest.simple_chains(
                qid, self.zone.text().strip(), self.spot, self.radius.value(), self.delay.value()))
        except Exception as ex:
            self._say('Ошибка: %s' % ex); return
        self._say('Скрипт записан в %s (копия — .bak). .mob перечитан.' % self.mob.name)
        if self.on_mob_changed:
            self.on_mob_changed(str(self.mob))

    def _save_texts(self):
        if not self._check(need_res=True):
            return
        qid = self.qid.text().strip()
        text = new_quest.quest_text(self.title.text().strip(), self.desc.toPlainText().strip(),
                                    [(self.otitle.text().strip(), self.odesc.toPlainText().strip())])
        block = new_quest.map_block(qid, (-2.60, -0.25, 0.235), self.spot)
        tx = str(self.res_dir / 'texts.res')
        try:
            new_quest.add_texts(tx, tx, qid, text, block)
        except Exception as ex:
            self._say('Ошибка: %s' % ex); return
        self._say('texts.res: текст квеста и метка на (%.1f, %.1f) записаны.' % self.spot)

    def _save_db(self):
        if not self._check(need_spot=False, need_res=True):
            return
        db = self.res_dir / 'database.res'
        if not db.is_file():
            self._say('Нет database.res.'); return
        try:
            new_quest.add_quest_row(str(db), str(db), self.qid.text().strip(), self.exp.value(), 1,
                                    self.title.text().strip())
        except Exception as ex:
            self._say('Ошибка: %s' % ex); return
        self._say('database.res: строка квеста (опыт %d) записана.' % self.exp.value())
