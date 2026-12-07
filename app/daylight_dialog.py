"""Окно «Время суток»: ползунок освещения для просмотра зоны (только предпросмотр, ничего не записывается)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QSlider, QVBoxLayout


class DaylightDialog(QDialog):
    def __init__(self, viewport, parent=None):
        super().__init__(parent)
        self.vp = viewport
        self.setWindowTitle('Время суток')
        self.setModal(False)
        lay = QVBoxLayout(self)
        self.on = QCheckBox('Включить предпросмотр освещения')
        self.on.setChecked(True)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 24 * 4)
        self.slider.setValue(12 * 4)
        self.label = QLabel('')
        note = QLabel('Это модель для удобства просмотра, а не игровая погода: настоящий свет задаёт игра.')
        note.setWordWrap(True)
        for w in (self.on, self.slider, self.label, note):
            lay.addWidget(w)
        self.on.toggled.connect(self._apply)
        self.slider.valueChanged.connect(self._apply)
        self.resize(360, 150)
        self._apply()

    def _apply(self, *_):
        h = self.slider.value() / 4.0
        self.label.setText('%02d:%02d' % (int(h), int(round((h % 1) * 60))))
        self.vp.set_time_of_day(h if self.on.isChecked() else None)

    def closeEvent(self, e):
        self.vp.set_time_of_day(None)
        super().closeEvent(e)
