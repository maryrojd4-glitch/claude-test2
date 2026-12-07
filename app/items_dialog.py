"""Кнопка «Предметы»: оружие, доспехи, быстрые/квестовые/прочие предметы из items.idb — просмотр модели с
текстурой, правка параметров, новый предмет (копия), замена текстуры PNG, название для наград и лута."""
from pathlib import Path

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QScrollArea)

import db_store
import mmp_parser
from PIL import ImageDraw
import eidb_schema as S
import fig_parser
import items_info as I
import mmp_writer
import texture_io
import new_object
import viewport as V


class ItemsDialog(QDialog):
    def __init__(self, game_dir, parent=None, archive=None):
        super().__init__(parent)
        self.res = Path(game_dir) / 'Res'
        self.setWindowTitle('Предметы: оружие, доспехи, быстрые предметы')
        self.setModal(False)
        self.resize(1250, 760)
        self.archive = archive or db_store.DbArchive(str(self.res / 'database.res'))
        self.db = self.archive.dbs[I.ITEMS_DB]
        self.texts_names = I.texts_names(self.res / 'texts.res') if (self.res / 'texts.res').exists() else []
        self.dirty = False
        self.bid = 2
        self.rows = []
        self._filling = False
        self.figure = None
        self.rot = [0, 0, 0]
        self._mesh = None

        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        self.kind = QComboBox()
        for bid, title, *_ in I.KINDS:
            self.kind.addItem(title, bid)
        self.kind.currentIndexChanged.connect(self._kind)
        left.addWidget(self.kind)
        self.filter = QLineEdit(); self.filter.setPlaceholderText('Поиск по имени…')
        self.filter.textChanged.connect(self._fill_list)
        left.addWidget(self.filter)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._select)
        left.addWidget(self.list, 1)
        lay.addLayout(left, 2)

        mid = QVBoxLayout()
        self.view = V.Viewport()
        self.view.setMinimumSize(420, 360)
        self.lib = None
        mid.addWidget(self.view, 3)
        self.info = QLabel(''); self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        mid.addWidget(self.info)
        row = QHBoxLayout()
        for text, fn in (('Скопировать имя для награды/лута', self._copy_name),
                         ('Новый предмет (копия этого)…', self._new),
                         ('Заменить текстуру (PNG/DDS/MMP)…', self._replace_texture),
                         ('Сохранить текстуру (PNG/DDS/MMP)…', self._export_texture)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        mid.addLayout(row)
        rrow = QHBoxLayout()
        for text, fn in (('↻ X 90°', lambda: self._rotate(0)), ('↻ Y 90°', lambda: self._rotate(1)),
                         ('↻ Z 90°', lambda: self._rotate(2)), ('Сбросить поворот', self._rot_reset),
                         ('Показать UV…', self._show_uv)):
            b = QPushButton(text); b.clicked.connect(fn); rrow.addWidget(b)
        mid.addLayout(rrow)
        row2 = QHBoxLayout()
        b = QPushButton('Сохранить базу (database.res)'); b.clicked.connect(self._save); row2.addWidget(b)
        self.status = QLabel(''); self.status.setWordWrap(True); row2.addWidget(self.status, 1)
        mid.addLayout(row2)
        lay.addLayout(mid, 4)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(['Поле', 'Значение'])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._cell)
        lay.addWidget(self.table, 3)
        self._kind()

    # ---- список --------------------------------------------------------
    def _kind(self):
        self.bid = self.kind.currentData()
        self.rot = I.default_rotation(self.bid)
        self.rows = I.list_items(self.archive, self.bid)
        self._fill_list()

    def _fill_list(self):
        q = self.filter.text().strip().lower()
        self.list.blockSignals(True)
        self.list.clear()
        for i, d in self.rows:
            if q and q not in str(d.get(0, '')).lower():
                continue
            it = QListWidgetItem('%s  [%s]' % (d.get(0, '?'), d.get(1, '')))
            it.setData(Qt.UserRole, i)
            self.list.addItem(it)
        self.list.blockSignals(False)
        if self.list.count():
            self.list.setCurrentRow(0)
            self._select(0)
        else:
            self.table.setRowCount(0); self.info.setText('')

    def current_index(self):
        it = self.list.currentItem()
        return None if it is None else it.data(Qt.UserRole)

    def _select(self, _row=None):
        idx = self.current_index()
        if idx is None:
            return
        d = self.db.row_dict(self.bid, idx)
        self._fill_table(idx)
        fig, tex = I.model_names(self.bid, d)
        keys = I.text_keys(self.texts_names, self.bid, d.get(0, ''))
        shown = ''
        if keys:
            shown = I.read_texts(self.res / 'texts.res', keys[:1])[keys[0]].split('\r\n')[0]
        self.info.setText('Внутреннее имя (для награды квеста/лута): «%s»\nНазвание в игре: %s\nМодель: %s   Текстура: %s\n'
                          'Текстовых записей: %d' % (d.get(0, ''), shown or '— (нет текста)', fig or 'нет',
                                                      tex or 'нет', len(keys)))
        self._show_model(fig, tex)

    def _fill_table(self, idx):
        self._filling = True
        block = self.db.block(self.bid)
        self.table.setRowCount(0)
        fids = []
        for f in block.rows[idx].fields:
            if f.id not in fids:
                fids.append(f.id)
        self.fids = fids
        self.table.setRowCount(len(fids))
        for r, fid in enumerate(fids):
            tn, _ar = self.db.schema.field_type(self.db.db_name, self.bid, fid)
            title = QTableWidgetItem(self.db.schema.field_title(self.db.db_name, self.bid, fid))
            title.setFlags(title.flags() & ~Qt.ItemIsEditable)
            v = self.db.get(self.bid, idx, fid)
            val = QTableWidgetItem('' if v is None else S.format_value(v, tn))
            if tn not in S.EDITABLE:
                val.setFlags(val.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, 0, title); self.table.setItem(r, 1, val)
        self.table.resizeColumnToContents(0)
        self._filling = False

    def _cell(self, item):
        if self._filling or item.column() != 1:
            return
        idx = self.current_index()
        if idx is None:
            return
        fid = self.fids[item.row()]
        tn, _ar = self.db.schema.field_type(self.db.db_name, self.bid, fid)
        try:
            self.db.set(self.bid, idx, fid, S.parse_value(item.text(), tn))
        except Exception as ex:
            self.status.setText('Не принято: %s' % ex)
            self._fill_table(idx)
            return
        self._changed()
        if fid in (0, 1, 5, 6):
            self._reload_rows(idx)

    def _reload_rows(self, idx):
        self.rows = I.list_items(self.archive, self.bid)
        cur = self.list.currentRow()
        self._fill_list()
        self.list.setCurrentRow(cur)

    # ---- модель -------------------------------------------------------------
    def _show_model(self, fig, tex):
        self.view.figures = []
        self.view._release_gl_lists()
        if self.lib is None:
            self.lib = V.ObjectTextureLibrary(str(self.res / 'textures.res'))
            self.view.obj_textures = self.lib
        if not fig:
            self.view.update(); return
        try:
            data = I.read_res(self.res / 'figures.res', fig)
            f = fig_parser.parse(data, fig)
            positions, normals, uvs, tris = fig_parser.flatten_mesh(f)
            try:
                tsize = mmp_parser.parse(I.read_res(self.res / 'textures.res', tex)).width if tex else 256
            except Exception:
                tsize = 256
            uvs = [I.item_uv(self.bid, u, v, tsize) for u, v in uvs]
            self._mesh = (positions, normals, uvs, tris, fig, tex)
            positions, normals = I.rotate_mesh(positions, normals, self.rot)
            inst = V.FigureInstance(positions, normals, tris, 0.0, 0.0, 0.0, uvs=uvs,
                                    texture_name=tex[:-4] if tex else '', texture_library=self.lib)
            self.view.figures.append(inst)
            (cx, cy, cz), rad = inst.world_bounds()
            self.view.target = [cx, cy, cz]
            self.view.distance = max(rad * 3.0, 1.0)
            self.figure = inst
        except Exception as ex:
            self.status.setText('Модель не показана: %s' % ex)
        self.view.update()

    def _rotate(self, axis):
        self.rot[axis] = (self.rot[axis] + 90) % 360
        self._select()

    def _rot_reset(self):
        self.rot = I.default_rotation(self.bid)
        self._select()

    def _uv_images(self):
        """(PIL-картинка текстуры на фоне, список треугольников в долях листа) для текущего предмета."""
        if self._mesh is None:
            return None, None
        _p, _n, uvs, tris, fig, tex = self._mesh
        m = mmp_parser.parse(I.read_res(self.res / 'textures.res', tex))
        w, h, raw = m.rgba_mip0()
        return Image.frombytes('RGBA', (w, h), raw), [[uvs[i] for i in t] for t in tris]

    def _show_uv(self):
        base, tris = self._uv_images()
        if base is None:
            self.status.setText('У этого предмета нет модели.'); return
        w, h = base.size
        scale = max(2, 640 // max(w, h))
        bg = Image.new('RGBA', base.size, (255, 0, 255, 255))
        bg.alpha_composite(base)
        im = bg.resize((w * scale, h * scale), Image.NEAREST)
        dr = ImageDraw.Draw(im)
        for t in tris:
            dr.polygon([(u * w * scale, v * h * scale) for u, v in t], outline=(0, 255, 0))
        q = QImage(im.convert('RGBA').tobytes(), im.width, im.height, im.width * 4, QImage.Format_RGBA8888).copy()
        dlg = QDialog(self)
        dlg.setWindowTitle('Раскладка UV: %s' % self._mesh[5])
        lay = QVBoxLayout(dlg)
        lab = QLabel(); lab.setPixmap(QPixmap.fromImage(q))
        sa = QScrollArea(); sa.setWidget(lab); lay.addWidget(sa)
        lay.addWidget(QLabel('Розовое — прозрачные места листа, зелёные линии — где на листе лежат треугольники модели. '
                             'Рисуйте внутри этих островков. Размер листа %dx%d.' % (w, h)))
        row = QHBoxLayout()
        b1 = QPushButton('Сохранить текстуру как PNG…'); b1.clicked.connect(lambda: self._save_png(base, False))
        b2 = QPushButton('Сохранить шаблон с линиями UV…'); b2.clicked.connect(lambda: self._save_png(base, True, tris))
        row.addWidget(b1); row.addWidget(b2); lay.addLayout(row)
        dlg.resize(700, 760)
        self._uv_dlg = dlg
        dlg.show()

    def _save_png(self, base, lines, tris=None):
        path, _ = QFileDialog.getSaveFileName(self, 'Сохранить PNG', '', 'PNG (*.png)')
        if not path:
            return
        im = base.copy()
        if lines:
            w, h = im.size
            s = 4
            big = im.resize((w * s, h * s), Image.NEAREST)
            d = ImageDraw.Draw(big)
            for t in tris:
                d.polygon([(u * w * s, v * h * s) for u, v in t], outline=(0, 255, 0, 255))
            im = big
        im.save(path)
        self.status.setText('Сохранено: %s' % path)

    # ---- действия -----------------------------------------------------------
    def _changed(self):
        self.dirty = True
        self.archive.dirty = True
        try:
            self.archive.autosave()
        except Exception as ex:
            self.status.setText('Автосохранение не удалось: %s' % ex)

    def _copy_name(self):
        idx = self.current_index()
        if idx is None:
            return
        QApplication.clipboard().setText(str(self.db.get(self.bid, idx, 0)))
        self.status.setText('Имя скопировано — вставьте его в награду квеста или лут НПС.')

    def _new(self):
        idx = self.current_index()
        if idx is None:
            return
        src = self.db.get(self.bid, idx, 0)
        name, ok = QInputDialog.getText(self, 'Новый предмет', 'Внутреннее имя (латиницей, например "my axe"):',
                                        text=I.unique_name(self.db, self.bid, src + ' new'))
        if not ok or not name.strip():
            return
        disp, ok = QInputDialog.getText(self, 'Новый предмет', 'Название в игре (по-русски):', text=name)
        if not ok:
            return
        try:
            ni, rep = I.clone_item(self.archive, self.bid, idx, name, display=disp.strip() or None,
                                   res_dir=self.res)
        except Exception as ex:
            QMessageBox.warning(self, 'Новый предмет', str(ex)); return
        self.texts_names = I.texts_names(self.res / 'texts.res')
        self._changed()
        self.rows = I.list_items(self.archive, self.bid)
        self.filter.setText('')
        self._fill_list()
        for r in range(self.list.count()):
            if self.list.item(r).data(Qt.UserRole) == ni:
                self.list.setCurrentRow(r)
        self.status.setText('Создан «%s»: %s. Нажмите «Сохранить базу».' % (name, '; '.join(rep)))

    def _replace_texture(self):
        idx = self.current_index()
        if idx is None:
            return
        d = self.db.row_dict(self.bid, idx)
        fig, tex = I.model_names(self.bid, d)
        if not tex:
            self.status.setText('У этого предмета нет модели/текстуры.'); return
        path, _ = QFileDialog.getOpenFileName(self, 'Текстура вместо «%s»' % tex, '',
                                              'Текстуры (*.png *.dds *.mmp);;PNG (*.png);;DDS (*.dds);;MMP (*.mmp)')
        if not path:
            return
        try:
            old = I.read_res(self.res / 'textures.res', tex)
            import mmp_parser
            w, h, _ = mmp_parser.parse(old).rgba_mip0()
            im = texture_io.load_image(path).resize((w, h), Image.LANCZOS)
            new_object.add_texture(str(self.res / 'textures.res'), tex[:-4], mmp_writer.write_mmp(im, 'argb8'))
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex); return
        self.lib = None
        self._select()
        shared = sum(1 for _i, r in self.rows if I.model_names(self.bid, r)[1] == tex)
        self.status.setText('Текстура «%s» заменена (копия — textures.res.bak).%s' % (
            tex, ' Её используют ещё %d предм. — они изменятся тоже; для отдельного вида сделайте «Новый предмет».'
            % (shared - 1) if shared > 1 else ''))

    def _export_texture(self):
        idx = self.current_index()
        if idx is None:
            return
        fig, tex = I.model_names(self.bid, self.db.row_dict(self.bid, idx))
        if not tex:
            self.status.setText('У этого предмета нет текстуры.'); return
        path, flt = QFileDialog.getSaveFileName(
            self, 'Сохранить текстуру «%s»' % tex, tex[:-4] + '.png',
            'PNG (*.png);;DDS (*.dds);;MMP (*.mmp);;Все три формата (имя без расширения)')
        if not path:
            return
        try:
            im = texture_io.mmp_to_image(I.read_res(self.res / 'textures.res', tex))
            if flt.startswith('Все три'):
                base = path.rsplit('.', 1)[0] if path.lower().endswith(('.png', '.dds', '.mmp')) else path
                texture_io.export_all(im, base)
                self.status.setText('Сохранено: %s.png, .dds, .mmp (%d×%d).' % (base, im.width, im.height))
            else:
                ext = {'PNG': '.png', 'DDS': '.dds', 'MMP': '.mmp'}[flt.split(' ')[0]]
                if not path.lower().endswith(ext):
                    path += ext
                n = texture_io.save_image(im, path)
                self.status.setText('Сохранено: %s (%d×%d, %d байт).' % (path, im.width, im.height, n))
        except Exception as ex:
            self.status.setText('Ошибка: %s' % ex)

    def _save(self):
        try:
            out = self.archive.save()
        except Exception as ex:
            QMessageBox.critical(self, 'Ошибка сохранения', str(ex)); return
        self.dirty = False
        self.status.setText('Сохранено: %s (.bak рядом при первой перезаписи).' % out)

    def closeEvent(self, e):
        if self.dirty and QMessageBox.question(
                self, 'Предметы', 'База изменена и не сохранена в database.res (автокопия есть). Закрыть?') != QMessageBox.Yes:
            e.ignore(); return
        e.accept()
