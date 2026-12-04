"""Кнопка «Диалоги (texts.res)»: реплики брифингов зоны — записи 'briefing <имя>' в Res/texts.res.
Правка той же структурной формой, что и у брифингов квестов (.mq): кто в кадре, кто что говорит, камера."""
from pathlib import Path

from PySide6.QtWidgets import (QDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QPushButton,
                               QVBoxLayout)

import mq_struct
import new_object
from resfile import ResFile


def calibration_text(speaker, cameras=range(1, 13), animations=range(1, 65)):
    """Тест-диалог для калибровки: говорящий последовательно произносит «Камера k» (#CAMERA k) и «Анимация a»
    (#ANIMATION a). Смысл номеров игра нигде не записывает в ресурсах — их видно только глазами в игре."""
    lines = ['Тест камер и анимаций', '#show %s 1' % speaker, '#show Hero 2'] if speaker != 'Hero' else \
            ['Тест камер и анимаций', '#show Hero 1']
    n = 0
    for c in cameras:
        n += 1
        lines += ['#ANIMATION 9', '#CAMERA %d' % c, '#phrase %s  %d' % (speaker, n), 'Камера %d, анимация 9.' % c]
    for a in animations:
        n += 1
        lines += ['#ANIMATION %d' % a, '#CAMERA 3', '#phrase %s  %d' % (speaker, n), 'Анимация %d, камера 3.' % a]
    return '\r\n'.join(lines) + '\r\n'


class DialogsDialog(QDialog):
    def __init__(self, texts_res, unit_names=(), parent=None):
        super().__init__(parent)
        self.texts = str(texts_res)
        self.unit_names = list(unit_names)
        self.setWindowTitle('Диалоги (texts.res)')
        self.setModal(False)
        self.resize(520, 480)
        lay = QVBoxLayout(self)
        self.filter = QLineEdit(); self.filter.setPlaceholderText('поиск по имени или названию')
        self.filter.textChanged.connect(self._fill)
        lay.addWidget(self.filter)
        self.list = QListWidget(); self.list.itemDoubleClicked.connect(lambda _: self._edit())
        lay.addWidget(self.list)
        row = QHBoxLayout()
        b = QPushButton('Править…'); b.clicked.connect(self._edit); row.addWidget(b)
        b = QPushButton('Новый диалог…'); b.clicked.connect(self._new); row.addWidget(b)
        b = QPushButton('Тест камер/анимаций…'); b.clicked.connect(self._calib); row.addWidget(b)
        lay.addLayout(row)
        self.status = QLabel(''); self.status.setWordWrap(True); lay.addWidget(self.status)
        note = QLabel('Работайте на КОПИИ игры; рядом создаётся .bak. Диалог запускается из игры скриптом или '
                      'флагом b.<зона>.<имя> (см. квест/брифинг .mq и скрипт зоны). В игре не проверялось.')
        note.setWordWrap(True); lay.addWidget(note)
        self.entries = {}
        self._load()

    def _read(self, name):
        res = ResFile(self.texts)
        try:
            with res.open(name) as f:
                return f.read().decode('cp1251', 'replace')
        finally:
            res.close()

    def _load(self):
        res = ResFile(self.texts)
        try:
            names = [n for n in res.get_filename_list() if n.startswith('briefing ')]
        finally:
            res.close()
        self.entries = {}
        for n in names:
            try:
                self.entries[n] = self._read(n).split('\n', 1)[0].strip()
            except Exception:
                self.entries[n] = '?'
        self._fill()

    def _fill(self):
        q = self.filter.text().strip().lower()
        self.list.clear()
        for n, t in sorted(self.entries.items()):
            if not q or q in n.lower() or q in t.lower():
                self.list.addItem('%s — %s' % (n[len('briefing '):], t))
                self.list.item(self.list.count() - 1).setData(256, n)

    def _names_for(self, text):
        names = set(self.unit_names) | {'Hero'}
        names |= {s.arg for s in mq_struct.parse_briefing(text)[1] if s.cmd == 'show'}
        return names

    def _write(self, name, text):
        new_object._rewrite_res(self.texts, self.texts, {name: text.encode('cp1251')})

    def _edit(self):
        it = self.list.currentItem()
        if it is None:
            self.status.setText('Выберите диалог.'); return
        self._edit_entry(it.data(256))

    def _edit_entry(self, name):
        from mq_struct_dialog import BriefingDialog
        text = self._read(name)
        dlg = BriefingDialog(text.replace('\r\n', '\n'), self._names_for(text), self)
        if dlg.exec() != dlg.Accepted:
            return
        new = dlg.result_text().replace('\r\n', '\n').replace('\n', '\r\n')
        if new == text:
            self.status.setText('Без изменений.'); return
        try:
            self._write(name, new)
        except UnicodeEncodeError as ex:
            self.status.setText('Символ %r нельзя сохранить в Windows-1251.' % ex.object[ex.start]); return
        self.status.setText('«%s» сохранён.' % name)
        self.entries[name] = new.split('\r\n', 1)[0].strip()
        self._fill()

    def _calib(self):
        names = ['Hero'] + [n for n in self.unit_names if n != 'Hero']
        sp, ok = QInputDialog.getItem(self, 'Тест камер и анимаций', 'Кто говорит (имя существа в зоне):', names, 0, True)
        if not ok or not sp.strip():
            return
        key = 'briefing camtest'
        try:
            self._write(key, calibration_text(sp.strip()))
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.entries[key] = 'Тест камер и анимаций'
        self._fill()
        self.status.setText('Создан диалог «camtest»: 12 камер, затем анимации 1–64 (в каждой реплике написан номер). '
                            'Включите его правилом «Когда доступен диалог» для существа, с которым говорите.')

    def _new(self):
        nm, ok = QInputDialog.getText(self, 'Новый диалог', 'Имя (латиница/цифры, как s24 или mytalk1):')
        nm = nm.strip()
        if not ok or not nm:
            return
        import re
        if not re.match(r'^\w{1,24}$', nm):
            self.status.setText('Имя: латиница, цифры, подчёркивание.'); return
        key = 'briefing ' + nm
        if key in self.entries:
            self.status.setText('Диалог «%s» уже есть.' % nm); return
        title, ok = QInputDialog.getText(self, 'Новый диалог', 'Название:')
        if not ok:
            return
        try:
            self._write(key, ((title.strip() or nm) + '\r\n#show Hero 1\r\n#phrase Hero  1\r\n…\r\n'))
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.entries[key] = title.strip() or nm
        self._fill()
        self._edit_entry(key)
