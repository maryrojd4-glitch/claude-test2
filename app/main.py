"""
Evil Islands Mod Maker — desktop app, steps 1-6 of the plan:
real-window application with a true 3D viewport showing real .mpr terrain
with real ground textures, orbit/pan/zoom camera, a top-view toggle for
precise placement, a whole zone's real objects (trees, buildings, etc.
from .mob) placed as real 3D models with their real in-game textures,
and now units/NPCs/monsters too -- assembled from their real multi-part
skeletal models (body, head, limbs, ...) in a static bind pose.

Run on Windows (or Linux/Mac) with:
    pip install -r requirements.txt
    python main.py

Next steps (not in this build yet): lights/triggers/sounds (still
skipped), unit animation, .mq quest
editing, writing changes back into the game database.
"""
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QLabel, QMainWindow, QMessageBox, QStatusBar,
    QToolBar,
)
from PySide6.QtGui import QAction

import db_store
import crashguard
import safesave
from db_editor import DbEditorDialog
from mq_editor import MqEditorDialog
from check_dialog import CheckDialog
from load_dialog import LoadDialog
from model_dialog import ModelDialog
from new_object_dialog import NewObjectDialog
import validator
from viewport import Viewport


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Evil Islands Mod Maker — новый объект из .obj (шаг 27)')
        self.resize(1280, 800)

        self.viewport = Viewport(self)
        self.setCentralWidget(self.viewport)
        self.viewport.statusChanged.connect(self._on_status)

        self._build_toolbar()
        self.setStatusBar(QStatusBar(self))
        self.statusBar().showMessage(
            'ЛКМ-клик — выбрать объект; ЛКМ-тяга — вращать камеру, ПКМ/СКМ — панорамировать, колесо — зум, T — вид сверху. '
            'Модель загружается в точку, куда сейчас смотрит камера.'
        )

    def _build_toolbar(self):
        bar = _ActionRecorder()

        open_action = QAction('Открыть карту (.mpr)...', self)
        open_action.triggered.connect(self._open_mpr)
        bar.addAction(open_action)

        open_mob_action = QAction('Открыть объекты зоны (.mob)...', self)
        open_mob_action.triggered.connect(self._open_mob)
        bar.addAction(open_mob_action)

        top_view_action = QAction('Вид сверху (T)', self)
        top_view_action.setCheckable(True)
        top_view_action.triggered.connect(lambda: self.viewport.toggle_top_view())
        bar.addAction(top_view_action)

        open_fig_action = QAction('Открыть одну 3D-модель (.fig)...', self)
        open_fig_action.triggered.connect(self._open_fig)
        bar.addAction(open_fig_action)

        bar.addSeparator()
        for text, slot in (
            ('Дублировать (Ctrl+D)', lambda: self.viewport.duplicate_selected()),
            ('Повернуть +15° (R)', lambda: self.viewport.rotate_selected(delta_deg=15.0)),
            ('Повернуть −15° (Shift+R)', lambda: self.viewport.rotate_selected(delta_deg=-15.0)),
            ('Повернуть на угол...', lambda: self._rotate_dialog()),
            ('Удалить (Del)', lambda: self.viewport.delete_selected()),
            ('Переместить сюда (M)', lambda: self.viewport.move_selected_to_target()),
        ):
            act = QAction(text, self)
            act.triggered.connect(slot)
            bar.addAction(act)
        markers_action = QAction('Свет/звуки/частицы', self)
        markers_action.setCheckable(True)
        markers_action.setChecked(True)
        markers_action.toggled.connect(lambda on: self.viewport.set_markers_visible(on))
        bar.addAction(markers_action)
        behavior_action = QAction('Поведение существа...', self)
        behavior_action.triggered.connect(lambda: self.viewport.edit_behavior(self))
        bar.addAction(behavior_action)
        load_action = QAction('Нагрузка зоны...', self)
        load_action.triggered.connect(lambda: LoadDialog(self.viewport, self).exec())
        model_action = QAction('Модели .obj (Blender)...', self)
        model_action.triggered.connect(lambda: ModelDialog(self.viewport, self).exec())
        anim_action = QAction('Анимация (просмотр)...', self)
        anim_action.triggered.connect(lambda: self.viewport.show_animation_dialog(self))
        bar.addAction(anim_action)
        bar.addAction(load_action)
        bar.addAction(model_action)
        newobj_action = QAction('Новый объект из .obj...', self)
        newobj_action.triggered.connect(lambda: NewObjectDialog(self.viewport, self).exec())
        bar.addAction(newobj_action)
        props_action = QAction('Свойства объекта...', self)
        props_action.triggered.connect(lambda: self.viewport.edit_properties(self))
        bar.addAction(props_action)
        params_action = QAction('Параметры выбранного...', self)
        params_action.triggered.connect(self._edit_marker_params)
        bar.addAction(params_action)
        create_action = QAction('Создать объект...', self)
        create_action.triggered.connect(self._create_object)
        bar.addAction(create_action)
        for mode, label in (('raise', 'Кисть: поднять'), ('lower', 'Кисть: опустить'),
                            ('smooth', 'Кисть: сгладить'), ('flatten', 'Кисть: выровнять')):
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, md=mode: self.viewport.set_terrain_mode(md))
            bar.addAction(a)
        water_action = QAction('Кисть: вода...', self)
        water_action.triggered.connect(self._open_water)
        bar.addAction(water_action)
        tile_action = QAction('Кисть: плитки...', self)
        tile_action.triggered.connect(self._open_tiles)
        bar.addAction(tile_action)
        unwater_action = QAction('Кисть: убрать воду', self)
        unwater_action.triggered.connect(lambda: self.viewport.set_terrain_mode('unwater'))
        bar.addAction(unwater_action)
        save_mpr_action = QAction('Сохранить рельеф (.mpr)', self)
        save_mpr_action.triggered.connect(self._save_mpr)
        bar.addAction(save_mpr_action)
        new_zone_action = QAction('Новая зона...', self)
        new_zone_action.triggered.connect(self._new_zone)
        bar.addAction(new_zone_action)
        bar.addSeparator()
        save_action = QAction('Сохранить .mob (Ctrl+S)', self)
        save_action.triggered.connect(self._save_mob)
        bar.addAction(save_action)
        save_as_action = QAction('Сохранить .mob как...', self)
        save_as_action.triggered.connect(self._save_mob_as)
        bar.addAction(save_as_action)
        bar.addSeparator()
        globe_action = QAction('Глобальная карта: границы...', self)
        globe_action.triggered.connect(self._open_globe)
        bar.addAction(globe_action)
        catalog_action = QAction('Зоны: подземелье и глобус...', self)
        catalog_action.triggered.connect(self._open_catalog)
        bar.addAction(catalog_action)
        menu_action = QAction('Зона главного меню', self)
        menu_action.triggered.connect(self._open_menu_zone)
        bar.addAction(menu_action)
        shelp_action = QAction('Справочник команд скриптов...', self)
        shelp_action.triggered.connect(self._open_script_help)
        bar.addAction(shelp_action)
        about_action = QAction('О программе и благодарности...', self)
        about_action.triggered.connect(self._open_about)
        bar.addAction(about_action)
        logdir_action = QAction('Папка журнала (если программа падает)...', self)
        logdir_action.triggered.connect(self._open_log_dir)
        bar.addAction(logdir_action)
        tod_action = QAction('Время суток...', self)
        tod_action.triggered.connect(self._open_daylight)
        bar.addAction(tod_action)
        filter_action = QAction('Фильтр объектов...', self)
        filter_action.triggered.connect(self._open_object_filter)
        bar.addAction(filter_action)
        mm_action = QAction('Мини-карта...', self)
        mm_action.triggered.connect(self._open_minimap)
        bar.addAction(mm_action)
        ai_action = QAction('Граф ИИ (проходимость)...', self)
        ai_action.triggered.connect(self._open_ai_graph)
        bar.addAction(ai_action)
        items_action = QAction('Предметы...', self)
        items_action.triggered.connect(self._open_items)
        bar.addAction(items_action)
        db_action = QAction('База данных (database.res)...', self)
        db_action.triggered.connect(self._open_db)
        bar.addAction(db_action)
        mq_action = QAction('Квест / брифинг (.mq)...', self)
        mq_action.triggered.connect(self._open_mq)
        bar.addAction(mq_action)
        for label, mode in (('Сделать вход...', 'entrance'), ('Сделать выход...', 'exit')):
            a = QAction(label, self)
            a.triggered.connect(lambda _=False, m=mode: self._open_exit(m))
            bar.addAction(a)
        pres_action = QAction('Присутствие НПС...', self)
        pres_action.triggered.connect(self._open_presence)
        bar.addAction(pres_action)
        fx_action = QAction('Эффекты и заклинания...', self)
        fx_action.triggered.connect(self._open_effects)
        bar.addAction(fx_action)
        avail_action = QAction('Когда доступен диалог...', self)
        avail_action.triggered.connect(self._open_availability)
        bar.addAction(avail_action)
        dlg_action = QAction('Диалоги (texts.res)...', self)
        dlg_action.triggered.connect(self._open_dialogs)
        bar.addAction(dlg_action)
        clone_bz_action = QAction('Клон брифинговой зоны...', self)
        clone_bz_action.triggered.connect(self._open_clone_bz)
        bar.addAction(clone_bz_action)
        quest_action = QAction('Квест (дойти до места)...', self)
        quest_action.triggered.connect(self._open_quest)
        bar.addAction(quest_action)
        check_action = QAction('Проверить мод', self)
        check_action.triggered.connect(self._check_mod)
        bar.addAction(check_action)
        bar.addSeparator()

        clear_fig_action = QAction('Убрать модели', self)
        clear_fig_action.triggered.connect(lambda: self.viewport.clear_figures())
        bar.addAction(clear_fig_action)
        self._arrange_actions(bar.actions)

    # Меню вместо одной длинной панели: ничего не прячется под «»». Порядок внутри меню --
    # по списку; пункт, которого нет в списке, попадёт в «Прочее» (ничего не теряется).
    _MENU_LAYOUT = (
        ('Файл', ('Открыть карту', 'Открыть объекты зоны', 'Открыть одну 3D-модель', '-',
                  'Сохранить рельеф', 'Сохранить .mob (', 'Сохранить .mob как', '-',
                  'Новая зона', 'Клон брифинговой зоны', 'Зона главного меню')),
        ('Объекты', ('Создать объект', 'Дублировать', 'Повернуть +15', 'Повернуть −15', 'Повернуть на угол', 'Удалить', 'Переместить сюда', '-',
                     'Свойства объекта', 'Параметры выбранного', 'Поведение существа', 'Присутствие НПС', '-',
                     'Новый объект из .obj', 'Модели .obj')),
        ('Ландшафт', ('Кисть: поднять', 'Кисть: опустить', 'Кисть: сгладить', 'Кисть: выровнять', '-',
                      'Кисть: плитки', 'Кисть: вода', 'Кисть: убрать воду')),
        ('Вид', ('Вид сверху', 'Время суток', 'Фильтр объектов', 'Свет/звуки/частицы', 'Убрать модели', '-', 'Анимация', 'Нагрузка зоны')),
        ('Карты и зоны', ('Глобальная карта', 'Зоны: подземелье', 'Мини-карта', 'Граф ИИ', '-', 'Сделать вход', 'Сделать выход')),
        ('Предметы и база', ('Предметы', 'База данных', 'Эффекты и заклинания')),
        ('Квесты и диалоги', ('Квест / брифинг', 'Квест (дойти', '-', 'Когда доступен диалог', 'Диалоги', 'Справочник команд', '-',
                              'Проверить мод')),
        ('Справка', ('О программе', 'Папка журнала')),
    )
    _TOOLBAR_SHORT = (('Открыть карту', 'Карта'), ('Открыть объекты зоны', 'Объекты'),
                      ('Вид сверху', 'Вид сверху'), ('Сохранить рельеф', 'Сохранить рельеф'),
                      ('Сохранить .mob (', 'Сохранить .mob'))

    def _arrange_actions(self, actions):
        left = list(actions)

        def take(prefix):
            for a in left:
                if a.text().startswith(prefix):
                    left.remove(a)
                    return a
            return None

        mb = self.menuBar()
        for title, items in self._MENU_LAYOUT:
            menu = mb.addMenu(title)
            for it in items:
                if it == '-':
                    menu.addSeparator()
                else:
                    a = take(it)
                    if a is not None:
                        menu.addAction(a)
        if left:
            menu = mb.addMenu('Прочее')
            for a in left:
                menu.addAction(a)
        # короткая панель только с самым частым: помещается в окно любой ширины
        bar = QToolBar('Главная', self)
        bar.setMovable(False)
        self.addToolBar(bar)
        for prefix, short in self._TOOLBAR_SHORT:
            for a in actions:
                if a.text().startswith(prefix):
                    b = QAction(short, self)
                    b.setCheckable(a.isCheckable())
                    b.setToolTip(a.text().replace('&', ''))
                    b.triggered.connect(a.trigger)
                    bar.addAction(b)
                    break

    def _open_mpr(self):
        path, _ = QFileDialog.getOpenFileName(
            self, 'Открыть рельеф', '', 'Evil Islands landscape (*.mpr)'
        )
        if not path:
            return
        self._load_zone(path)

    def _open_script_help(self):
        from script_help_dialog import ScriptHelpDialog
        self._shelp = ScriptHelpDialog(self)
        self._shelp.show()

    def _open_log_dir(self):
        import crashguard
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        d = crashguard.log_dir()
        QMessageBox.information(self, 'Журнал', 'Файлы журнала лежат в папке:\n%s\n\n'
                                'modmaker_trace.log — что программа делала перед падением;\n'
                                'modmaker_crash.log — аварийный отчёт; modmaker_error.log — ошибки.\n'
                                'Если программа упала, пришли эти файлы.' % d)
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def _open_about(self):
        from about_dialog import AboutDialog
        AboutDialog(self).exec()

    def _open_daylight(self):
        from daylight_dialog import DaylightDialog
        self._tod_dialog = DaylightDialog(self.viewport, self)
        self._tod_dialog.show()

    def _open_object_filter(self):
        if self.viewport.mob_doc is None:
            QMessageBox.information(self, 'Фильтр объектов', 'Сначала откройте объекты зоны (.mob).')
            return
        from object_filter_dialog import ObjectFilterDialog
        self._filter_dialog = ObjectFilterDialog(self.viewport, self)
        self._filter_dialog.show()

    def _open_minimap(self):
        if self.viewport.mob_doc is None:
            QMessageBox.information(self, 'Мини-карта', 'Сначала откройте объекты зоны (.mob) — по нему определяется зона.')
            return
        from minimap_dialog import MinimapDialog
        self._mm_dialog = MinimapDialog(self.viewport, self)
        self._mm_dialog.show()

    def _rotate_dialog(self):
        o = self.viewport.selected_obj
        if o is None:
            QMessageBox.information(self, 'Поворот', 'Сначала выберите объект (щёлкните по нему).')
            return
        from PySide6.QtWidgets import QInputDialog
        a, ok = QInputDialog.getDouble(self, 'Поворот объекта', 'Угол, градусы (0 = как в модели, против часовой сверху):',
                                       float(o.yaw_deg), -360.0, 360.0, 1)
        if ok:
            self.viewport.rotate_selected(yaw_deg=a)

    def _open_ai_graph(self):
        if self.viewport.mob_doc is None:
            QMessageBox.information(self, 'Граф ИИ', 'Сначала откройте объекты зоны (.mob) — граф лежит в нём.')
            return
        from ai_graph_dialog import AiGraphDialog
        self._ai_dialog = AiGraphDialog(self.viewport, self)
        self._ai_dialog.show()

    def _fail(self, title, what):
        """Видимое окно с причиной (и в журнал), а не строка внизу, которую легко не заметить."""
        import traceback
        tb = traceback.format_exc()
        has = tb.strip() != 'NoneType: None'
        crashguard.trace('%s: %s\n%s' % (title, what, tb if has else ''))
        QMessageBox.warning(self, title, what + ('\n\n' + tb[-1500:] if has else ''))

    def _open_menu_zone(self):
        """Зона главного меню: Maps/zonemainmenunew.mpr + .mob (имена зашиты в game.exe)."""
        game = None
        if self.viewport.mob_doc is not None:
            game = Path(self.viewport.mob_doc.path).parent.parent
        if game is None or not (game / 'Maps' / 'zonemainmenunew.mpr').is_file():
            d = QFileDialog.getExistingDirectory(self, 'Папка игры (где лежит Maps)')
            if not d:
                return
            game = Path(d)
        p = game / 'Maps' / 'zonemainmenunew.mpr'
        if not p.is_file():
            self._fail('Зона главного меню', 'В папке\n%s\nнет Maps/zonemainmenunew.mpr.\nВыбери папку, внутри которой лежит папка Maps (не саму Maps).' % game)
            return
        self._load_zone(str(p))
        cam = game / 'Camera' / 'mainmenu.cam'
        note = 'Камера меню (Camera/mainmenu.cam) не найдена.'
        try:
            import cam_file
            t, d, yaw, pitch = cam_file.viewport_params(cam_file.read_cam(str(cam))[0], down=22.0)
            v = self.viewport
            v.target, v.distance, v.yaw, v.pitch = t, d, yaw, pitch
            v.update()
            note = 'Вид из камеры меню (положение и направление из mainmenu.cam, наклон вниз 22 градуса подобран на глаз).'
        except Exception:
            pass
        self.statusBar().showMessage(
            'Зона главного меню. Работай с КОПИЕЙ игры; первая запись создаёт .bak. ' + note, 14000)

    def _load_zone(self, path):
        if self.viewport.mob_is_dirty() and not self._confirm_discard_mob():
            return
        if self.viewport.mpr_is_dirty() and not self._confirm_discard_mpr():
            return
        try:
            src = self._recovery_source(path)
            with crashguard.gc_paused():
                self.viewport.load_mpr(path, source_path=src)
            if src != path:
                self.statusBar().showMessage('Рельеф восстановлен из автосохранения. Сохрани рельеф кнопкой.', 10000)
        except Exception:
            self._fail('Ошибка загрузки зоны', path)
            return

        # Same zone usually has a matching .mob next to it (same base
        # name) -- load its objects automatically so opening a map is
        # one click, not two.
        mob_path = Path(path).with_suffix('.mob')
        if mob_path.is_file():
            try:
                self._load_mob(str(mob_path))
            except Exception as ex:
                self.statusBar().showMessage('Рельеф загружен, но объекты зоны — ошибка: %s' % ex, 8000)

    def _open_mob(self):
        path, _ = QFileDialog.getOpenFileName(
            self, 'Открыть объекты зоны', '', 'Evil Islands zone objects (*.mob)'
        )
        if path:
            try:
                self._load_mob(path)
            except Exception as ex:
                self.statusBar().showMessage('Ошибка загрузки объектов: %s' % ex, 8000)

    @staticmethod
    def _recovery_source(path):
        """If an autosave exists for `path`, asks whether to restore it.
        Returns the file to read from (autosave or the original)."""
        if not safesave.has_autosave(path):
            return path
        auto = safesave.autosave_path(path)
        import datetime
        when = datetime.datetime.fromtimestamp(Path(auto).stat().st_mtime).strftime('%d.%m.%Y %H:%M:%S')
        ans = QMessageBox.question(
            None, 'Найдено автосохранение',
            'Для %s есть автосохранение от %s (программа, видимо, закрылась неожиданно).\n\n'
            'Восстановить несохранённую работу?' % (Path(path).name, when))
        return auto if ans == QMessageBox.Yes else path

    def _load_mob(self, path):
        if self.viewport.mob_is_dirty() and not self._confirm_discard_mob():
            return
        src = self._recovery_source(path)
        self.viewport.load_mob_objects(src, limit=1500, real_path=path)
        if src != path:
            self.statusBar().showMessage('Восстановлено из автосохранения. Нажми Ctrl+S, чтобы сохранить по-настоящему.', 10000)

    def _confirm_discard_mob(self):
        box = QMessageBox.question(
            self, 'Не сохранено', 'В загруженной зоне есть несохранённые изменения. Сохранить?',
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if box == QMessageBox.Cancel:
            return False
        if box == QMessageBox.Save:
            try:
                self.viewport.save_mob()
            except Exception as ex:
                self.statusBar().showMessage('Ошибка сохранения: %s' % ex, 8000)
                return False
        return True

    def _confirm_discard_mpr(self):
        box = QMessageBox.question(
            self, 'Не сохранено', 'В рельефе есть несохранённые изменения. Сохранить?',
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if box == QMessageBox.Cancel:
            return False
        if box == QMessageBox.Save:
            try:
                self.viewport.save_mpr()
            except Exception as ex:
                self.statusBar().showMessage('Ошибка сохранения рельефа: %s' % ex, 8000)
                return False
        return True

    def _save_mpr(self):
        try:
            self.viewport.save_mpr()
        except Exception as ex:
            self.statusBar().showMessage('Ошибка сохранения рельефа: %s' % ex, 8000)

    def _new_zone(self):
        if self.viewport.mob_is_dirty() and not self._confirm_discard_mob():
            return
        if self.viewport.mpr_is_dirty() and not self._confirm_discard_mpr():
            return
        start = ''
        if self.viewport.terrain is not None and self.viewport.mpr_path:
            start = str(Path(self.viewport.mpr_path).parent)
        maps_dir = QFileDialog.getExistingDirectory(self, 'Папка Maps игры (куда положить новую зону)', start)
        if not maps_dir:
            return
        from new_zone_dialog import NewZoneDialog
        dlg = NewZoneDialog(maps_dir, self)
        if dlg.exec() != NewZoneDialog.Accepted:
            return
        try:
            written = dlg.create()
        except Exception as ex:
            QMessageBox.warning(self, 'Зона не создана', str(ex))
            return
        new_mpr = next(p for p in written if p.endswith('.mpr'))
        self.viewport.load_mpr(new_mpr)
        mob = new_mpr[:-4] + '.mob'
        try:
            self._load_mob(mob)
        except Exception as ex:
            self.statusBar().showMessage('Зона создана, но .mob не открылся: %s' % ex, 8000)
        self.statusBar().showMessage('Создана зона: %s' % ', '.join(Path(p).name for p in written), 12000)

    def closeEvent(self, e):
        if self.viewport.mob_is_dirty() and not self._confirm_discard_mob():
            e.ignore()
            return
        if self.viewport.mpr_is_dirty() and not self._confirm_discard_mpr():
            e.ignore()
            return
        super().closeEvent(e)

    def _check_mod(self):
        doc = self.viewport.mob_doc
        if doc is None:
            self.statusBar().showMessage('Сначала открой карту или объекты зоны (.mob)', 6000)
            return
        maps_dir = Path(doc.path).parent
        res_dir = maps_dir.parent / 'Res'
        res = str(res_dir) if res_dir.is_dir() else None
        issues, notes = [], []
        names = set()
        if res:
            for fn in ('database.res', 'databaselmp.res'):
                p = res_dir / fn
                if p.is_file():
                    try:
                        names |= validator.unit_names_from_db(db_store.DbArchive(str(p)))
                    except Exception as ex:
                        notes.append('%s не прочитана: %s' % (fn, ex))
        else:
            notes.append('Папка Res не найдена рядом с Maps — проверки моделей, текстур и юнитов пропущены.')
        issues += validator.validate_mob_doc(doc, res, names or None)
        try:
            issues += validator.validate_extra(doc.path)
            issues += validator.validate_scripts(doc.path)
        except Exception as ex:
            notes.append('доп. проверки (границы, AI-граф, скрипт) не выполнены: %s' % ex)
        for mq in sorted(maps_dir.glob('*.mq')):
            issues += validator.validate_mq_file(str(mq))
        header = 'Проверено: текущая зона (с несохранёнными правками) и все .mq в папке карты.'
        if notes:
            header += '\n' + ' '.join(notes)
        CheckDialog(issues, self, header).exec()

    def _open_mq(self):
        start = ''
        if self.viewport.mob_doc is not None:
            start = str(Path(self.viewport.mob_doc.path).parent)
        path, _ = QFileDialog.getOpenFileName(
            self, 'Открыть квест / брифинг', start, 'Quest script (*.mq)'
        )
        if not path:
            return
        try:
            src = self._recovery_source(path)
            self._mq_dialog = MqEditorDialog(path, self, source_path=src)
        except Exception as ex:
            self.statusBar().showMessage('Ошибка открытия квеста: %s' % ex, 8000)
            return
        self._mq_dialog.show()

    def _open_water(self):
        if self.viewport.terrain is None:
            self.statusBar().showMessage('Сначала откройте рельеф (.mpr)', 5000)
            return
        from water_dialog import WaterDialog
        self._water_dialog = WaterDialog(self.viewport, self)
        self._water_dialog.show()

    def _open_tiles(self):
        if self.viewport.terrain is None:
            self.statusBar().showMessage('Сначала откройте рельеф (.mpr)', 5000)
            return
        from tile_dialog import TileDialog
        self._tile_dialog = TileDialog(self.viewport, self)
        self._tile_dialog.show()

    def _open_globe(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала откройте любой .mob из папки игры (Maps)', 5000)
            return
        from globe_dialog import GlobeDialog
        game = Path(self.viewport.mob_doc.path).parent.parent
        self._globe_dialog = GlobeDialog(game, self)
        self._globe_dialog.show()

    def _open_catalog(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала откройте любой .mob из папки игры (Maps)', 5000)
            return
        from catalog_dialog import CatalogDialog
        self._catalog_dialog = CatalogDialog(self.viewport.mob_doc.path, self)
        self._catalog_dialog.show()

    def _open_items(self):
        from items_dialog import ItemsDialog
        if self.viewport.mob_doc is not None:
            game = Path(self.viewport.mob_doc.path).parent.parent
        else:
            d = QFileDialog.getExistingDirectory(self, 'Папка игры (внутри — Res и Maps)')
            if not d:
                return
            game = Path(d)
            if not (game / 'Res' / 'database.res').is_file():
                self._fail('Предметы', 'В папке\n%s\nнет Res/database.res.\nВыбери папку, внутри которой лежит Res.' % game)
                return
        try:
            self._items_dialog = ItemsDialog(game, self)
        except Exception:
            self._fail('Предметы', str(game))
            return
        self._items_dialog.show()

    def _open_effects(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала откройте любой .mob из папки игры (Maps)', 5000)
            return
        from effects_dialog import EffectsDialog
        game = Path(self.viewport.mob_doc.path).parent.parent
        try:
            self._fx_dialog = EffectsDialog(game, self)
        except Exception as ex:
            self.statusBar().showMessage('Эффекты: %s' % ex, 8000)
            return
        self._fx_dialog.show()

    def _open_availability(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала откройте зону (.mob)', 5000)
            return
        from availability_dialog import AvailabilityDialog
        self._avail_dialog = AvailabilityDialog(self.viewport, self, on_mob_changed=self._load_mob)
        self._avail_dialog.show()

    def _open_dialogs(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала откройте зону (.mob)', 5000)
            return
        mob = Path(self.viewport.mob_doc.path)
        texts = mob.parent.parent / 'Res' / 'texts.res'
        if not texts.is_file():
            self.statusBar().showMessage('Нет Res/texts.res рядом с Maps', 5000)
            return
        import npc_presence
        from dialogs_dialog import DialogsDialog
        try:
            names = [n for n, _ in npc_presence.unit_names(str(mob))]
        except Exception:
            names = []
        self._dialogs_dialog = DialogsDialog(texts, names, self)
        self._dialogs_dialog.show()

    def _open_presence(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала откройте зону (.mob)', 5000)
            return
        from presence_dialog import PresenceDialog
        self._presence_dialog = PresenceDialog(self.viewport, self, on_mob_changed=self._load_mob)
        self._presence_dialog.show()

    def _open_exit(self, mode):
        if self.viewport.mob_doc is None or self.viewport.terrain is None:
            self.statusBar().showMessage('Сначала откройте зону (.mpr и .mob)', 5000)
            return
        from exit_dialog import ExitDialog
        self._exit_dialog = ExitDialog(self.viewport, mode, self)
        self._exit_dialog.show()

    def _open_clone_bz(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала откройте любой .mob из папки игры (Maps)', 5000)
            return
        from clone_bz_dialog import CloneBzDialog
        game = Path(self.viewport.mob_doc.path).parent.parent
        self._clone_dialog = CloneBzDialog(game, self)
        self._clone_dialog.show()

    def _open_quest(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала откройте зону (.mob)', 5000)
            return
        from quest_dialog import QuestDialog
        self._quest_dialog = QuestDialog(self.viewport, self, on_mob_changed=self._load_mob)
        self._quest_dialog.show()

    def _open_db(self):
        start = ''
        if self.viewport.mob_doc is not None:
            cand = Path(self.viewport.mob_doc.path).parent.parent / 'Res' / 'database.res'
            if cand.is_file():
                start = str(cand)
        path, _ = QFileDialog.getOpenFileName(
            self, 'Открыть базу данных игры', start, 'Evil Islands database (database*.res);;Res (*.res)'
        )
        if not path:
            return
        import crashguard
        crashguard.trace('база: открываю %s' % path)
        try:
            src = self._recovery_source(path)
            with crashguard.gc_paused():
                self._db_dialog = DbEditorDialog(path, self, source_path=src)
            crashguard.trace('база: открыта')
        except Exception as ex:
            self.statusBar().showMessage('Ошибка открытия базы: %s' % ex, 8000)
            return
        self._db_dialog.show()

    def _edit_marker_params(self):
        info = self.viewport.selected_marker_info()
        if info is None:
            self.statusBar().showMessage('Выбери кликом источник света, звук или частицы', 6000)
            return
        kind, text = info
        prompts = {
            'light': 'Свет: R G B (каждое 0..1) и радиус (минус = тьма):',
            'sound': 'Звук: внутренний и внешний радиус:',
            'particle': 'Частицы: масштаб:',
        }
        new, ok = QInputDialog.getText(self, 'Параметры', prompts[kind], text=text)
        if not ok or new.strip() == text.strip():
            return
        try:
            self.viewport.apply_marker_params(new)
        except ValueError as ex:
            self.statusBar().showMessage('Не принято: %s' % ex, 8000)

    def _sound_names(self):
        mob = self.viewport.mob_doc
        if mob is None:
            return []
        p = Path(mob.path).resolve().parent.parent / 'Res' / 'sfx.res'
        if not p.is_file():
            return []
        try:
            from resfile import ResFile
            return list(ResFile(str(p)).get_filename_list())
        except Exception:
            return []

    def _create_object(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Сначала открой .mob зоны', 5000)
            return
        from create_dialog import CreateDialog
        dlg = CreateDialog(self, self._sound_names(), preview_fn=self.viewport.render_preview)
        if dlg.exec() != CreateDialog.Accepted:
            return
        try:
            kind, opts = dlg.result_spec()
            self.viewport.create_object(kind, opts)
        except Exception as ex:
            self.statusBar().showMessage('Не создано: %s' % ex, 8000)

    def _save_mob(self):
        try:
            self.viewport.save_mob()
        except Exception as ex:
            self.statusBar().showMessage('Ошибка сохранения: %s' % ex, 8000)

    def _save_mob_as(self):
        if self.viewport.mob_doc is None:
            self.statusBar().showMessage('Нет загруженного .mob', 5000)
            return
        path, _ = QFileDialog.getSaveFileName(
            self, 'Сохранить объекты зоны', self.viewport.mob_doc.path,
            'Evil Islands zone objects (*.mob)'
        )
        if path:
            try:
                self.viewport.save_mob(path)
            except Exception as ex:
                self.statusBar().showMessage('Ошибка сохранения: %s' % ex, 8000)

    def _open_fig(self):
        path, _ = QFileDialog.getOpenFileName(
            self, 'Открыть 3D-модель', '', 'Evil Islands model (*.fig)'
        )
        if path:
            try:
                self.viewport.load_fig(path)
            except Exception as ex:
                self.statusBar().showMessage('Ошибка загрузки модели: %s' % ex, 8000)

    def _on_status(self, text):
        self.statusBar().showMessage(text, 6000)


class _ActionRecorder:
    """Принимает addAction/addSeparator как панель, но только запоминает действия."""
    def __init__(self):
        self.actions = []

    def addAction(self, a):
        self.actions.append(a)

    def addSeparator(self):
        pass


def _log_dir():
    import crashguard
    return crashguard.log_dir()


def _log_dir_old():
    for d in (os.path.dirname(os.path.abspath(sys.argv[0])), os.path.expanduser('~'), os.getcwd()):
        try:
            t = os.path.join(d, '.w')
            open(t, 'w').close(); os.remove(t)
            return d
        except OSError:
            continue
    return os.getcwd()


def _install_excepthook():
    """Любая необработанная ошибка: в файл modmaker_error.log (рядом с программой) + окно с путём."""
    import traceback, datetime

    def hook(tp, val, tb):
        text = ''.join(traceback.format_exception(tp, val, tb))
        path = os.path.join(_log_dir(), 'modmaker_error.log')
        try:
            with open(path, 'a', encoding='utf-8') as f:
                f.write('=== %s ===\n%s\n' % (datetime.datetime.now().isoformat(timespec='seconds'), text))
        except OSError:
            pass
        try:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(None, 'Ошибка', 'Программа столкнулась с ошибкой, но продолжает работать.\n'
                                 'Текст записан в файл:\n%s\n\nПришли этот файл (или последние строки).\n\n%s'
                                 % (path, text[-600:]))
        except Exception:
            pass
    sys.excepthook = hook


def main():
    import crashguard
    crashguard.early_setup()
    app = QApplication(sys.argv)
    crashguard.late_setup()
    app._gc_timer = crashguard.setup_gc()
    _install_excepthook()
    win = MainWindow()
    win.show()

    # Optional: load a map straight from the command line, e.g.
    #   python main.py "C:\...\Maps\zonemainmenunew.mpr"
    if os.environ.get('MODMAKER_SELFTEST'):
        # used by the build check: window opens, bundled data files are present, then quit
        import eidb_schema
        eidb_schema.Schema()
        from PySide6.QtCore import QTimer
        gdir = os.environ.get('MODMAKER_SELFTEST_GAME')
        if gdir:
            # настоящая проверка собранной программы: открыть зону меню, предметы, кадр объёмного вида
            import traceback
            try:
                from pathlib import Path as _P
                win.show()
                win._load_zone(str(_P(gdir) / 'Maps' / 'zonemainmenunew.mpr'))
                assert win.viewport.terrain is not None, 'зона не загрузилась'
                assert win.viewport.mob_doc is not None, 'объекты зоны не загрузились'
                for _ in range(5):
                    app.processEvents()
                img = win.viewport.grab()
                assert not img.isNull()
                win._open_items()
                assert getattr(win, '_items_dialog', None) is not None, 'окно предметов не открылось'
                for _ in range(5):
                    app.processEvents()
                win._items_dialog.view.grab()
                print('SELFTEST GAME OK')
            except Exception:
                traceback.print_exc()
                print('SELFTEST GAME FAILED')
                sys.exit(3)
        QTimer.singleShot(1500, app.quit)
        code = app.exec()
        print('SELFTEST OK')
        sys.exit(code)
    if len(sys.argv) > 1:
        win.viewport.load_mpr(sys.argv[1])

    sys.exit(app.exec())


if __name__ == '__main__':
    main()
