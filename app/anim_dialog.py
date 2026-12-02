"""Non-modal "Анимация" preview dialog for the selected multi-part model.

Pure preview: nothing is written to the .mob. Category labels follow the
English stems of the animation names found in figures.res; the meaning of
'cross' / 'special' / 'ucast' variants is not documented, so they keep their
raw names."""
import re

from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget,
                               QPushButton, QVBoxLayout)

STEM_LABELS = {
    'cidle': 'стойка (cidle)', 'crest': 'отдых (crest)', 'cwalk': 'ходьба (cwalk)',
    'crun': 'бег (crun)', 'ccrawl': 'ползание (ccrawl)', 'cflight': 'полёт (cflight)',
    'cattack': 'атака (cattack)', 'cdeath': 'смерть (cdeath)', 'chit': 'удар по нему (chit)',
    'cspecial': 'особая (cspecial)',
    'uattack': 'атака (uattack)', 'uhit': 'получение удара (uhit)', 'udeath': 'смерть (udeath)',
    'ucast': 'заклинание (ucast)', 'uspecial': 'особая (uspecial)',
    'ubriefing': 'брифинг (ubriefing)', 'ucross': 'ucross', 'scross': 'scross',
    'swalk': 'swalk', 'srun': 'srun', 'scrawl': 'scrawl',
}


def stem(name):
    return re.sub(r'\d+$', '', name)


class AnimationDialog(QDialog):
    FPS = 15.0

    def __init__(self, viewport, obj, parent=None):
        super().__init__(parent)
        self.viewport = viewport
        self.obj = obj
        self.setWindowTitle('Анимация: %s' % (obj.name or obj.template))
        self.setModal(False)
        names = viewport.animation_names(obj)
        self.groups = {}
        for n in sorted(names):
            self.groups.setdefault(stem(n), []).append(n)

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel('Только просмотр: в зону ничего не записывается.'))
        self.cat = QComboBox()
        for st in sorted(self.groups):
            self.cat.addItem('%s — %d шт.' % (STEM_LABELS.get(st, st), len(self.groups[st])), st)
        self.cat.currentIndexChanged.connect(self._fill)
        lay.addWidget(self.cat)
        self.lst = QListWidget()
        self.lst.itemDoubleClicked.connect(lambda _i: self._play())
        lay.addWidget(self.lst)
        self.info = QLabel('')
        lay.addWidget(self.info)
        row = QHBoxLayout()
        play = QPushButton('Играть'); play.clicked.connect(self._play)
        stop = QPushButton('Стоп'); stop.clicked.connect(self._stop)
        close = QPushButton('Закрыть'); close.clicked.connect(self.close)
        for b in (play, stop, close):
            row.addWidget(b)
        lay.addLayout(row)
        self.lst.currentTextChanged.connect(self._show_info)
        self._fill()

    def _fill(self):
        self.lst.clear()
        st = self.cat.currentData()
        for n in self.groups.get(st, []):
            self.lst.addItem(n)
        if self.lst.count():
            self.lst.setCurrentRow(0)

    def _show_info(self, name):
        if not name:
            self.info.setText('')
            return
        n = self.viewport.animation_frame_count(self.obj, name)
        self.info.setText('%d кадров, %.1f с при 15 кадр/с' % (n, n / self.FPS))

    def _play(self):
        it = self.lst.currentItem()
        if it is None:
            return
        if not self.viewport.play_animation(self.obj, it.text()):
            self.info.setText('Не удалось запустить: объект уже удалён или у модели нет скелета')

    def _stop(self):
        self.viewport.stop_animation(self.obj)

    def closeEvent(self, ev):
        self.viewport.stop_animation(self.obj)
        super().closeEvent(ev)
