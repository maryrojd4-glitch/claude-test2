"""Программный (без OpenGL) вид сверху для редактора карты.

SoftMixin подмешивается к Viewport (viewport.py), когда MODMAKER_GL не равен 1. Вся логика редактирования
(выбор, перенос, дублирование, сохранение, кисть рельефа) остаётся прежней; заменены только рисование
(QPainter), выбор мышью (по контуру объекта на карте) и управление камерой.

Север — вверх (ось y карты растёт вверх), ось x — вправо. distance = сколько мировых единиц по высоте окна.
Левая кнопка: клик = выбрать, перетаскивание = двигать карту (в режиме кисти — красить). Правая/средняя кнопка:
двигать карту. Колесо: масштаб к точке под курсором."""
import math

from PIL import Image, ImageChops
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import (QColor, QImage, QPainter, QPen, QBrush, QPolygonF, QPainterPath, QFont)

import mpr_parser
from soft3d import Soft3D
import terrain_edit
import unit_behavior


def _pil_qimage(img):
    img = img.convert('RGBA')
    w, h = img.size
    return QImage(img.tobytes(), w, h, 4 * w, QImage.Format_RGBA8888).copy()


KIND_COLORS = {
    'unit': (230, 70, 70), 'lever': (255, 220, 40), 'torch': (255, 150, 40), 'trap': (240, 60, 240),
    'object': (200, 200, 205), 'light': (255, 255, 150), 'sound': (60, 200, 255), 'particle': (255, 90, 230),
}
SECTOR = mpr_parser.N_VERTEX - 1          # 32 мировых единицы


class SoftMixin(Soft3D):
    # ---- кэш ландшафта --------------------------------------------------

    def _soft_init(self):
        if getattr(self, '_soft_ready', False):
            return
        self._soft_ready = True
        self._s3_init()
        self._sec_cache = {}        # (sx, sy) -> QImage
        self._ai_image = None
        self._ai_extent = None
        self.setMouseTracking(True)
        self.setMinimumSize(300, 200)

    def mark_sectors_dirty(self, keys=None):
        self._soft_init()
        if keys is None:
            self._sec_cache.clear()
            self._terr3 = {}
        else:
            for k in keys:
                self._sec_cache.pop(k, None)
            self._terr3 = {c: v for c, v in self._terr3.items() if c[0] not in set(keys)}
        self.update()

    def _sector_image(self, key):
        self._soft_init()
        img = self._sec_cache.get(key)
        if img is not None:
            return img
        mpr = self.terrain.mpr
        sec = mpr.sectors.get(key)
        if sec is None:
            return None
        n = mpr_parser.N_TILE
        entry = self.terrain.sectors_draw.get(key) or {}
        pil = entry.get('image')
        side = 128
        if pil is not None:
            base = pil.convert('RGB').resize((side, side), Image.BILINEAR)
        else:
            small = Image.new('RGB', (n, n))
            spx = small.load()
            for row in range(n):
                for col in range(n):
                    t = sec.land_tiles[row][col]
                    tt = terrain_edit.tile_type(mpr, t.texture, t.index)
                    c = mpr_parser.TILE_TYPE_COLORS[tt % len(mpr_parser.TILE_TYPE_COLORS)]
                    spx[col, n - 1 - row] = (int(c[0] * 255), int(c[1] * 255), int(c[2] * 255))
            base = small.resize((side, side), Image.NEAREST)
        # рельеф: высоты вершин -> светотень (свет с северо-запада), без numpy
        nv = mpr_parser.N_VERTEX
        hts = [[sec.land_vertices[ry][rx].world_z(mpr.max_z) for rx in range(nv)] for ry in range(nv)]

        def _d(get, i):
            if i == 0:
                return get(1) - get(0)
            if i == nv - 1:
                return get(nv - 1) - get(nv - 2)
            return (get(i + 1) - get(i - 1)) / 2.0
        shade = Image.new('L', (nv, nv))
        spx = shade.load()
        for ry in range(nv):
            for rx in range(nv):
                gy = _d(lambda k: hts[k][rx], ry)
                gx = _d(lambda k: hts[ry][k], rx)
                v = min(max(1.0 + 0.55 * (-gx + gy), 0.6), 1.4)
                spx[rx, nv - 1 - ry] = int((v - 0.6) / 0.8 * 255 + 0.5)
        sh = shade.resize((side, side), Image.BILINEAR)
        dark = base.point(lambda x: int(x * 0.6))
        lit = ImageChops.multiply(base, Image.merge('RGB', (sh, sh, sh))).point(lambda x: int(x * 0.8))
        rgb = ImageChops.add(dark, lit)
        # вода
        if getattr(sec, 'has_water', False):
            px = side // n
            for row in range(n):
                for col in range(n):
                    m = sec.water_material[row][col]
                    if m < 0 or m >= len(mpr.materials):
                        continue
                    mat = mpr.materials[m]
                    wc = [mat[1], mat[2], mat[3]]
                    if max(wc) <= 1.0:
                        wc = [c * 255 for c in wc]
                    box = (col * px, (n - 1 - row) * px, col * px + px, (n - 1 - row) * px + px)
                    tint = Image.new('RGB', (px, px), tuple(int(min(max(c, 0), 255)) for c in wc))
                    rgb.paste(Image.blend(rgb.crop(box), tint, 0.6), box)
        img = _pil_qimage(rgb)
        self._sec_cache[key] = img
        return img

    # ---- преобразование координат --------------------------------------

    def _scale(self):
        return max(self.height(), 1) / max(self.distance, 1.0)

    def _w2s(self, wx, wy):
        s = self._scale()
        return (self.width() / 2.0 + (wx - self.target[0]) * s,
                self.height() / 2.0 - (wy - self.target[2]) * s)

    def _s2w(self, px, py):
        s = self._scale()
        return (self.target[0] + (px - self.width() / 2.0) / s,
                self.target[2] - (py - self.height() / 2.0) / s)

    # ---- рисование ----------------------------------------------------

    def paintEvent(self, ev):
        self._soft_init()
        p = QPainter(self)
        try:
            self._soft_paint(p)
        except Exception as ex:                  # сбой рисования не должен ронять программу
            if not getattr(self, '_paint_failed', False):
                self._paint_failed = True
                import traceback
                traceback.print_exc()
                self.statusChanged.emit('Ошибка рисования: %s (подробности в консоли)' % ex.__class__.__name__)
        finally:
            p.end()

    def _soft_paint(self, p):
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(40, 48, 58))
        if self.terrain is None and self.figures and self.is_3d():
            self._paint3d(p)         # просмотр одной модели (предметы): без карты
            return
        if self.terrain is None:
            p.setPen(QColor(200, 200, 200))
            p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, 'Откройте карту (.mpr)')
            return
        if self.is_3d():
            self._paint3d(p)
            return
        mpr = self.terrain.mpr
        s = self._scale()
        wx0, wy1 = self._s2w(0, 0)
        wx1, wy0 = self._s2w(w, h)
        p.setRenderHint(QPainter.SmoothPixmapTransform, s < 4)
        sx0 = max(0, int(math.floor(wx0 / SECTOR)))
        sx1 = min(mpr.n_x_sector - 1, int(math.floor(wx1 / SECTOR)))
        sy0 = max(0, int(math.floor(wy0 / SECTOR)))
        sy1 = min(mpr.n_y_sector - 1, int(math.floor(wy1 / SECTOR)))
        for sy in range(sy0, sy1 + 1):
            for sx in range(sx0, sx1 + 1):
                img = self._sector_image((sx, sy))
                if img is None:
                    continue
                ax, ay = self._w2s(sx * SECTOR, (sy + 1) * SECTOR)
                p.drawImage(QRectF(ax, ay, SECTOR * s + 0.6, SECTOR * s + 0.6), img)
        # рамка карты и границы секторов
        p.setRenderHint(QPainter.Antialiasing, True)
        if s >= 2.0:
            p.setPen(QPen(QColor(255, 255, 255, 40), 1))
            for sx in range(sx0, sx1 + 2):
                a = self._w2s(sx * SECTOR, 0)[0]
                p.drawLine(QPointF(a, 0), QPointF(a, h))
            for sy in range(sy0, sy1 + 2):
                b = self._w2s(0, sy * SECTOR)[1]
                p.drawLine(QPointF(0, b), QPointF(w, b))
        self._paint_ai(p)
        self._paint_exits(p)
        self._paint_objects(p, (wx0, wy0, wx1, wy1))
        self._paint_patrols(p)
        if self.terrain_mode and self._hover is not None:
            cx, cy = self._w2s(*self._hover)
            r = self.brush_radius * s
            p.setPen(QPen(QColor(255, 230, 30), 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QColor(255, 255, 255, 200))
        p.setFont(QFont('Sans', 8))
        p.drawText(8, h - 8, 'Вид сверху (север вверху) · масштаб %.1f px/ед · колесо — масштаб, '
                             'перетаскивание — двигать, клик — выбрать' % s)

    def _paint_ai(self, p):
        if self._ai_image is None:
            return
        hh, ww = self._ai_extent
        x0, y1 = self._w2s(0, hh * 4.0)
        x1, y0 = self._w2s(ww * 4.0, 0)
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawImage(QRectF(x0, y1, x1 - x0, y0 - y1), self._ai_image)

    def _paint_exits(self, p):
        for label, kind, x1, y1, x2, y2 in (getattr(self, 'zone_exits', None) or []):
            col = QColor(50, 230, 50) if kind == 'deploy' else QColor(255, 140, 25)
            ax, ay = self._w2s(min(x1, x2), max(y1, y2))
            bx, by = self._w2s(max(x1, x2), min(y1, y2))
            fill = QColor(col)
            fill.setAlpha(70)
            p.setBrush(QBrush(fill))
            p.setPen(QPen(col, 2))
            p.drawRect(QRectF(ax, ay, bx - ax, by - ay))
            p.setPen(col)
            p.drawText(QPointF(ax + 3, ay + 13), str(label))

    @staticmethod
    def _inst_bb(inst):
        bb = getattr(inst, '_soft_bb', None)
        if bb is None:
            if inst.positions:
                xs = [p[0] for p in inst.positions]
                ys = [p[1] for p in inst.positions]
                bb = (float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))
            else:
                bb = (-0.3, -0.3, 0.3, 0.3)
            inst._soft_bb = bb
        return bb

    def _inst_poly(self, inst):
        """Контур объекта на карте: повёрнутый прямоугольник габарита детали -> 4 точки мира."""
        x0, y0, x1, y1 = self._inst_bb(inst)
        a = math.radians(inst.yaw_deg)
        ca, sa = math.cos(a), math.sin(a)
        pts = []
        for vx, vz in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):      # модель (x, y) -> вид (vx, vz)
            pts.append((inst.x + vx * ca + vz * sa, inst.z + (-vx * sa + vz * ca)))
        return pts

    def _paint_objects(self, p, view):
        wx0, wy0, wx1, wy1 = view
        s = self._scale()
        visible = []
        for inst in self.figures:
            if getattr(inst, 'hidden', False):
                continue
            if hasattr(inst, 'positions'):
                visible.append(inst)
            else:
                visible.append(inst)
        figs = [i for i in visible if hasattr(i, 'positions')]
        marks = [i for i in visible if not hasattr(i, 'positions')]
        draw_mesh = s >= 8.0
        n_vis = 0
        polys = []
        for inst in figs:
            pts = self._inst_poly(inst)
            xs = [q[0] for q in pts]
            ys = [q[1] for q in pts]
            if max(xs) < wx0 or min(xs) > wx1 or max(ys) < wy0 or min(ys) > wy1:
                continue
            polys.append((inst, pts))
        n_vis = len(polys)
        for inst, pts in polys:
            o = inst.scene_obj
            kind = o.kind if o is not None else 'object'
            r, g, b = KIND_COLORS.get(kind, (200, 200, 205))
            if (inst.part_name or '').lower().startswith('door'):
                r, g, b = 80, 220, 255
            poly = QPolygonF([QPointF(*self._w2s(x, y)) for x, y in pts])
            if inst.selected:
                p.setBrush(QBrush(QColor(255, 240, 40, 120)))
                p.setPen(QPen(QColor(255, 240, 40), 2.5))
            else:
                p.setBrush(QBrush(QColor(r, g, b, 70)))
                p.setPen(QPen(QColor(r, g, b, 210), 1))
            p.drawPolygon(poly)
            if inst.selected or (draw_mesh and n_vis <= 80):
                self._paint_mesh(p, inst, QColor(255, 240, 40) if inst.selected else QColor(r, g, b, 150))
        for inst in marks:
            x, y = self._w2s(inst.x, inst.z)
            if x < -50 or y < -50 or x > self.width() + 50 or y > self.height() + 50:
                continue
            cr, cg, cb = inst.color()
            col = QColor(int(cr * 255), int(cg * 255), int(cb * 255))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 150), 1))
            for rad in inst.rings:
                p.drawEllipse(QPointF(x, y), rad * s, rad * s)
            for ax, _ay, az, rad in inst.area_rings:
                ax_, ay_ = self._w2s(ax, az)
                p.drawEllipse(QPointF(ax_, ay_), rad * s, rad * s)
            d = 6.0
            p.setBrush(QBrush(col))
            p.setPen(QPen(QColor(0, 0, 0, 200) if not inst.selected else QColor(255, 240, 40), 2 if inst.selected else 1))
            p.drawPolygon(QPolygonF([QPointF(x, y - d), QPointF(x + d, y), QPointF(x, y + d), QPointF(x - d, y)]))

    def _paint_mesh(self, p, inst, color):
        if not inst.positions or not inst.triangles:
            return
        a = getattr(inst, '_soft_pos', None)
        if a is None:
            a = [(float(q[0]), float(q[1])) for q in inst.positions]
            flat = [int(i) for t in inst.triangles for i in (t if isinstance(t, (tuple, list)) else (t,))]
            inst._soft_pos = a
            inst._soft_tri = [tuple(flat[i:i + 3]) for i in range(0, len(flat) - 2, 3)]
        tri = inst._soft_tri
        ang = math.radians(inst.yaw_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        s = self._scale()
        cx, cy = self.width() / 2.0, self.height() / 2.0
        tx, tz = self.target[0], self.target[2]
        sx, sy = [], []
        for ax_, ay_ in a:
            wx = inst.x + ax_ * ca + ay_ * sa
            wy = inst.z + (-ax_ * sa + ay_ * ca)
            sx.append(cx + (wx - tx) * s)
            sy.append(cy - (wy - tz) * s)
        path = QPainterPath()
        for i, j, k in tri[:4000]:
            path.moveTo(sx[i], sy[i])
            path.lineTo(sx[j], sy[j])
            path.lineTo(sx[k], sy[k])
            path.lineTo(sx[i], sy[i])
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color, 1))
        p.drawPath(path)

    def _paint_patrols(self, p):
        o = self.selected_obj
        if o is None or o.kind != 'unit' or o.field is None:
            return
        for i, slot in enumerate(unit_behavior.slots(o.field)):
            pts = unit_behavior.read_slot(slot)['points']
            if not pts:
                continue
            c = self.PATROL_COLORS[i % 5]
            col = QColor(int(c[0] * 255), int(c[1] * 255), int(c[2] * 255))
            p.setPen(QPen(col, 2))
            sp = [QPointF(*self._w2s(x, y)) for x, y, _z in pts]
            p.drawPolyline(QPolygonF(sp))
            p.setBrush(QBrush(col))
            for q in sp:
                p.drawEllipse(q, 3.5, 3.5)

    # ---- картинка модели для списка «Создать объект» ------------------------------
    def render_preview(self, kind, name, size=260):
        """QImage с моделью шаблона/существа (объёмный вид, с текстурой) или None, если модель не найти."""
        import types
        import mob_catalog
        from PySide6.QtGui import QImage as _QI
        cache = self.__dict__.setdefault('_prev_cache', {})
        key = (kind, name, size)
        if key in cache:
            return cache[key]
        info = (mob_catalog.UNITS if kind == 'unit' else mob_catalog.OBJECTS).get(name)
        img = None
        if info is not None and getattr(self, '_figures_res_path', None):
            try:
                from resfile import ResFile
                import viewport as V
                obj = types.SimpleNamespace(template=info.get('template') if kind == 'unit' else name, body_parts=[],
                                            primary_texture=info.get('prim'), secondary_texture=info.get('sec'))
                res = ResFile(str(self._figures_res_path))
                try:
                    parts = self._resolve_mesh_parts(obj, res)
                finally:
                    res.close()
                if parts:
                    view = self.__dict__.get('_prev_view')
                    if view is None:
                        view = type(self)()
                        self._prev_view = view
                    view.resize(size, size)
                    view.obj_textures = self.obj_textures
                    view.terrain = None
                    view.figures = []
                    lo = [1e9, 1e9, 1e9]
                    hi = [-1e9, -1e9, -1e9]
                    for positions, normals, uvs, tris, tnum, part_name, bake in parts:
                        ti = 0 if (tnum - 1) > 1 or (tnum - 1) < 0 else tnum - 1
                        tex = obj.secondary_texture if ti == 1 else obj.primary_texture
                        tex = tex or obj.primary_texture or obj.secondary_texture
                        inst = V.FigureInstance(positions, normals, tris, 0.0, 0.0, 0.0, uvs=uvs, texture_name=tex,
                                                texture_library=self.obj_textures, bake_offset=bake, part_name=part_name)
                        view.figures.append(inst)
                        (cx, cy, cz), rad = inst.world_bounds()
                        for k, c in enumerate((cx, cy, cz)):
                            lo[k] = min(lo[k], c - rad)
                            hi[k] = max(hi[k], c + rad)
                    view.target = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2]
                    span = max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2], 0.3)
                    view.distance = span * 1.15
                    view._s3_init()
                    view.view_pitch, view.view_yaw = 28.0, 215.0
                    view._interacting = False
                    view._no_hint = True
                    img = view.grab().toImage()
            except Exception:
                img = None
        cache[key] = img
        return img

    # ---- AI-граф и зоны -------------------------------------------------

    def set_ai_overlay(self, rgba, alpha=0.45):
        self._soft_init()
        if rgba is None:
            self._ai_image = None
        else:
            # rgba — массив numpy от ai_overlay (он уже импортирован там); здесь numpy не импортируем
            a = (rgba.clip(0.0, 1.0) * 255.0).astype('float32')
            a[..., 3] *= alpha
            self._ai_extent = a.shape[:2]
            a = a[::-1].astype('uint8')
            h, w = a.shape[:2]
            self._ai_image = QImage(a.tobytes(), w, h, 4 * w, QImage.Format_RGBA8888).copy()
        self._ai_overlay = None if rgba is None else (rgba, alpha)
        self.update()

    def grabFramebuffer(self):
        """Совместимость со старым GL-виджетом (тесты, миникарта): снимок окна."""
        return self.grab().toImage()

    # ---- камера -----------------------------------------------------------

    def _release_gl_lists(self, terrain_too=False):
        if terrain_too:
            self.mark_sectors_dirty()

    def load_mpr(self, path, textures_res_path=None, source_path=None):
        self._soft_init()
        self._sec_cache.clear()
        super().load_mpr(path, textures_res_path, source_path)
        self._sec_cache.clear()
        if self.terrain is not None:
            self.terrain.on_change = self.mark_sectors_dirty
        self.update()

    # ---- выбор мышью ---------------------------------------------------------

    def _pick_ray(self, pos):
        wx, wy = self._s2w(pos.x(), pos.y())
        return (wx, 5000.0, wy), (0.0, -1.0, 0.0)

    def _terrain_hit(self, pos):
        if self.terrain is None:
            return None
        if self.is_3d():
            return self._terrain_hit3(pos)
        mpr = self.terrain.mpr
        wx, wy = self._s2w(pos.x(), pos.y())
        if not (0 <= wx <= mpr.world_w and 0 <= wy <= mpr.world_h):
            return None
        return wx, wy, self.terrain.height_at_world(wx, wy)

    @staticmethod
    def _in_poly(pts, x, y):
        inside = False
        n = len(pts)
        for i in range(n):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % n]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-9) + x1:
                inside = not inside
        return inside

    def _pick_instance(self, pos):
        if self.is_3d():
            return self._pick_instance3(pos)
        wx, wy = self._s2w(pos.x(), pos.y())
        s = self._scale()
        tol = 8.0 / s                           # 8 пикселей: маркеры и тонкие детали
        best, best_area = None, None
        near, near_d = None, None
        for inst in self.figures:
            if getattr(inst, 'hidden', False):
                continue
            if hasattr(inst, 'positions'):
                pts = self._inst_poly(inst)
                if self._in_poly(pts, wx, wy):
                    xs = [q[0] for q in pts]
                    ys = [q[1] for q in pts]
                    area = (max(xs) - min(xs)) * (max(ys) - min(ys))
                    if best_area is None or area < best_area:
                        best, best_area = inst, area
                    continue
                cx = sum(q[0] for q in pts) / 4.0
                cy = sum(q[1] for q in pts) / 4.0
            else:
                cx, cy = inst.x, inst.z
            d = math.hypot(cx - wx, cy - wy)
            if d <= tol and (near_d is None or d < near_d):
                near, near_d = inst, d
        # маркер (свет, звук, ...) рядом с курсором важнее большого контура под ним
        if near is not None and not hasattr(near, 'positions'):
            return near
        return best or near

    # ---- мышь -------------------------------------------------------------------

    def mousePressEvent(self, event):
        self._last_pos = event.position().toPoint()
        self._press_pos = self._last_pos
        if event.button() == Qt.LeftButton:
            if self.terrain_mode and not (event.modifiers() & Qt.ControlModifier):
                self._painting = True
                self._paint_at(self._last_pos)
            else:
                self._dragging_rotate = True        # здесь: «тянем карту левой кнопкой»
                self._interacting = True
        elif event.button() == Qt.RightButton and self.is_3d():
            self._dragging_orbit = True
            self._interacting = True
        elif event.button() in (Qt.RightButton, Qt.MiddleButton):
            self._dragging_pan = True
            self._interacting = True
        self.setFocus()

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        dx = pos.x() - self._last_pos.x()
        dy = pos.y() - self._last_pos.y()
        self._last_pos = pos
        if self._painting:
            self._paint_at(pos)
        elif getattr(self, '_dragging_orbit', False):
            self._orbit3(dx, dy)
            self.update()
        elif self.is_3d() and (self._dragging_pan or (self._dragging_rotate and
                                                      (pos - self._press_pos).manhattanLength() > 4)):
            self._pan3(dx, dy)
            self.update()
        elif self._dragging_pan or (self._dragging_rotate and
                                    (pos - self._press_pos).manhattanLength() > 4):
            s = self._scale()
            self.target[0] -= dx / s
            self.target[2] += dy / s
            self.update()
        else:
            hit = self._terrain_hit(pos)
            if self.terrain_mode:
                self._hover = (hit[0], hit[1]) if hit else None
                self.update()
            if hit is not None:
                self.statusChanged.emit('x=%.1f  y=%.1f  высота=%.2f' % hit)

    def mouseReleaseEvent(self, event):
        if getattr(self, '_interacting', False):
            self._interacting = False
            self.update()
        if event.button() == Qt.LeftButton and self._painting:
            self._painting = False
            self._after_stroke()
            return
        if event.button() == Qt.LeftButton:
            self._dragging_rotate = False
            pos = event.position().toPoint()
            if (pos - self._press_pos).manhattanLength() <= 4:
                self._handle_click(pos)
        elif event.button() in (Qt.RightButton, Qt.MiddleButton):
            self._dragging_pan = False
            self._dragging_orbit = False

    def wheelEvent(self, event):
        if self.is_3d():
            factor = 0.85 if event.angleDelta().y() > 0 else 1.0 / 0.85
            self.distance = max(6.0 if self.terrain is not None else 0.2, min(3000.0, self.distance * factor))
            self.update()
            return
        pos = event.position()
        before = self._s2w(pos.x(), pos.y())
        factor = 0.85 if event.angleDelta().y() > 0 else 1.0 / 0.85
        self.distance = max(8.0, min(3000.0, self.distance * factor))
        after = self._s2w(pos.x(), pos.y())
        self.target[0] += before[0] - after[0]
        self.target[2] += before[1] - after[1]
        self.update()
