"""Объёмный вид без OpenGL: ортогональная камера с поворотом и наклоном, всё рисует QPainter.

Ландшафт - квадраты по клеткам (цвет берётся из запечённой картинки сектора), объекты - настоящие треугольники
моделей с простым освещением и средним цветом текстуры; всё сортируется «от дальнего к ближнему» (алгоритм
художника). Медленнее OpenGL, но не требует видеокарты и не роняет программу.

Система координат карты: X - восток, Y - север, H - высота. В виджете объекты хранят x, y(высота), z(= карта Y).
Камера: view_yaw - поворот карты вокруг вертикали (0 - север вверху), view_pitch - наклон (90 - строго сверху).
"""
import math

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QBrush, QPen, QPolygonF, QPainterPath, QPainter, QImage, QTransform

import mpr_parser

SECTOR = mpr_parser.N_VERTEX - 1          # 32 единицы
N_TILE = mpr_parser.N_TILE
TRI_BUDGET = 70000                         # сколько треугольников моделей рисовать за кадр
_LIGHT = (-0.35, 0.80, -0.45)              # (X, H, Y): свет сверху и немного с запада-юга
_ln = math.sqrt(sum(c * c for c in _LIGHT))
LIGHT = tuple(c / _ln for c in _LIGHT)

KIND_BASE = {'unit': (230, 90, 90), 'lever': (255, 220, 60), 'torch': (255, 160, 60), 'trap': (240, 80, 240),
             'object': (190, 190, 195)}


def flat_triangles(inst):
    """[(i, j, k), ...] индексы вершин (в кэше экземпляра)."""
    tri = getattr(inst, '_soft_tri', None)
    if tri is None:
        flat = [int(i) for t in inst.triangles for i in (t if isinstance(t, (tuple, list)) else (t,))]
        tri = [tuple(flat[i:i + 3]) for i in range(0, len(flat) - 2, 3)]
        inst._soft_tri = tri
    return tri


class Soft3D:
    # ---- состояние ----------------------------------------------------------------

    def _s3_init(self):
        if getattr(self, '_s3_ready', False):
            return
        self._s3_ready = True
        self.view_pitch = 52.0
        self.view_yaw = 0.0
        self._terr3 = {}        # (сектор, шаг) -> [(углы, (r,g,b)), ...]
        self._texcol = {}       # имя текстуры -> (r,g,b) средний цвет
        self._pens = {}         # (r,g,b) -> (QPen, QBrush)

    def is_3d(self):
        self._s3_init()
        return getattr(self, 'view_pitch', 90.0) < 89.0

    def _cam(self):
        th = math.radians(self.view_pitch)
        ps = math.radians(self.view_yaw)
        return math.cos(ps), math.sin(ps), math.sin(th), math.cos(th)

    def _proj(self, X, H, Y, cam=None):
        """(экранный x, экранный y, глубина): чем больше глубина, тем ближе к камере."""
        cps, sps, sth, cth = cam or self._cam()
        s = self._scale()
        dX, dY, dH = X - self.target[0], Y - self.target[2], H - self.target[1]
        rx = dX * cps + dY * sps
        ry = -dX * sps + dY * cps
        return (self.width() / 2.0 + rx * s, self.height() / 2.0 - (ry * sth + dH * cth) * s, -ry * cth + dH * sth)

    def _brush_for(self, rgb):
        e = self._pens.get(rgb)
        if e is None:
            col = QColor(*rgb)
            e = (QPen(col, 0.8), QBrush(col))
            self._pens[rgb] = e
        return e

    def toggle_top_view(self):
        self._soft_init()
        if self.is_3d():
            self.view_pitch, self.view_yaw = 90.0, 0.0
            self.statusChanged.emit('Вид сверху')
        else:
            self.view_pitch, self.view_yaw = 52.0, 0.0
            self._sync_target_height()
            self.statusChanged.emit('Объёмный вид: правая кнопка — вращать и наклонять, левая/средняя — двигать')
        self.update()

    def _sync_target_height(self):
        if self.terrain is not None:
            try:
                self.target[1] = self.terrain.height_at_world(self.target[0], self.target[2])
            except Exception:
                pass

    # ---- ландшафт ----------------------------------------------------------------

    def _terrain_step(self):
        d = self.distance
        return 1 if d <= 60 else 2 if d <= 160 else 4 if d <= 400 else 8

    def _terr_cells(self, key, step):
        ck = (key, step)
        cells = self._terr3.get(ck)
        if cells is not None:
            return cells
        img = self._sector_image(key)
        if img is None:
            return []
        ter = self.terrain
        sx, sy = key
        cells = []
        side = 2 * step
        n = N_TILE // step
        for row in range(n):
            for col in range(n):
                x0 = sx * SECTOR + col * side
                y0 = sy * SECTOR + row * side
                x1, y1 = x0 + side, y0 + side
                c = ((x0, ter._height_at(x0, y0), y0), (x1, ter._height_at(x1, y0), y0),
                     (x1, ter._height_at(x1, y1), y1), (x0, ter._height_at(x0, y1), y1))
                px = min(127, int((col + 0.5) * step * 8))
                py = min(127, max(0, 127 - int((row + 0.5) * step * 8)))
                q = img.pixelColor(px, py)
                cells.append((c, (q.red(), q.green(), q.blue())))
        self._terr3[ck] = cells
        return cells

    def _visible_radius(self):
        aspect = self.width() / float(max(self.height(), 1))
        sth = max(math.sin(math.radians(self.view_pitch)), 0.25)
        return 0.5 * math.hypot(self.distance * aspect, self.distance / sth) + SECTOR * 0.75

    # ---- объекты -------------------------------------------------------------------

    def _tex_color(self, inst):
        lib = getattr(inst, 'texture_library', None)
        name = getattr(inst, 'texture_name', '')
        if lib is not None and name:
            col = self._texcol.get(name.lower())
            if col is None:
                try:
                    img = lib.image_for(name)
                    if img is not None:
                        from PIL import Image
                        px = img.convert('RGB').resize((1, 1), Image.BOX).getpixel((0, 0))
                        col = (int(px[0]), int(px[1]), int(px[2]))
                except Exception:
                    col = None
                self._texcol[name.lower()] = col or (0, 0, 0)
                col = self._texcol[name.lower()]
            if col != (0, 0, 0):
                return col
        c = getattr(inst, 'color', (0.75, 0.70, 0.60))
        return (int(c[0] * 255), int(c[1] * 255), int(c[2] * 255))

    def _s3_inst(self, inst):
        """Мировые вершины и треугольники с готовым цветом (кэш, пересчитывается при сдвиге/повороте)."""
        key = (inst.x, inst.y, inst.z, inst.yaw_deg, len(inst.positions), inst.selected)
        c = getattr(inst, '_s3', None)
        if c is not None and c[0] == key:
            return c[1], c[2]
        ang = math.radians(inst.yaw_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        verts = []
        for q in inst.positions:
            vx, vy, vz = q[0], q[2], q[1]       # модель Z-вверх -> (X, H, Y)
            verts.append((inst.x + vx * ca + vz * sa, inst.y + vy, inst.z + (-vx * sa + vz * ca)))
        base = self._tex_color(inst)
        if inst.selected:
            base = ((base[0] + 255) // 2, (base[1] + 240) // 2, (base[2] + 40) // 2)
        tris = []
        lx, lh, ly = LIGHT
        for i, j, k in flat_triangles(inst):
            if i >= len(verts) or j >= len(verts) or k >= len(verts):
                continue
            a, b, c2 = verts[i], verts[j], verts[k]
            ux, uh, uy = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            wx, wh, wy = c2[0] - a[0], c2[1] - a[1], c2[2] - a[2]
            nx, nh, ny = uh * wy - uy * wh, uy * wx - ux * wy, ux * wh - uh * wx
            ln = math.sqrt(nx * nx + nh * nh + ny * ny)
            sh = 0.42 + 0.58 * abs(nx * lx + nh * lh + ny * ly) / ln if ln > 1e-12 else 0.7
            rgb = (min(255, int(base[0] * sh)), min(255, int(base[1] * sh)), min(255, int(base[2] * sh)))
            tris.append((i, j, k, (rgb[0] >> 2 << 2, rgb[1] >> 2 << 2, rgb[2] >> 2 << 2), sh))
        inst._s3 = (key, verts, tris)
        return verts, tris

    # ---- рисование -----------------------------------------------------------------

    def _paint3d(self, p):
        w, h = self.width(), self.height()
        ter = self.terrain
        mpr = ter.mpr if ter is not None else None
        self._sync_target_height()
        cam = self._cam()
        cps, sps, sth, cth = cam
        s = self._scale()
        W2, H2 = w / 2.0, h / 2.0
        tx, tz, th_ = self.target[0], self.target[2], self.target[1]
        R = self._visible_radius()
        step = self._terrain_step()
        fast = getattr(self, '_interacting', False)      # пока тянем мышью - упрощённая картинка, чтобы не тормозило
        if fast:
            step = min(8, step * 2)

        def proj(X, H, Y):
            dX, dY, dH = X - tx, Y - tz, H - th_
            ry = -dX * sps + dY * cps
            return (W2 + (dX * cps + dY * sps) * s, H2 - (ry * sth + dH * cth) * s, -ry * cth + dH * sth)

        # --- ландшафт
        cells = []
        sx0 = max(0, int((tx - R) // SECTOR))
        sx1 = min(mpr.n_x_sector - 1, int((tx + R) // SECTOR)) if mpr else -1
        sy0 = max(0, int((tz - R) // SECTOR))
        sy1 = min(mpr.n_y_sector - 1, int((tz + R) // SECTOR)) if mpr else -1
        for sy in range(sy0, sy1 + 1):
            for sx in range(sx0, sx1 + 1):
                if math.hypot((sx + 0.5) * SECTOR - tx, (sy + 0.5) * SECTOR - tz) > R + SECTOR * 0.75:
                    continue
                for corners, rgb in self._terr_cells((sx, sy), step):
                    pts = [proj(*c) for c in corners]
                    xs = [q[0] for q in pts]
                    ys = [q[1] for q in pts]
                    if max(xs) < -8 or min(xs) > w + 8 or max(ys) < -8 or min(ys) > h + 8:
                        continue
                    cells.append((pts[0][2] + pts[2][2], pts, rgb))
        cells.sort(key=lambda t: t[0])
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for _d, pts, rgb in cells:
            pen, brush = self._brush_for(rgb)
            p.setPen(pen)
            p.setBrush(brush)
            p.drawPolygon(QPolygonF([QPointF(q[0], q[1]) for q in pts]))

        # --- объекты
        near = []
        marks = []
        for inst in self.figures:
            if getattr(inst, 'hidden', False):
                continue
            if not hasattr(inst, 'positions'):
                marks.append(inst)
                continue
            (cx, ch, cy), rad = inst.world_bounds()
            d = math.hypot(cx - tx, cy - tz)
            if d - rad > R:
                continue
            if rad * s < 1.0 and not inst.selected:
                continue
            near.append((d, inst))
        near.sort(key=lambda t: t[0])
        items = []
        budget = TRI_BUDGET // 4 if fast else TRI_BUDGET
        sel_paths = []
        for _d, inst in near:
            verts, tris = self._s3_inst(inst)
            if budget <= 0:
                break
            budget -= len(tris)
            pv = [proj(*v) for v in verts]
            path = QPainterPath() if inst.selected else None
            for i, j, k, rgb, sh in tris:
                a, b, c = pv[i], pv[j], pv[k]
                if (a[0] < -50 and b[0] < -50 and c[0] < -50) or (a[0] > w + 50 and b[0] > w + 50 and c[0] > w + 50) or \
                        (a[1] < -50 and b[1] < -50 and c[1] < -50) or (a[1] > h + 50 and b[1] > h + 50 and c[1] > h + 50):
                    continue
                items.append((a[2] + b[2] + c[2], a, b, c, rgb, inst, i, j, k, sh))
                if path is not None:
                    path.moveTo(a[0], a[1])
                    path.lineTo(b[0], b[1])
                    path.lineTo(c[0], c[1])
                    path.lineTo(a[0], a[1])
            if path is not None:
                sel_paths.append(path)
        items.sort(key=lambda t: t[0])
        p.setRenderHint(QPainter.RenderHint.Antialiasing, len(items) < 6000)
        textured = len(items) <= 4000          # маленькая сцена (предмет, одна модель): рисуем с настоящей текстурой
        for _d, a, b, c, rgb, inst, i, j, k, sh in items:
            if textured and self._draw_textured(p, inst, a, b, c, i, j, k, sh):
                continue
            pen, brush = self._brush_for(rgb)
            p.setPen(pen)
            p.setBrush(brush)
            p.drawPolygon(QPolygonF([QPointF(a[0], a[1]), QPointF(b[0], b[1]), QPointF(c[0], c[1])]))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 240, 40), 1.4))
        for path in sel_paths:
            p.drawPath(path)

        # --- маркеры (свет, звук, частицы, ловушки), метки патруля не рисуем
        for m in marks:
            sx_, sy_, _dd = proj(m.x, m.y, m.z)
            if sx_ < -40 or sy_ < -40 or sx_ > w + 40 or sy_ > h + 40:
                continue
            cr, cg, cb = m.color()
            col = QColor(int(cr * 255), int(cg * 255), int(cb * 255))
            d = 7.0
            p.setBrush(QBrush(col))
            p.setPen(QPen(QColor(255, 240, 40) if m.selected else QColor(0, 0, 0, 200), 2 if m.selected else 1))
            p.drawPolygon(QPolygonF([QPointF(sx_, sy_ - d), QPointF(sx_ + d, sy_), QPointF(sx_, sy_ + d), QPointF(sx_ - d, sy_)]))
            gx, gy, _g = proj(m.x, ter.height_at_world(m.x, m.z) if ter is not None else m.y, m.z)
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 120), 1, Qt.DotLine))
            p.drawLine(QPointF(sx_, sy_), QPointF(gx, gy))

        # --- кисть
        if ter is not None and self.terrain_mode and self._hover is not None:
            hx, hy = self._hover
            pts = []
            for k in range(48):
                a = 2 * math.pi * k / 48
                X, Y = hx + self.brush_radius * math.cos(a), hy + self.brush_radius * math.sin(a)
                q = proj(X, self.terrain.height_at_world(X, Y) + 0.05, Y)
                pts.append(QPointF(q[0], q[1]))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 230, 30), 2))
            p.drawPolygon(QPolygonF(pts))

        p.setPen(QColor(255, 255, 255, 220))
        p.drawText(8, h - 8, 'Объёмный вид · правая кнопка — вращать/наклонять, левая и средняя — двигать, колесо — масштаб, '
                             'кнопка «Вид сверху» — вернуться к карте')

    def _tex_qimage(self, inst):
        lib = getattr(inst, 'texture_library', None)
        name = getattr(inst, 'texture_name', '')
        if lib is None or not name or getattr(inst, 'uvs', None) is None:
            return None
        cache = self.__dict__.setdefault('_texq', {})
        key = name.lower()
        if key not in cache:
            q = None
            try:
                img = lib.image_for(name)
                if img is not None:
                    rgba = img.convert('RGBA')
                    q = QImage(rgba.tobytes(), rgba.width, rgba.height, 4 * rgba.width, QImage.Format_RGBA8888).copy()
            except Exception:
                q = None
            cache[key] = q
        return cache[key]

    def _draw_textured(self, p, inst, a, b, c, i, j, k, sh):
        q = self._tex_qimage(inst)
        uvs = inst.uvs
        if q is None or max(i, j, k) >= len(uvs):
            return False
        W, H = q.width(), q.height()
        (u0, v0), (u1, v1), (u2, v2) = uvs[i], uvs[j], uvs[k]
        u0, v0, u1, v1, u2, v2 = u0 * W, v0 * H, u1 * W, v1 * H, u2 * W, v2 * H
        det = u0 * (v1 - v2) - v0 * (u1 - u2) + (u1 * v2 - u2 * v1)
        if abs(det) < 1e-9:
            return False
        # аффинное преобразование: пиксели текстуры -> экран (x = A*u + C*v + E, y = B*u + D*v + F)
        def solve(x0, x1, x2):
            A = (x0 * (v1 - v2) - v0 * (x1 - x2) + (x1 * v2 - x2 * v1)) / det
            C = (u0 * (x1 - x2) - x0 * (u1 - u2) + (u1 * x2 - u2 * x1)) / det
            E = (u0 * (v1 * x2 - v2 * x1) - v0 * (u1 * x2 - u2 * x1) + x0 * (u1 * v2 - u2 * v1)) / det
            return A, C, E
        A, C, E = solve(a[0], b[0], c[0])
        B, D, F = solve(a[1], b[1], c[1])
        path = QPainterPath()
        path.moveTo(a[0], a[1]); path.lineTo(b[0], b[1]); path.lineTo(c[0], c[1]); path.closeSubpath()
        p.save()
        p.setClipPath(path)
        p.setTransform(QTransform(A, B, C, D, E, F))
        p.drawImage(0, 0, q)
        p.restore()
        if sh < 0.98:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, int((1.0 - sh) * 150)))
            p.drawPath(path)
        return True

    # ---- выбор и мышь в объёмном виде ----------------------------------------------

    def _terrain_hit3(self, pos):
        if self.terrain is None:
            return None
        mpr = self.terrain.mpr
        cps, sps, sth, cth = self._cam()
        s = self._scale()
        rx = (pos.x() - self.width() / 2.0) / s
        vy = -(pos.y() - self.height() / 2.0) / s
        H = self.target[1]
        X = Y = 0.0
        for _ in range(8):
            ry = (vy - (H - self.target[1]) * cth) / sth
            X = self.target[0] + rx * cps - ry * sps
            Y = self.target[2] + rx * sps + ry * cps
            H = self.terrain.height_at_world(X, Y)
        if not (0 <= X <= mpr.world_w and 0 <= Y <= mpr.world_h):
            return None
        return X, Y, H

    def _pick_instance3(self, pos):
        cam = self._cam()
        s = self._scale()
        best, best_d = None, None
        for inst in self.figures:
            if getattr(inst, 'hidden', False):
                continue
            if hasattr(inst, 'positions'):
                (cx, ch, cy), rad = inst.world_bounds()
                tol = max(rad * s, 6.0)
            else:
                cx, ch, cy = inst.x, inst.y, inst.z
                tol = 9.0
            sx_, sy_, dep = self._proj(cx, ch, cy, cam)
            if math.hypot(sx_ - pos.x(), sy_ - pos.y()) <= tol:
                if not hasattr(inst, 'positions'):
                    dep += 1e6                      # маркер важнее модели под ним
                if best_d is None or dep > best_d:
                    best, best_d = inst, dep
        return best

    def _pan3(self, dx, dy):
        cps, sps, sth, cth = self._cam()
        s = self._scale()
        drx = -dx / s
        dry = dy / (s * sth)
        self.target[0] += drx * cps - dry * sps
        self.target[2] += drx * sps + dry * cps
        self._sync_target_height()

    def _orbit3(self, dx, dy):
        self.view_yaw = (self.view_yaw + dx * 0.4) % 360.0
        self.view_pitch = max(12.0, min(88.0, self.view_pitch + dy * 0.3))
