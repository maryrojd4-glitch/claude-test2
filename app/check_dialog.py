"""Report window for validator.py."""
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QDialog, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

import validator


class CheckDialog(QDialog):
    def __init__(self, issues, parent=None, header=''):
        super().__init__(parent)
        self.setWindowTitle('Проверка мода')
        self.resize(900, 500)
        lay = QVBoxLayout(self)
        errs = sum(1 for i in issues if i.severity == validator.ERROR)
        warns = len(issues) - errs
        if issues:
            title = 'Найдено: ошибок %d, предупреждений %d.' % (errs, warns)
        else:
            title = 'Проблем не найдено.'
        lay.addWidget(QLabel((header + '\n' if header else '') + title))
        box = QListWidget()
        for i in issues:
            it = QListWidgetItem('%s  [%s]  %s' % ('ОШИБКА' if i.severity == validator.ERROR else 'предупр.', i.where, i.message))
            it.setForeground(QBrush(QColor(170, 30, 30) if i.severity == validator.ERROR else QColor(150, 110, 0)))
            box.addItem(it)
        lay.addWidget(box, 1)
