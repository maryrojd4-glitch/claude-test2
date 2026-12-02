"""
Editor window for quest/mission scripts (Maps/*.mq): three briefing dialogues,
the quest text with objectives, and the zone script. Text can be freely made
longer or shorter (mq_file rebuilds the layout). Autosave + .bak, same
safety scheme as the other editors.
"""
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

import mq_file
import reg_file
import safesave

ARRAY_SEP = ' | '
SECTION_LABELS = {'briefing receive': 'при получении', 'briefing reject': 'при отказе',
                  'briefing complete': 'при выполнении', 'quest': 'сам квест'}
KEY_LABELS = {'exp': 'опыт', 'money': 'деньги', 'give items': 'выдать предметы', 'give quests': 'выдать квесты',
              'remove items': 'забрать предметы', 'complete quests': 'засчитать квесты',
              'questplaces': 'места на карте {x;y}', 'name': 'имя (не менять)'}

HELP = {
    0: 'Первая строка — название. Дальше: #show Имя — показать персонажа; #CAMERA n — камера; '
       '#phrase Имя  N — реплика (текст на следующих строках).',
    1: 'Диалог при отказе/провале (тот же формат реплик).',
    2: 'Диалог при выполнении квеста (тот же формат реплик).',
    3: 'Название квеста, описание, затем блоки "#subobj  N": название цели и её описание.',
    4: 'Скрипт зоны: ## имя; #zone; #res (ресурсы); #maps; #exit; #deploy / #remove — '
       'прямоугольники; #view — дальность. Меняй осторожно.',
}


class MqEditorDialog(QDialog):
    def __init__(self, mq_path, parent=None, source_path=None):
        super().__init__(parent)
        self.path = mq_path
        self.setWindowTitle('Квест / брифинг — %s' % os.path.basename(mq_path))
        self.resize(1000, 700)
        self.mq = mq_file.MqFile.open(source_path or mq_path)
        self.dirty = bool(source_path and source_path != mq_path)
        self._loading = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._autosave)

        self.tabs = QTabWidget()
        self.editors = {}
        mono = QFont('Consolas')
        mono.setStyleHint(QFont.Monospace)
        for i in mq_file.TEXT_STRINGS:
            box = QPlainTextEdit()
            box.setFont(mono)
            box.setPlainText(self.mq.get_text(i))
            box.textChanged.connect(self._text_changed)
            self.editors[i] = box
            page = QWidget()
            lay = QVBoxLayout(page)
            hint = QLabel(HELP[i])
            hint.setWordWrap(True)
            lay.addWidget(hint)
            if i in (0, 1, 2, 3, 4):
                btn = QPushButton('Конструктор…')
                btn.clicked.connect(lambda _=False, k=i: self._open_builder(k))
                lay.addWidget(btn)
            lay.addWidget(box, 1)
            self.tabs.addTab(page, mq_file.STRING_NAMES[i])
        self.reg = self.mq.get_reg()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['Раздел', 'Ключ', 'Значение', 'Тип'])
        self.table.horizontalHeader().setStretchLastSection(True)
        self._fill_table()
        self.table.itemChanged.connect(lambda _it: self._text_changed())
        page = QWidget()
        lay = QVBoxLayout(page)
        hint = QLabel('Данные квеста (файл quest.reg внутри .mq): награда опытом и деньгами, выдаваемые предметы и квесты, '
                      'места на карте. Значения правятся в таблице, ключи добавляются и удаляются кнопками; несколько значений — через « | ». '
                      'Формат строки предметов не проверен: в оригинале она всегда пустая.')
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addWidget(self.table, 1)
        brow = QHBoxLayout()
        self.btn_addkey = QPushButton('Добавить ключ…')
        self.btn_delkey = QPushButton('Удалить выбранный ключ')
        self.btn_addkey.clicked.connect(self._add_key)
        self.btn_delkey.clicked.connect(self._del_key)
        brow.addWidget(self.btn_addkey)
        brow.addWidget(self.btn_delkey)
        brow.addStretch(1)
        lay.addLayout(brow)
        self.tabs.addTab(page, mq_file.STRING_NAMES[5])
        self.info = QLabel('Размер не ограничен: файл пересобирается целиком. Кодировка Windows-1251 '
                           '(символы вне неё — например эмодзи — сохранить нельзя).')
        self.info.setWordWrap(True)

        self.btn_save = QPushButton('Сохранить')
        self.btn_save_as = QPushButton('Сохранить как...')
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.btn_save)
        row.addWidget(self.btn_save_as)
        lay = QVBoxLayout(self)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.info)
        lay.addLayout(row)
        self.btn_save.clicked.connect(lambda: self._save(None))
        self.btn_save_as.clicked.connect(self._save_as)
        self._loading = False

    def _fill_table(self):
        self._loading_table = True
        self.table.setRowCount(0)
        for sec in self.reg.sections:
            for k in sec.keys:
                r = self.table.rowCount()
                self.table.insertRow(r)
                val = ARRAY_SEP.join(str(v) for v in k.value) if k.is_array else str(k.value)
                cells = ['%s (%s)' % (sec.name, SECTION_LABELS.get(sec.name, '')),
                         '%s (%s)' % (k.name, KEY_LABELS.get(k.name, '')), val,
                         ('массив ' if k.is_array else '') + ('число' if k.vtype == 0 else 'дробное' if k.vtype == 1 else 'текст')]
                for c, text in enumerate(cells):
                    it = QTableWidgetItem(text)
                    if c != 2:
                        it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                    self.table.setItem(r, c, it)
        self._loading_table = False

    def _row_key(self, row):
        r = 0
        for sec in self.reg.sections:
            for k in sec.keys:
                if r == row:
                    return sec, k
                r += 1
        return None, None

    def _add_key(self):
        from PySide6.QtWidgets import QInputDialog
        if not self._apply_table():
            return
        secs = [s.name for s in self.reg.sections if s.name.startswith('briefing')]
        if not secs:
            QMessageBox.information(self, 'Ключ', 'В квесте нет разделов «briefing …».')
            return
        sec, ok = QInputDialog.getItem(self, 'Раздел', 'Раздел:', secs, 0, False)
        if not ok:
            return
        have = {k.name for s in self.reg.sections if s.name == sec for k in s.keys}
        # type 0 = число, 2 = строка (форматы взяты из порта Cursed Lands; в игре не проверены)
        known = [('exp', 0), ('money', 0), ('give items', 2), ('remove items', 2),
                 ('give quests', 2), ('complete quests', 2)]
        opts = ['%s (%s)' % (n, KEY_LABELS.get(n, '')) for n, _t in known if n not in have]
        if not opts:
            QMessageBox.information(self, 'Ключ', 'Все известные ключи уже есть.')
            return
        pick, ok = QInputDialog.getItem(self, 'Ключ', 'Ключ:', opts, 0, False)
        if not ok:
            return
        name, vtype = known[[n for n, _t in known if n not in have].index(pick.split(' (')[0])]
        try:
            self.reg.add_key(sec, name, vtype, 0 if vtype == 0 else '')
        except reg_file.RegError as ex:
            QMessageBox.warning(self, 'Ключ', str(ex))
            return
        self.mq.set_reg(self.reg)
        self._fill_table()
        self._text_changed()

    def _del_key(self):
        row = self.table.currentRow()
        sec, k = self._row_key(row)
        if k is None or not self._apply_table():
            return
        if QMessageBox.question(self, 'Удалить', 'Удалить ключ «%s / %s»?' % (sec.name, k.name)) != QMessageBox.Yes:
            return
        self.reg.remove_key(sec.name, k.name)
        self.mq.set_reg(self.reg)
        self._fill_table()
        self._text_changed()

    def _apply_table(self):
        r = 0
        for sec in self.reg.sections:
            for k in sec.keys:
                text = self.table.item(r, 2).text()
                r += 1
                try:
                    def conv(t):
                        t = t.strip()
                        return int(t) if k.vtype == 0 else float(t) if k.vtype == 1 else t
                    if k.is_array:
                        parts = [p for p in text.split(ARRAY_SEP.strip()) if p.strip() != ''] if text.strip() else []
                        k.value = [conv(p) for p in parts]
                    else:
                        k.value = conv(text) if k.vtype != 2 else text
                except ValueError:
                    self.tabs.setCurrentIndex(self.tabs.count() - 1)
                    self.info.setText('Данные квеста: «%s / %s» — неверное число «%s».' % (sec.name, k.name, text))
                    return False
        self.mq.set_reg(self.reg)
        return True

    def _open_builder(self, i):
        from mq_struct_dialog import BriefingDialog, QuestDialog
        text = self.editors[i].toPlainText()
        if i == 4:
            from mq_zone_dialog import ZoneDialog
            try:
                dlg = ZoneDialog(text, self)
            except Exception as ex:
                QMessageBox.warning(self, 'Конструктор', 'Скрипт зоны не разобран (%s) — правь как текст.' % ex)
                return
        elif i == 3:
            dlg = QuestDialog(text, self)
        else:
            import mq_struct
            names = set()
            for k in (0, 1, 2):
                names |= {s.arg for s in mq_struct.parse_briefing(self.editors[k].toPlainText())[1] if s.cmd == 'show'}
            voice = None
            import re
            qid = os.path.splitext(os.path.basename(self.path))[0].lower()
            res = os.path.join(os.path.dirname(os.path.abspath(self.path)), '..', 'Res', 'speech.res')
            if i == 0 and re.match(r'^.+q\d+$', qid) and os.path.isfile(res):
                voice = (qid, os.path.normpath(res))
            dlg = BriefingDialog(text, names, self, voice=voice)
        if dlg.exec() != dlg.Accepted:
            return
        new = dlg.result_text()
        if new != text:
            self.editors[i].setPlainText(new)

    # -- state ----------------------------------------------------------------
    def _apply_to_model(self):
        """Pushes editor text into the model; returns False (and tells why)
        if something cannot be stored."""
        if not self._apply_table():
            return False
        for i, box in self.editors.items():
            try:
                self.mq.set_text(i, box.toPlainText())
            except UnicodeEncodeError as ex:
                self.tabs.setCurrentIndex(list(self.editors).index(i))
                self.info.setText('Вкладка «%s»: символ %r нельзя сохранить в Windows-1251.'
                                  % (mq_file.STRING_NAMES[i], ex.object[ex.start]))
                return False
            except mq_file.MqError as ex:
                self.info.setText('Вкладка «%s»: %s' % (mq_file.STRING_NAMES[i], ex))
                return False
        return True

    def _text_changed(self):
        if self._loading:
            return
        self.dirty = True
        self._timer.start(1000)
        self.info.setText('Изменено (автосохранение включено). «Сохранить» — записать в .mq.')

    def _autosave(self):
        if not self._apply_to_model():
            return
        try:
            safesave.write_autosave(self.path, self.mq.to_bytes())
        except Exception as ex:
            self.info.setText('Автосохранение не удалось: %s' % ex)

    def _save(self, path):
        if not self._apply_to_model():
            return
        out = path or self.path
        try:
            safesave.backup_once(out)
            safesave.atomic_write(out, self.mq.to_bytes())
        except Exception as ex:
            QMessageBox.critical(self, 'Ошибка сохранения', str(ex))
            return
        self._timer.stop()
        safesave.clear_autosave(self.path)
        self.path = out
        safesave.clear_autosave(out)
        self.dirty = False
        self.info.setText('Сохранено: %s (копия оригинала — .bak рядом, если файл перезаписан впервые)' % out)

    def _save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Сохранить квест', self.path, 'Quest script (*.mq)')
        if path:
            self._save(path)

    def closeEvent(self, e):
        if self.dirty:
            box = QMessageBox.question(
                self, 'Не сохранено', 'Есть несохранённые изменения. Сохранить перед закрытием?',
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if box == QMessageBox.Cancel:
                e.ignore()
                return
            if box == QMessageBox.Save:
                self._save(None)
                if self.dirty:
                    e.ignore()
                    return
            else:
                self._timer.stop()
                safesave.clear_autosave(self.path)
        super().closeEvent(e)
