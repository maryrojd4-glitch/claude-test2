"""Structured editors for .mq texts: BriefingDialog (dialogue steps) and QuestDialog
(title, description, objectives). Both return the new text via result_text()."""
from PySide6.QtWidgets import (QFileDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QVBoxLayout)

import mq_struct as Q

CMD_NAMES = [('phrase', 'Реплика'), ('show', 'Показать персонажа'), ('camera', 'Камера'),
             ('nolips', 'Без анимации губ')]


class BriefingDialog(QDialog):
    def __init__(self, text, speakers=(), parent=None, voice=None):
        """voice: (quest_id, speech_res_path) enables the voice-over button (receive
        briefing only: for the other two the number -> file mapping is not established)."""
        super().__init__(parent)
        self.setWindowTitle('Конструктор брифинга')
        self.voice = voice
        self.voiced = set()
        if voice:
            import speech_tool
            try:
                self.voiced = set(speech_tool.list_voices(voice[1], voice[0]))
            except Exception:
                self.voice = None
        self.title, self.steps = Q.parse_briefing(text)
        self.speakers = sorted(set(speakers) | {s.arg for s in self.steps if s.cmd == 'show'}
                               | {s.speaker for s in self.steps if s.cmd == 'phrase'})
        self._cur = -1
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.title_edit = QLineEdit(self.title)
        form.addRow('Название:', self.title_edit)
        lay.addLayout(form)
        self.list = QListWidget(); lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text_, fn in (('+ реплика', lambda: self._add('phrase')), ('+ показать', lambda: self._add('show')),
                          ('+ камера', lambda: self._add('camera')), ('Удалить', self._delete),
                          ('Вверх', lambda: self._move(-1)), ('Вниз', lambda: self._move(1))):
            b = QPushButton(text_); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)

        self.panel = QFormLayout()
        self.speaker = QComboBox(); self.speaker.setEditable(True); self.speaker.addItems(self.speakers)
        self.num = QSpinBox(); self.num.setRange(0, 9999)
        self.arg = QLineEdit()
        self.body = QPlainTextEdit(); self.body.setFixedHeight(110)
        self.panel.addRow('Говорящий:', self.speaker)
        self.panel.addRow('Номер реплики (по нему игра находит озвучку!):', self.num)
        self.panel.addRow('Параметры:', self.arg)
        self.panel.addRow('Текст:', self.body)
        lay.addLayout(self.panel)
        self.note = QLabel('Номера реплик связаны с озвучкой (♪ — озвучка есть); существующие лучше не '
                           'перенумеровывать.' + ('' if self.voice else ' Добавление озвучки доступно только в '
                           'брифинге «получение» открытого квеста.'))
        if self.voice:
            vb = QPushButton('Озвучка выбранной реплики…'); vb.clicked.connect(self._add_voice); lay.addWidget(vb)
        self.note.setWordWrap(True); lay.addWidget(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.list.currentRowChanged.connect(self._select)
        self._refill(0 if self.steps else -1)
        self.resize(720, 640)

    def _label(self, s):
        return ('♪ ' if s.cmd == 'phrase' and s.num in self.voiced else '') + s.label()

    def _add_voice(self):
        import speech_tool
        self._store()
        r = self.list.currentRow()
        if r < 0 or self.steps[r].cmd != 'phrase':
            QMessageBox.information(self, 'Озвучка', 'Выбери реплику.'); return
        s = self.steps[r]
        path, _ = QFileDialog.getOpenFileName(
            self, 'Файл озвучки реплики %d' % s.num, '', 'Аудио (*.mp3 *.wav *.ogg *.flac *.m4a);;Все файлы (*)')
        if not path:
            return
        quest_id, res = self.voice
        if s.num in self.voiced and QMessageBox.question(
                self, 'Озвучка', 'У реплики %d уже есть озвучка. Заменить?' % s.num) != QMessageBox.Yes:
            return
        try:
            note = speech_tool.add_voice(res, quest_id, s.num, path)
        except speech_tool.SpeechError as ex:
            QMessageBox.warning(self, 'Озвучка не добавлена', str(ex)); return
        except Exception as ex:
            QMessageBox.critical(self, 'Ошибка записи speech.res', str(ex)); return
        self.voiced.add(s.num)
        self.list.item(r).setText(self._label(s))
        QMessageBox.information(self, 'Озвучка добавлена',
                                'Реплика %d: %s.\nЗаписано в speech.res (копия — speech.res.bak). '
                                'Запись в архив происходит сразу, не по кнопке «Сохранить».' % (s.num, note))

    # -- list handling
    def _refill(self, select):
        self.list.blockSignals(True)
        self.list.clear()
        for s in self.steps:
            self.list.addItem(self._label(s))
        self.list.blockSignals(False)
        self._cur = -1
        if 0 <= select < len(self.steps):
            self.list.setCurrentRow(select)
            self._select(select)
        else:
            self._select(-1)

    def _store(self):
        if not 0 <= self._cur < len(self.steps):
            return
        s = self.steps[self._cur]
        if s.cmd == 'phrase':
            s.speaker = self.speaker.currentText().strip().replace(' ', '_') or 'Hero'
            s.num = self.num.value()
            s.text = self.body.toPlainText().replace('\r', '').strip('\n') or ' '
        elif s.cmd in ('show', 'camera'):
            s.arg = self.arg.text().strip()
        item = self.list.item(self._cur)
        if item is not None:
            item.setText(self._label(s))

    def _select(self, row):
        self._store()
        self._cur = row
        s = self.steps[row] if 0 <= row < len(self.steps) else None
        ph = s is not None and s.cmd == 'phrase'
        self.speaker.setEnabled(ph); self.num.setEnabled(ph); self.body.setEnabled(ph)
        self.arg.setEnabled(s is not None and s.cmd in ('show', 'camera'))
        if s is None:
            return
        if ph:
            self.speaker.setEditText(s.speaker); self.num.setValue(s.num); self.body.setPlainText(s.text)
        self.arg.setText(s.arg if s.cmd in ('show', 'camera') else '')

    def _add(self, cmd):
        self._store()
        at = self.list.currentRow() + 1 if self.list.currentRow() >= 0 else len(self.steps)
        self.steps.insert(at, Q.new_step(cmd, self.steps))
        self._refill(at)

    def _delete(self):
        r = self.list.currentRow()
        if r >= 0:
            self._cur = -1
            del self.steps[r]
            self._refill(min(r, len(self.steps) - 1))

    def _move(self, d):
        self._store()
        r = self.list.currentRow(); t = r + d
        if r >= 0 and 0 <= t < len(self.steps):
            self.steps[r], self.steps[t] = self.steps[t], self.steps[r]
            self._refill(t)

    def _ok(self):
        self._store()
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, 'Не принято', 'Название не может быть пустым'); return
        self.accept()

    def result_text(self):
        return Q.format_briefing(self.title_edit.text().strip(), self.steps)


class QuestDialog(QDialog):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Конструктор квеста')
        title, desc, self.objs = Q.parse_quest(text)
        self._cur = -1
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.title_edit = QLineEdit(title); form.addRow('Название квеста:', self.title_edit)
        self.desc = QPlainTextEdit(desc); self.desc.setFixedHeight(110); form.addRow('Описание:', self.desc)
        lay.addLayout(form)
        lay.addWidget(QLabel('Цели:'))
        self.list = QListWidget(); lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text_, fn in (('+ цель', self._add), ('Удалить', self._delete),
                          ('Вверх', lambda: self._move(-1)), ('Вниз', lambda: self._move(1))):
            b = QPushButton(text_); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)
        pf = QFormLayout()
        self.num = QSpinBox(); self.num.setRange(0, 999)
        self.otitle = QLineEdit(); self.otext = QPlainTextEdit(); self.otext.setFixedHeight(100)
        pf.addRow('Номер цели (на него ссылается скрипт):', self.num)
        pf.addRow('Название цели:', self.otitle); pf.addRow('Описание цели:', self.otext)
        lay.addLayout(pf)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.list.currentRowChanged.connect(self._select)
        self._refill(0 if self.objs else -1)
        self.resize(680, 640)

    def _label(self, o):
        return '%d. %s' % (o.num, o.title)

    def _refill(self, select):
        self.list.blockSignals(True); self.list.clear()
        for o in self.objs:
            self.list.addItem(self._label(o))
        self.list.blockSignals(False)
        self._cur = -1
        if 0 <= select < len(self.objs):
            self.list.setCurrentRow(select); self._select(select)
        else:
            self._select(-1)

    def _store(self):
        if 0 <= self._cur < len(self.objs):
            o = self.objs[self._cur]
            o.num = self.num.value(); o.title = self.otitle.text().strip() or ' '
            o.text = self.otext.toPlainText().replace('\r', '').strip('\n') or ' '
            self.list.item(self._cur).setText(self._label(o))

    def _select(self, row):
        self._store(); self._cur = row
        has = 0 <= row < len(self.objs)
        for w in (self.num, self.otitle, self.otext):
            w.setEnabled(has)
        if has:
            o = self.objs[row]
            self.num.setValue(o.num); self.otitle.setText(o.title); self.otext.setPlainText(o.text)

    def _add(self):
        self._store()
        n = max([o.num for o in self.objs] + [0]) + 1
        self.objs.append(Q.Objective(n, 'Новая цель', 'Описание цели'))
        self._refill(len(self.objs) - 1)

    def _delete(self):
        r = self.list.currentRow()
        if r >= 0:
            self._cur = -1; del self.objs[r]; self._refill(min(r, len(self.objs) - 1))

    def _move(self, d):
        self._store()
        r = self.list.currentRow(); t = r + d
        if r >= 0 and 0 <= t < len(self.objs):
            self.objs[r], self.objs[t] = self.objs[t], self.objs[r]; self._refill(t)

    def _ok(self):
        self._store()
        if not self.title_edit.text().strip():
            QMessageBox.warning(self, 'Не принято', 'Название не может быть пустым'); return
        self.accept()

    def result_text(self):
        return Q.format_quest(self.title_edit.text().strip(), self.desc.toPlainText().replace('\r', '').strip('\n') or ' ',
                              self.objs)
