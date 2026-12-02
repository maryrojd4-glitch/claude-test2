"""Dialog "Новая зона": settings for zone_factory.create_zone."""
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QLabel, QLineEdit, QSpinBox, QVBoxLayout)

import zone_factory


class NewZoneDialog(QDialog):
    def __init__(self, maps_dir, parent=None):
        super().__init__(parent)
        self.maps_dir = Path(maps_dir)
        self.setWindowTitle('Новая зона')
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.template = QComboBox()
        for p in sorted(self.maps_dir.glob('*.mpr')):
            self.template.addItem(p.stem)
        form.addRow('Образец (берутся настройки, набор текстур земли):', self.template)
        self.name = QLineEdit()
        self.name.setPlaceholderText('например mymap1')
        form.addRow('Имя новой зоны:', self.name)
        self.nx = QSpinBox(); self.nx.setRange(1, 64); self.nx.setValue(6)
        self.ny = QSpinBox(); self.ny.setRange(1, 64); self.ny.setValue(6)
        form.addRow('Ширина (секторов по 32):', self.nx)
        form.addRow('Высота (секторов по 32):', self.ny)
        self.level = QDoubleSpinBox(); self.level.setRange(0.0, 200.0); self.level.setValue(10.0)
        form.addRow('Высота равнины:', self.level)
        self.with_q = QCheckBox('Создать квест (.mq + пустой .mob) для этой зоны')
        form.addRow(self.with_q)
        self.qtemplate = QComboBox()
        for p in sorted(self.maps_dir.glob('*.mq')):
            self.qtemplate.addItem(p.stem)
        form.addRow('Образец квеста:', self.qtemplate)
        self.qid = QLineEdit(); self.qid.setPlaceholderText('например mymap1q1')
        form.addRow('Имя квеста:', self.qid)
        self.title = QLineEdit(); form.addRow('Название зоны:', self.title)
        lay.addLayout(form)
        note = QLabel('В папку Maps добавятся новые файлы. В Res/textures.res будут ДОБАВЛЕНЫ текстуры '
                      'земли новой зоны (копии образца; старое не меняется, копия — textures.res.bak).')
        note.setWordWrap(True)
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def create(self):
        res = self.maps_dir.parent / 'Res' / 'textures.res'
        q = self.with_q.isChecked()
        return zone_factory.create_zone(
            str(self.maps_dir), self.template.currentText(), self.name.text().strip(),
            self.nx.value(), self.ny.value(), self.level.value(),
            textures_res=str(res) if res.is_file() else None,
            quest_template=self.qtemplate.currentText() if q else None,
            quest_id=self.qid.text().strip() if q else None,
            title=self.title.text().strip() or None)
