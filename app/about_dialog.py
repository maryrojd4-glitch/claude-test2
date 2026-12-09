"""Окно «О программе и благодарности»."""
from PySide6.QtWidgets import QDialog, QTextBrowser, QVBoxLayout

TEXT = """<h3>Мод-мейкер для «Проклятых Земель»</h3>
<p>Благодарности:</p>
<ul>
<li><b>Samolleg</b> — проект Malachite (Мастерская квестов): проверенный каталог MOB-команд и их русские описания,
используются в справочнике и проверке скриптов.
<a href="https://github.com/Samolleg/Malachite">github.com/Samolleg/Malachite</a></li>
<li><b>ataman-mp</b> — алгоритм построения AI-графа (портирован и сверен с оригинальными картами).</li>
<li>Авторы Dejavu и остальных модов, по которым мы изучали устройство игры.</li>
<li>Авторы 3D-модели «Hunter house» (mozzarellastudio) и использованных текстур.</li>
</ul>"""


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('О программе и благодарности')
        lay = QVBoxLayout(self)
        v = QTextBrowser()
        v.setOpenExternalLinks(True)
        v.setHtml(TEXT)
        lay.addWidget(v)
        self.resize(560, 360)
