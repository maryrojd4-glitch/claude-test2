"""
3D OpenGL viewport: real .mpr terrain mesh, orbit/pan/zoom camera,
and a one-key toggle to snap into a straight-down "top view" for precise
object placement (requirement: see real terrain in 3D, but still be able
to work like a map from above when needed).
"""
import os
import daylight
import math
import time

from PySide6.QtCore import Qt, QPoint, QTimer, Signal
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import QWidget

# OpenGL по умолчанию ВЫКЛЮЧЕН: карта рисуется программно (вид сверху, QPainter), ничего из OpenGL
# даже не импортируется. Старый 3D-режим: переменная окружения MODMAKER_GL=1.
USE_GL = os.environ.get('MODMAKER_GL') == '1'
gl = glu = None
if USE_GL:
    from OpenGL import GL as gl
    from OpenGL import GLU as glu
    from PySide6.QtOpenGLWidgets import QOpenGLWidget as _ViewBase
else:
    _ViewBase = QWidget

from pathlib import Path

from PIL import Image

import anm_parser
import fig_parser
import mmp_parser
import mob_scene
import mpr_parser
import mpr_writer
import safesave
import terrain_edit
import terrain_texture
import unit_behavior
from resfile import ResFile


def _surface_format():
    fmt = QSurfaceFormat()
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    # Сглаживание (MSAA) выключено по умолчанию: на части видеокарт Windows оно даёт
    # GL_INVALID_OPERATION (1282) уже на первом glClear. Включить: MODMAKER_MSAA=4.
    try:
        fmt.setSamples(int(os.environ.get('MODMAKER_MSAA', '0')))
    except ValueError:
        fmt.setSamples(0)
    # Compatibility profile: keeps the fixed-function pipeline (glBegin/
    # glEnd, glLight*, ...) available, which keeps this first viewport
    # small and easy to read; a real shader pipeline is a later upgrade,
    # not needed to prove out real terrain + camera.
    fmt.setProfile(QSurfaceFormat.CompatibilityProfile)
    fmt.setVersion(2, 1)
    return fmt


class TerrainMesh:
    """Precomputed drawable geometry built once from a parsed MprFile.

    Each sector is drawn with its own real, baked ground texture (see
    terrain_texture.py) when one is available; otherwise it falls back to
    a flat color per tile-type, so the viewport still works for a map
    whose textures.res wasn't found.
    """

    def __init__(self, mpr: mpr_parser.MprFile, baked_textures=None):
        self.mpr = mpr
        # per sector: {'quads': [(corners, u0,v0,u1,v1), ...], 'image': PIL.Image or None, 'gl_tex': int or None}
        self.sectors_draw = {}
        self._baked = baked_textures or {}
        self.sources = None   # исходные текстуры земли (для перекраски плиток)
        self._build()

    def _height_at(self, wx, wy):
        """World-space height at an integer vertex grid coordinate."""
        sx, rx = divmod(wx, mpr_parser.N_VERTEX - 1)
        sy, ry = divmod(wy, mpr_parser.N_VERTEX - 1)
        # Shared edge vertices belong to the sector on the "low" side;
        # clamp into range for the final edge of the whole map.
        if sx >= self.mpr.n_x_sector:
            sx, rx = self.mpr.n_x_sector - 1, mpr_parser.N_VERTEX - 1
        if sy >= self.mpr.n_y_sector:
            sy, ry = self.mpr.n_y_sector - 1, mpr_parser.N_VERTEX - 1
        sec = self.mpr.sectors.get((sx, sy))
        if sec is None:
            return 0.0
        # land_vertices is indexed [y][x]: checked on all maps -- seam vertices of
        # neighbouring sectors coincide only this way, and lights/sounds (absolute
        # height) then sit on a much steadier height above the ground.
        v = sec.land_vertices[ry][rx]
        return v.world_z(self.mpr.max_z)

    def height_at_world(self, x, y):
        """Bilinear-interpolated terrain height at an arbitrary float
        (x, y) world position -- used to place objects on the ground."""
        x = max(0.0, min(float(self.mpr.world_w), x))
        y = max(0.0, min(float(self.mpr.world_h), y))
        x0, y0 = int(math.floor(x)), int(math.floor(y))
        fx, fy = x - x0, y - y0
        h00 = self._height_at(x0, y0)
        h10 = self._height_at(x0 + 1, y0)
        h01 = self._height_at(x0, y0 + 1)
        h11 = self._height_at(x0 + 1, y0 + 1)
        h0 = h00 * (1 - fx) + h10 * fx
        h1 = h01 * (1 - fx) + h11 * fx
        return h0 * (1 - fy) + h1 * fy

    def _build(self):
        for key in self.mpr.sectors:
            self._build_sector(key)

    def rebuild(self, keys):
        """Re-derives the drawing of the given sectors after their heights changed
        (their ground-texture images and GL textures are kept)."""
        keys = list(keys)
        for key in keys:
            if key in self.mpr.sectors:
                self._build_sector(key)
        cb = getattr(self, 'on_change', None)
        if cb is not None:
            cb(keys)

    def _build_sector(self, key):
        mpr = self.mpr
        (sx, sy), sec = key, mpr.sectors[key]
        if True:
            base_x = sx * (mpr_parser.N_VERTEX - 1)
            base_y = sy * (mpr_parser.N_VERTEX - 1)
            quads = []
            for row in range(mpr_parser.N_TILE):
                for col in range(mpr_parser.N_TILE):
                    tile = sec.land_tiles[row][col]
                    ttype = terrain_edit.tile_type(mpr, tile.texture, tile.index)
                    color = mpr_parser.TILE_TYPE_COLORS[ttype % len(mpr_parser.TILE_TYPE_COLORS)]

                    # one land tile = a 2x2 vertex quad = 2x2 world units
                    x0 = base_x + col * 2
                    y0 = base_y + row * 2
                    corners = []
                    for (dx, dy) in ((0, 0), (2, 0), (2, 2), (0, 2)):
                        wx, wy = x0 + dx, y0 + dy
                        z = self._height_at(wx, wy)
                        corners.append((wx, z, wy))  # note: Y axis = up

                    u0, u1 = col / mpr_parser.N_TILE, (col + 1) / mpr_parser.N_TILE
                    v_south = 1.0 - row / mpr_parser.N_TILE
                    v_north = 1.0 - (row + 1) / mpr_parser.N_TILE
                    quads.append((corners, color, (u0, v_south, u1, v_north)))

            wq = []
            if sec.has_water:
                for row in range(mpr_parser.N_TILE):
                    for col in range(mpr_parser.N_TILE):
                        m = sec.water_material[row][col]
                        if m < 0 or m >= len(mpr.materials):
                            continue
                        mat = mpr.materials[m]
                        rgb = (mat[1], mat[2], mat[3])
                        for cy_ in (0, 1):
                            for cx_ in (0, 1):
                                pts = []
                                for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1)):
                                    vx, vy = col * 2 + cx_ + dx, row * 2 + cy_ + dy
                                    v = sec.water_vertices[vy][vx]
                                    pts.append((base_x + vx, v.world_z(mpr.max_z), base_y + vy))
                                wq.append((pts, rgb))
            entry = self.sectors_draw.get((sx, sy))
            if entry is None:
                self.sectors_draw[(sx, sy)] = {'quads': quads, 'image': self._baked.get((sx, sy)), 'gl_tex': None,
                                               'water': wq}
            else:
                entry['quads'] = quads
                entry['water'] = wq

    def set_image(self, key, img):
        """Подменяет запечённую текстуру сектора (после перекраски плиток)."""
        entry = self.sectors_draw.get(key)
        if entry is None:
            return
        entry['image'] = img
        self._baked[key] = img
        cb = getattr(self, 'on_change', None)
        if cb is not None:
            cb([key])
        if entry.get('gl_tex') is not None:
            entry['free_tex'] = entry['gl_tex']
            entry['gl_tex'] = None

    def _ensure_gl_textures(self):
        for entry in self.sectors_draw.values():
            old = entry.pop('free_tex', None)
            if old is not None:
                try:
                    gl.glDeleteTextures([old])
                except Exception:
                    pass
        for entry in self.sectors_draw.values():
            if entry['gl_tex'] is None and entry['image'] is not None:
                img = entry['image']
                data = img.convert('RGBA').tobytes()
                tex_id = gl.glGenTextures(1)
                gl.glBindTexture(gl.GL_TEXTURE_2D, tex_id)
                gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
                gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
                gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE)
                gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)
                glu.gluBuild2DMipmaps(gl.GL_TEXTURE_2D, gl.GL_RGBA, img.width, img.height,
                                      gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, data)
                entry['gl_tex'] = tex_id

    @staticmethod
    def _quad_normal(corners):
        ax, ay, az = corners[0]
        bx, by, bz = corners[1]
        cx, cy, cz = corners[2]
        ux, uy, uz = bx - ax, by - ay, bz - az
        vx, vy, vz = cx - ax, cy - ay, cz - az
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        return nx / length, ny / length, nz / length

    def draw(self):
        self._ensure_gl_textures()
        for entry in self.sectors_draw.values():
            has_texture = entry['gl_tex'] is not None
            if has_texture:
                gl.glEnable(gl.GL_TEXTURE_2D)
                gl.glBindTexture(gl.GL_TEXTURE_2D, entry['gl_tex'])
                gl.glColor3f(1.0, 1.0, 1.0)

            # Geometry is compiled into a display list once per sector and
            # replayed every frame; the list is rebuilt only when the
            # sector's quads change (terrain editing replaces entry['quads'])
            # or when the texture arrives (the list then has texcoords).
            quads = entry['quads']
            lst = entry.get('list')
            if lst is None or lst[1] is not quads or lst[2] != has_texture:
                if lst is not None:
                    try:
                        gl.glDeleteLists(lst[0], 1)
                    except Exception:
                        pass
                list_id = gl.glGenLists(1)
                gl.glNewList(list_id, gl.GL_COMPILE)
                self._emit_sector(quads, has_texture)
                gl.glEndList()
                lst = (list_id, quads, has_texture)
                entry['list'] = lst
            gl.glCallList(lst[0])

            if has_texture:
                gl.glDisable(gl.GL_TEXTURE_2D)
        self._draw_water()

    def _draw_water(self):
        """Полупрозрачная поверхность воды (материал воды: цвет из записи материала)."""
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
        gl.glDepthMask(gl.GL_FALSE)
        for entry in self.sectors_draw.values():
            wq = entry.get('water')
            if not wq:
                continue
            lst = entry.get('wlist')
            if lst is None or lst[1] is not wq:
                if lst is not None:
                    try:
                        gl.glDeleteLists(lst[0], 1)
                    except Exception:
                        pass
                lid = gl.glGenLists(1)
                gl.glNewList(lid, gl.GL_COMPILE)
                gl.glBegin(gl.GL_QUADS)
                gl.glNormal3f(0.0, 1.0, 0.0)
                for pts, rgb in wq:
                    gl.glColor4f(rgb[0], rgb[1], rgb[2], 0.55)
                    for x, y, z in pts:
                        gl.glVertex3f(x, y, z)
                gl.glEnd()
                gl.glEndList()
                lst = (lid, wq)
                entry['wlist'] = lst
            gl.glCallList(lst[0])
        gl.glDepthMask(gl.GL_TRUE)
        gl.glDisable(gl.GL_BLEND)

    def release_lists(self):
        for entry in self.sectors_draw.values():
            for k in ('list', 'wlist'):
                lst = entry.get(k)
                if lst is not None:
                    try:
                        gl.glDeleteLists(lst[0], 1)
                    except Exception:
                        pass
                    entry[k] = None

    def _emit_sector(self, quads, has_texture):
        gl.glBegin(gl.GL_QUADS)
        for corners, color, uv in quads:
            if not has_texture:
                gl.glColor3f(*color)
            nx, ny, nz = self._quad_normal(corners)
            gl.glNormal3f(nx, ny, nz)
            u0, v0, u1, v1 = uv
            tex_coords = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
            for (x, y, z), (u, v) in zip(corners, tex_coords):
                if has_texture:
                    gl.glTexCoord2f(u, v)
                gl.glVertex3f(x, y, z)
        gl.glEnd()


class ObjectTextureLibrary:
    """Shared cache of real object textures (.mmp from textures.res),
    looked up by name (as given in .mob's ID_OBJPRIMTXTR/ID_OBJSECTXTR,
    no extension). PIL decoding happens eagerly (cheap, no GL context
    needed); the actual GL texture upload is deferred to draw time
    (same lazy pattern as TerrainMesh._ensure_gl_textures, since GL
    calls only work while this widget's context is current).

    Confirmed against the open-evil-islands engine source
    (texturemanager.cpp/figentity.cpp): object textures are real,
    independent named images in textures.res (the same archive used for
    ground textures) -- a .fig model's own texture_number field (1 or
    2) only picks which of the placed instance's two texture NAMES
    (primary/secondary) to use; it never names a texture file itself.
    """

    def __init__(self, textures_res_path=None):
        self.textures_res_path = textures_res_path
        self._images = {}   # name.lower() -> PIL.Image or None (missing)
        self._gl_tex = {}   # name.lower() -> gl texture id (lazy)
        self._res = None
        self._res_names_lower = None
        if textures_res_path is not None:
            try:
                self._res = ResFile(str(textures_res_path))
                self._res_names_lower = {n.lower(): n for n in self._res.get_filename_list()}
            except Exception:
                self._res = None

    def _decode(self, name):
        if self._res is None or self._res_names_lower is None:
            return None
        key = (name.lower() + '.mmp')
        real = self._res_names_lower.get(key)
        if real is None:
            return None
        try:
            with self._res.open(real) as f:
                data = f.read()
            mmp = mmp_parser.parse(data)
            w, h, rgba = mmp.rgba_mip0()
            return Image.frombytes('RGBA', (w, h), rgba)
        except Exception:
            return None

    def image_for(self, name):
        if not name:
            return None
        key = name.lower()
        if key not in self._images:
            img = self._decode(name)
            if img is None and key != 'default0':
                # Same fallback the real engine uses when a named
                # texture can't be found (figentity.cpp: forces 'default0').
                img = self._decode('default0')
            self._images[key] = img
        return self._images[key]

    def ensure_gl(self, name):
        """Call only while a GL context is current (i.e. from draw())."""
        if not name:
            return None
        key = name.lower()
        if key in self._gl_tex:
            return self._gl_tex[key]
        img = self.image_for(name)
        tex_id = None
        if img is not None:
            data = img.convert('RGBA').tobytes()
            tex_id = gl.glGenTextures(1)
            gl.glBindTexture(gl.GL_TEXTURE_2D, tex_id)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR_MIPMAP_LINEAR)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_S, gl.GL_REPEAT)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_T, gl.GL_REPEAT)
            glu.gluBuild2DMipmaps(gl.GL_TEXTURE_2D, gl.GL_RGBA, img.width, img.height,
                                  gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, data)
        self._gl_tex[key] = tex_id
        return tex_id

    def close(self):
        if self._res is not None:
            try:
                self._res.close()
            except Exception:
                pass
            self._res = None


class FigureInstance:
    """A single placed .fig model: real mesh geometry (from fig_parser),
    positioned/rotated in world space, with its real texture (resolved
    from the placed .mob object's primary/secondary texture names, see
    ObjectTextureLibrary) when one is available -- otherwise a flat
    fallback color so the model still renders."""

    def __init__(self, positions, normals, triangles, x, y, z, yaw_deg=0.0,
                 color=(0.75, 0.70, 0.60), uvs=None, texture_name='',
                 texture_library=None, scene_obj=None, bake_offset=(0.0, 0.0, 0.0),
                 part_name=''):
        self.positions = positions
        self.normals = normals
        self.triangles = triangles
        self.x, self.y, self.z = x, y, z
        self.yaw_deg = yaw_deg
        self.color = color
        self.uvs = uvs
        self.texture_name = texture_name
        self.texture_library = texture_library
        # Back-reference to the mob_scene.SceneObject this part belongs
        # to (several FigureInstances can share one scene_obj for a
        # multi-part object) -- used for click-picking/selection/editing.
        self.scene_obj = scene_obj
        self.selected = False
        # Animation: the .bon offset is baked into `positions` (see
        # Viewport._resolve_mesh_parts). While a pose is set (model-space
        # bone position + orientation, see anm_parser.compute_pose) the part
        # is drawn from its un-baked geometry through the pose matrix.
        self.bake_offset = bake_offset
        self.part_name = part_name
        # Morphing: the FIG8 format stores 8 geometry variants per part (the corners of a cube);
        # doors/gates/chests are drawn by interpolating between them. `morphs` = None for static parts.
        self.morphs = None
        self.morph_w = (0.0, 0.0, 0.0)
        self.pose = None
        self._bounds = self._compute_bounds()

    def _compute_bounds(self):
        """Local-space (model, pre-swap) bounding sphere: (center_xyz,
        radius), used for click-picking. Computed once since positions
        don't change after construction."""
        if not self.positions:
            return (0.0, 0.0, 0.0), 0.5
        xs = [p[0] for p in self.positions]
        ys = [p[1] for p in self.positions]
        zs = [p[2] for p in self.positions]
        cx, cy, cz = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2
        radius = max(
            math.sqrt((x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2)
            for x, y, z in self.positions
        )
        return (cx, cy, cz), max(radius, 0.1)

    def world_bounds(self):
        """World-space (viewport Y-up) bounding sphere (center, radius),
        accounting for this instance's translation and yaw rotation."""
        (cx, cy, cz), radius = self._bounds
        # model space -> viewport space swap (see draw()), then rotate
        # around Y by yaw_deg, then translate.
        vx, vy, vz = cx, cz, cy
        a = math.radians(self.yaw_deg)
        rx = vx * math.cos(a) + vz * math.sin(a)
        rz = -vx * math.sin(a) + vz * math.cos(a)
        return (self.x + rx, self.y + vy, self.z + rz), radius

    @staticmethod
    def _face_normal(a, b, c):
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx = uy * vz - uz * vy
        ny = uz * vx - ux * vz
        nz = ux * vy - uy * vx
        length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        return nx / length, ny / length, nz / length

    # ---- display lists --------------------------------------------------
    # The per-triangle Python loop used to run for every figure on EVERY
    # frame, which is what made big maps slow. The geometry is now
    # compiled once into an OpenGL display list and replayed with a single
    # glCallList. Placed copies of the same model share one list (their
    # positions/triangles/uvs lists are the same Python objects, see
    # ObjectScene._resolve_mesh_parts' cache), so 2000 identical trees cost
    # one list, not 2000.
    _lists = {}          # key -> (list_id, keepalive_tuple)

    @classmethod
    def release_lists(cls):
        """Delete all compiled lists. Call with the GL context current
        when possible; if no context is available the ids are simply
        forgotten (they die with the context)."""
        for list_id, _keep in cls._lists.values():
            try:
                gl.glDeleteLists(list_id, 1)
            except Exception:
                pass
        cls._lists = {}

    def set_morph(self, wx, wy, wz):
        """Trilinear blend of the 8 variants; slot index = bx + 2*by + 4*bz. Door opening on the
        original models (stst57, stga6, ...) is the bit-1 axis (slot 0 closed -> slot 2 open)."""
        if not self.morphs:
            return False
        w = (min(1.0, max(0.0, wx)), min(1.0, max(0.0, wy)), min(1.0, max(0.0, wz)))
        if w == self.morph_w:
            return True
        coef = [((w[0] if k & 1 else 1 - w[0]) * (w[1] if k & 2 else 1 - w[1]) * (w[2] if k & 4 else 1 - w[2]))
                for k in range(8)]
        n = len(self.morphs[0])
        out = []
        for i in range(n):
            x = y = z = 0.0
            for k in range(8):
                c = coef[k]
                if c:
                    px, py, pz = self.morphs[k][i]
                    x += c * px; y += c * py; z += c * pz
            out.append((x, y, z))
        self.positions = out          # new list -> new display-list key
        self.morph_w = w
        return True

    def _call_geometry(self, textured, local=False):
        key = (id(self.positions), id(self.triangles), id(self.normals),
               id(self.uvs), bool(textured), bool(local))
        entry = FigureInstance._lists.get(key)
        if entry is None:
            list_id = gl.glGenLists(1)
            gl.glNewList(list_id, gl.GL_COMPILE)
            self._emit_geometry(textured, local)
            gl.glEndList()
            # keep references so the ids used in `key` can never be reused
            # by other objects while the list is cached
            entry = (list_id, (self.positions, self.triangles, self.normals, self.uvs))
            FigureInstance._lists[key] = entry
        gl.glCallList(entry[0])

    def _emit_geometry(self, textured, local=False):
        tex_id = True if textured else None   # only 'is None' is tested below
        ox, oy, oz = self.bake_offset if local else (0.0, 0.0, 0.0)
        gl.glBegin(gl.GL_TRIANGLES)
        for (i0, i1, i2) in self.triangles:
            p0, p1, p2 = self.positions[i0], self.positions[i1], self.positions[i2]
            if local:
                p0 = (p0[0] - ox, p0[1] - oy, p0[2] - oz)
                p1 = (p1[0] - ox, p1[1] - oy, p1[2] - oz)
                p2 = (p2[0] - ox, p2[1] - oy, p2[2] - oz)
            # model space (mx, my, mz) -> viewport space (mx, mz, my)
            v0 = (p0[0], p0[2], p0[1])
            v1 = (p1[0], p1[2], p1[1])
            v2 = (p2[0], p2[2], p2[1])
            if self.normals is not None:
                n0 = self.normals[i0]
                n1 = self.normals[i1]
                n2 = self.normals[i2]
                normals = ((n0[0], n0[2], n0[1]), (n1[0], n1[2], n1[1]), (n2[0], n2[2], n2[1]))
            else:
                n = self._face_normal(v0, v1, v2)
                normals = (n, n, n)
            if tex_id is not None:
                uv0, uv1, uv2 = self.uvs[i0], self.uvs[i1], self.uvs[i2]
                uvs = (uv0, uv1, uv2)
            else:
                uvs = (None, None, None)
            for v, n, uv in zip((v0, v1, v2), normals, uvs):
                gl.glNormal3f(*n)
                if uv is not None:
                    # CORRECTED (Dec 2026): objects need NO flip. Measured on zone1: with the flip, 40% of
                    # HumanHouse02 samples land on the white atlas padding (3% without), fence03 logs go white.
                    # (The old note below came from a single thatch-hut test and was wrong.)
                    # V needs the same flip as the baked ground texture
                    # (PIL's row 0 = top, but our mmp decoder's row 0
                    # ends up at GL's v=0 after upload) -- verified by
                    # actually rendering a real building (stbuho4 /
                    # GoblinHouse00.mmp, a thatched hut) both ways with a
                    # depth-sorted software rasterizer: flipping produced
                    # a coherent golden thatch roof using the correct
                    # part of the texture atlas; not flipping produced
                    # dark, wrong colors sampled from the wrong region.
                    # (My first guess, from reading the engine source
                    # alone, was "no flip needed" -- that guess was wrong;
                    # this is the actually-tested answer.)
                    gl.glTexCoord2f(uv[0], uv[1])  # game V = fraction from the image TOP (decoder row 0 = GL v 0)
                gl.glVertex3f(*v)
        gl.glEnd()

    def draw(self):
        if getattr(self, 'hidden', False):
            return
        gl.glPushMatrix()
        # Figures are authored with Z-up, X/Y in the model's own plane;
        # the viewport uses Y-up world space (see TerrainMesh), so swap
        # Z<->Y on the way in.
        gl.glTranslatef(self.x, self.y, self.z)
        gl.glRotatef(self.yaw_deg, 0, 1, 0)

        tex_id = None
        if self.uvs is not None and self.texture_library is not None and self.texture_name:
            tex_id = self.texture_library.ensure_gl(self.texture_name)

        if tex_id is not None:
            gl.glEnable(gl.GL_TEXTURE_2D)
            gl.glBindTexture(gl.GL_TEXTURE_2D, tex_id)
            gl.glColor3f(1.0, 1.0, 1.0)
        else:
            gl.glColor3f(*self.color)

        if self.pose is not None:
            gl.glMultMatrixf(anm_parser.pose_to_view_matrix(*self.pose))
            self._call_geometry(tex_id is not None, local=True)
        else:
            self._call_geometry(tex_id is not None)

        if tex_id is not None:
            gl.glDisable(gl.GL_TEXTURE_2D)

        if self.selected:
            self._draw_selection_box()

        gl.glPopMatrix()

    def _draw_selection_box(self):
        """Bright wireframe box around this part's local bounds, drawn
        in the same (already translated+rotated) matrix as the mesh --
        a simple, cheap "this is selected" indicator that needs no extra
        geometry or shaders."""
        (cx, cy, cz), r = self._bounds
        # swap to viewport axes, same convention as the mesh itself.
        vx, vy, vz = cx, cz, cy
        gl.glDisable(gl.GL_LIGHTING)
        gl.glDisable(gl.GL_TEXTURE_2D)
        gl.glColor3f(1.0, 0.95, 0.1)
        gl.glLineWidth(2.0)
        x0, x1 = vx - r, vx + r
        y0, y1 = vy - r, vy + r
        z0, z1 = vz - r, vz + r
        edges = [
            ((x0, y0, z0), (x1, y0, z0)), ((x1, y0, z0), (x1, y0, z1)),
            ((x1, y0, z1), (x0, y0, z1)), ((x0, y0, z1), (x0, y0, z0)),
            ((x0, y1, z0), (x1, y1, z0)), ((x1, y1, z0), (x1, y1, z1)),
            ((x1, y1, z1), (x0, y1, z1)), ((x0, y1, z1), (x0, y1, z0)),
            ((x0, y0, z0), (x0, y1, z0)), ((x1, y0, z0), (x1, y1, z0)),
            ((x1, y0, z1), (x1, y1, z1)), ((x0, y0, z1), (x0, y1, z1)),
        ]
        gl.glBegin(gl.GL_LINES)
        for a, b in edges:
            gl.glVertex3f(*a)
            gl.glVertex3f(*b)
        gl.glEnd()
        gl.glEnable(gl.GL_LIGHTING)

    @classmethod
    def from_fig_bytes(cls, data, name, x, y, z, yaw_deg=0.0):
        fig = fig_parser.parse(data, name)
        positions, normals, _uvs, triangles = fig_parser.flatten_mesh(fig)
        return cls(positions, normals, triangles, x, y, z, yaw_deg)


class MarkerInstance:
    """A light / sound / particle / magic-trap point drawn as a coloured
    diamond (plus range rings), pickable and selectable through the same
    interface FigureInstance offers (world_bounds, selected, scene_obj, draw).
    x, y, z are VIEWPORT coordinates (y is up)."""

    COLORS = {'sound': (0.2, 0.8, 1.0), 'particle': (1.0, 0.3, 0.9), 'trap': (1.0, 0.55, 0.1)}

    def __init__(self, scene_obj, x, y, z, rings=(), area_rings=()):
        self.scene_obj = scene_obj
        self.x, self.y, self.z = x, y, z
        self.selected = False
        self.hidden = False
        self.rings = list(rings)             # radii drawn around the point
        self.area_rings = list(area_rings)   # (x, y, z, radius) ground circles (traps)

    def color(self):
        o = self.scene_obj
        if o.kind == 'light':
            c = o.color or (1.0, 1.0, 1.0)
            return tuple(max(0.15, min(1.0, v)) for v in c)
        return self.COLORS.get(o.kind, (1.0, 1.0, 1.0))

    def world_bounds(self):
        return (self.x, self.y, self.z), 0.8

    @staticmethod
    def _ring(cx, cy, cz, r, segments=48):
        gl.glBegin(gl.GL_LINE_LOOP)
        for i in range(segments):
            a = 2.0 * math.pi * i / segments
            gl.glVertex3f(cx + r * math.cos(a), cy, cz + r * math.sin(a))
        gl.glEnd()

    @staticmethod
    def _diamond(cx, cy, cz, s):
        top, bot = (cx, cy + s, cz), (cx, cy - s, cz)
        ring = [(cx + s, cy, cz), (cx, cy, cz + s), (cx - s, cy, cz), (cx, cy, cz - s)]
        gl.glBegin(gl.GL_LINES)
        for i in range(4):
            a, b = ring[i], ring[(i + 1) % 4]
            for p, q in ((top, a), (bot, a), (a, b)):
                gl.glVertex3f(*p)
                gl.glVertex3f(*q)
        gl.glEnd()

    def draw(self):
        if self.hidden:
            return
        gl.glDisable(gl.GL_LIGHTING)
        gl.glDisable(gl.GL_TEXTURE_2D)
        gl.glLineWidth(2.0)
        r, g, b = self.color()
        gl.glColor3f(r, g, b)
        self._diamond(self.x, self.y, self.z, 0.45)
        for rad in self.rings:
            self._ring(self.x, self.y, self.z, rad)
        for ax, ay, az, rad in self.area_rings:
            self._ring(ax, ay + 0.15, az, rad)
        if self.selected:
            gl.glColor3f(1.0, 0.95, 0.1)
            self._diamond(self.x, self.y, self.z, 0.8)
        gl.glLineWidth(1.0)
        gl.glEnable(gl.GL_LIGHTING)


def mob_parser_find(rec, name):
    import mob_parser
    return mob_parser.find_first(rec.children, name)


class _ViewportCore(_ViewBase):
    statusChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        if USE_GL:
            self.setFormat(_surface_format())

        self.terrain = None  # TerrainMesh
        self.figures = []    # list[FigureInstance]
        self.obj_textures = None  # ObjectTextureLibrary, built on first load_mob_objects
        self._obj_tex_path = None

        # Editing state (move/duplicate/delete placed objects, save back
        # to .mob) -- see mob_scene.MobDocument.
        self.mob_doc = None          # mob_scene.MobDocument or None
        self.obj_instances = {}      # id(scene_obj) -> list[FigureInstance]
        self.selected_obj = None     # mob_scene.SceneObject or None
        self._morph_variants = {}    # ((template, body_parts), part) -> 8 position lists (animated models only)
        self._mesh_cache = {}        # (template, body_parts tuple) -> built parts or None
        self._figures_res_path = None  # kept so duplicate() can resolve new instances later

        # Orbit camera state
        self.target = [32.0, 0.0, 32.0]
        self.distance = 90.0
        self.yaw = 45.0     # degrees, around Y (up)
        self.pitch = 35.0   # degrees, 0 = horizon, 90 = straight down
        self.top_view = False
        self._saved_pitch = self.pitch

        self._last_pos = QPoint()
        self._press_pos = QPoint()
        self._autosave_timer = None
        self.show_markers = True
        self._dragging_rotate = False
        self._dragging_pan = False

        # Terrain editing (see terrain_edit): brush modes raise/lower/smooth/flatten
        self.mpr_path = None
        self.mpr_dirty = False
        self.pick_callback = None
        self.terrain_mode = None
        self.brush_radius = 6.0
        self.brush_strength = 1.0
        self.flatten_level = None
        self._hover = None            # (x, mob_y) under the cursor while a brush is active
        self._painting = False
        self._mpr_timer = None
        self._brush_touched = set()

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    # ---- terrain loading -------------------------------------------------

    @staticmethod
    def _find_textures_res(mpr_path):
        """Game data is normally laid out as .../Maps/<zone>.mpr next to
        .../Res/textures.res (same convention the original game and all
        the community tools use). Try the usual relative locations; if
        none exist, the caller falls back to flat tile-type colors."""
        mpr_path = Path(mpr_path).resolve()
        candidates = [
            mpr_path.parent.parent / 'Res' / 'textures.res',
            mpr_path.parent / 'textures.res',
            mpr_path.parent.parent / 'textures.res',
        ]
        for c in candidates:
            if c.is_file():
                return c
        return None

    def load_mpr(self, path, textures_res_path=None, source_path=None):
        """source_path: read the terrain from this file instead (autosave recovery);
        `path` stays the file that Save writes to."""
        import crashguard
        crashguard.trace('карта: читаю %s' % (source_path or path))
        mpr = mpr_parser.parse(source_path or path)
        crashguard.trace('карта: разобрана, текстуры земли')

        baked = {}
        sources = None
        texture_note = 'без текстур земли (textures.res не найден рядом)'
        res_path = textures_res_path or self._find_textures_res(path)
        if res_path and mpr.n_texture > 0:
            try:
                with ResFile(str(res_path)) as res:
                    sources = terrain_texture._load_source_textures(res, mpr.zone_name, mpr.n_texture)
                    baked = terrain_texture.bake_sector_textures(res, mpr, sources=sources)
                texture_note = 'с настоящими текстурами земли из %s' % res_path.name
            except Exception as ex:
                texture_note = 'ошибка загрузки текстур (%s), показан цвет по типу поверхности' % ex

        self._release_gl_lists(terrain_too=True)
        crashguard.trace('карта: строю сетку')
        self.terrain = TerrainMesh(mpr, baked)
        self.terrain.sources = sources
        self.mpr_path = str(path)
        self.mpr_dirty = bool(source_path and str(source_path) != str(path))
        self.terrain_mode = None
        self.target = [mpr.world_w / 2.0, 0.0, mpr.world_h / 2.0]
        self.distance = max(mpr.world_w, mpr.world_h) * 1.1
        self.update()
        self.statusChanged.emit(
            'Загружен рельеф "%s": %dx%d секторов, %dx%d мировых единиц, maxZ=%.2f, %s'
            % (mpr.zone_name, mpr.n_x_sector, mpr.n_y_sector, mpr.world_w, mpr.world_h, mpr.max_z, texture_note)
        )

    def load_fig(self, path, x=None, y=0.0, z=None):
        """Load a single real .fig model and place it in the scene, at
        the current camera target by default. Proof-of-concept for real
        3D objects (next step: resolve these automatically from .mob
        object positions + their template's model name)."""
        if x is None:
            x = self.target[0]
        if z is None:
            z = self.target[2]
        with open(path, 'rb') as f:
            data = f.read()
        name = Path(path).name
        instance = FigureInstance.from_fig_bytes(data, name, x, y, z)
        self.figures.append(instance)
        self.update()
        self.statusChanged.emit(
            'Загружена модель "%s": %d вершин, %d треугольников'
            % (name, len(instance.positions), len(instance.triangles))
        )
        return instance

    def clear_figures(self):
        self._release_gl_lists()
        self.figures = []
        self.update()

    @staticmethod
    def _find_figures_res(mob_path):
        """Same convention as textures.res: .../Maps/<zone>.mob next to
        .../Res/figures.res."""
        mob_path = Path(mob_path).resolve()
        candidates = [
            mob_path.parent.parent / 'Res' / 'figures.res',
            mob_path.parent / 'figures.res',
            mob_path.parent.parent / 'figures.res',
        ]
        for c in candidates:
            if c.is_file():
                return c
        return None

    def load_mob_objects(self, mob_path, figures_res_path=None, limit=None, unit_limit=2000,
                         real_path=None):
        """Parses a .mob zone file and places a real 3D model for every
        resolvable scenery object AND unit/NPC (see mob_scene.py for
        exactly what is and isn't confirmed about position/rotation axes
        -- this is a first pass, not guaranteed pixel-perfect placement).

        `limit` caps how many plain scenery objects get instanced, since
        some real zones have several thousand and this viewport draws
        each PART with its own GL call (no instancing/batching yet) --
        fine for a demo, slow for the biggest zones without a cap.
        `unit_limit` is a separate, much larger cap for units/NPCs
        (real zones have at most a few hundred, so this is just a safety
        net) -- kept separate from `limit` so a zone with thousands of
        scenery objects doesn't silently crowd every unit/NPC out of the
        slice (mob_scene.parse_zone_objects lists all scenery before any
        units, so a single combined cap would do exactly that).
        """
        res_path = figures_res_path or self._find_figures_res(mob_path)
        if res_path is None:
            self.statusChanged.emit('figures.res не найден рядом с .mob — объекты не загружены')
            return

        # Real object textures live in textures.res too (same archive as
        # ground textures, confirmed via texturemanager.cpp) -- reuse the
        # same discovery convention as load_mpr. Kept on self so repeated
        # .mob loads (and the GL textures already uploaded for them)
        # don't get re-decoded/re-uploaded every time.
        textures_res_path = self._find_textures_res(mob_path)
        if getattr(self, '_obj_tex_path', None) != textures_res_path:
            if self.obj_textures is not None:
                self.obj_textures.close()
            self.obj_textures = ObjectTextureLibrary(textures_res_path)
            self._obj_tex_path = textures_res_path
        tex_note = 'с текстурами объектов' if textures_res_path else 'без текстур объектов (textures.res не найден)'

        doc = mob_scene.load_mob_document(mob_path, real_path=real_path)
        self.mob_doc = doc
        self._figures_res_path = res_path
        self._mesh_cache = {}
        self._morph_variants = {}
        self.obj_instances = {}
        self.selected_obj = None
        self._release_gl_lists()
        self.figures = []

        markers = [o for o in doc.objects if o.kind in mob_scene.MARKER_KINDS]
        scenery = [o for o in doc.objects if o.kind != 'unit' and o.kind not in mob_scene.MARKER_KINDS]
        units = [o for o in doc.objects if o.kind == 'unit']
        if limit is not None:
            scenery = scenery[:limit]
        if unit_limit is not None:
            units = units[:unit_limit]
        visible_objects = scenery + units

        placed = 0
        placed_units = 0
        missed = 0

        with ResFile(str(res_path)) as res:
            for obj in visible_objects:
                if self._instantiate_object(obj, res):
                    placed += 1
                    if obj.kind == 'unit':
                        placed_units += 1
                else:
                    missed += 1

        for m in markers:
            self._instantiate_marker(m)
        kinds = {k: sum(1 for m in markers if m.kind == k) for k in mob_scene.MARKER_KINDS}

        self.update()
        self.statusChanged.emit(
            'Объекты зоны: размещено %d (из них юнитов %d) (%s), не найдена модель для %d (из %d). '
            'Маркеры: света %d, звуков %d, частиц %d, ловушек %d (кнопка «Свет/звуки/частицы»).'
            % (placed, placed_units, tex_note, missed, len(visible_objects),
               kinds['light'], kinds['sound'], kinds['particle'], kinds['trap'])
        )

    def set_object_morph(self, obj, wx=0.0, wy=0.0, wz=0.0):
        """Moves every morphing part of one placed object (lever/door/gate) to the given weights."""
        done = False
        for inst in self.obj_instances.get(id(obj), []) or self.obj_instances.get(obj, []):
            done = inst.set_morph(wx, wy, wz) or done
        if done:
            self.update()
        return done

    def _resolve_mesh_parts(self, obj, res):
        """Returns the built mesh parts for obj's (template, body_parts)
        combo -- list of (positions, normals, uvs, triangles,
        texture_number, part_name) with .bon offsets already baked into
        positions, or None -- using and filling self._mesh_cache. `res`
        is an OPEN ResFile for figures.res; pass None to only use
        whatever's already cached (e.g. when duplicating an object after
        the initial load, when nothing new needs resolving)."""
        cache_key = (obj.template, tuple(obj.body_parts))
        if cache_key in self._mesh_cache:
            return self._mesh_cache[cache_key]
        if res is None:
            return None

        parts = mob_scene.resolve_model_parts(obj.template, res, body_parts=obj.body_parts)
        built = None
        if parts:
            built = []
            for fig_bytes, part_name, (ox, oy, oz) in parts:
                try:
                    fig = fig_parser.parse(fig_bytes, part_name)
                    positions, normals, uvs, triangles = fig_parser.flatten_mesh(fig)
                    if ox or oy or oz:
                        positions = [(px + ox, py + oy, pz + oz) for px, py, pz in positions]
                    if any(fig.verts[k] != fig.verts[0] for k in range(1, 8)):
                        variants = []
                        for k in range(8):
                            pk = fig_parser.flatten_mesh(fig, complection=k)[0]
                            if ox or oy or oz:
                                pk = [(px + ox, py + oy, pz + oz) for px, py, pz in pk]
                            variants.append(pk)
                        self._morph_variants[(cache_key, part_name)] = variants
                    built.append((positions, normals, uvs, triangles, fig.texture_number, part_name,
                                  (ox, oy, oz)))
                except Exception:
                    continue
            built = built or None
        self._mesh_cache[cache_key] = built
        return built

    def _instantiate_object(self, obj, res):
        """Builds and registers the FigureInstance(s) for one SceneObject
        (resolving/caching its mesh parts first if needed) and appends
        them to self.figures / self.obj_instances. Returns True if
        anything was placed, False if the model couldn't be resolved."""
        if obj.kind in mob_scene.MARKER_KINDS:
            return self._instantiate_marker(obj)
        parts = self._resolve_mesh_parts(obj, res)
        if parts is None:
            return False

        ground_h = self.terrain.height_at_world(obj.x, obj.y) if self.terrain else 0.0
        height = ground_h + obj.z

        instances = []
        for positions, normals, uvs, triangles, texture_number, part_name, bake in parts:
            tex_idx = texture_number - 1
            tex_idx = 0 if tex_idx > 1 or tex_idx < 0 else tex_idx
            tex_name = obj.secondary_texture if tex_idx == 1 else obj.primary_texture
            if not tex_name:
                tex_name = obj.primary_texture or obj.secondary_texture

            instance = FigureInstance(positions, normals, triangles,
                                       obj.x, height, obj.y, yaw_deg=-obj.yaw_deg,   # угол в .mob — против часовой при взгляде сверху; виду нужен обратный знак (оси Z↔Y)
                                      
                                       uvs=uvs, texture_name=tex_name,
                                       texture_library=self.obj_textures,
                                       scene_obj=obj, bake_offset=bake,
                                       part_name=part_name)
            mv = self._morph_variants.get(((obj.template, tuple(obj.body_parts)), part_name))
            if mv:
                instance.morphs = mv
            self.figures.append(instance)
            instances.append(instance)

        self.obj_instances[id(obj)] = instances
        return True

    # ---- animation preview ----------------------------------------------
    # Plays a real .anm animation on a placed multi-part model (units). The
    # skeleton (.lnk parents + .bon offsets) and per-part rotations come from
    # anm_parser; the playback clock is the engine's (15 frames/s, wrapping).
    # Only rotations are used -- the engine ignores the translation track
    # ("TODO: translations from anm file") and per-vertex morph frames (present
    # in 222 of 22046 part files) are not rendered here.
    ANIMATION_FPS = 15.0

    def _anim_resources(self, template):
        """(AnimationSet, (parent_of, own_offsets, part_names)) or None."""
        cache = self.__dict__.setdefault('_anim_cache', {})
        if template in cache:
            return cache[template]
        result = None
        if self._figures_res_path is not None:
            res = None
            try:
                res = ResFile(str(self._figures_res_path))
                aset = anm_parser.AnimationSet(res, template)
                hier = mob_scene.resolve_model_hierarchy(template, res) if aset.names else None
                if aset.names and hier:
                    result = (aset, hier)
            except Exception:
                result = None
            finally:
                if res is not None:
                    try:
                        res.close()
                    except Exception:
                        pass
        cache[template] = result
        return result

    def animation_names(self, obj):
        """Names of the animations available for obj's model ([] if none)."""
        r = self._anim_resources(obj.template)
        return list(r[0].names) if r else []

    def animation_frame_count(self, obj, name):
        r = self._anim_resources(obj.template)
        return r[0].frame_count(name) if r else 0

    def play_animation(self, obj, name):
        r = self._anim_resources(obj.template)
        if not r or not r[0].has(name) or id(obj) not in self.obj_instances:
            return False
        anims = self.__dict__.setdefault('_anims', {})
        anims[id(obj)] = {'obj': obj, 'name': name, 'frame': 0.0}
        self._anim_last = time.monotonic()
        timer = self.__dict__.get('_anim_timer')
        if timer is None:
            timer = QTimer(self)
            timer.timeout.connect(self._anim_tick)
            self._anim_timer = timer
        timer.start(33)
        self._apply_pose(anims[id(obj)])
        self.update()
        return True

    def stop_animation(self, obj=None):
        anims = self.__dict__.setdefault('_anims', {})
        keys = [id(obj)] if obj is not None else list(anims)
        for k in keys:
            st = anims.pop(k, None)
            if st is None:
                continue
            for inst in self.obj_instances.get(k, ()):
                inst.pose = None
        if not anims:
            timer = self.__dict__.get('_anim_timer')
            if timer is not None:
                timer.stop()
        self.update()

    def is_animating(self, obj):
        return id(obj) in self.__dict__.get('_anims', {})

    def _apply_pose(self, st):
        obj = st['obj']
        r = self._anim_resources(obj.template)
        insts = self.obj_instances.get(id(obj))
        if not r or not insts:
            return
        aset, (parent_of, own, parts) = r
        pose = anm_parser.compute_pose(parts, parent_of, own, aset, st['name'], st['frame'])
        for inst in insts:
            inst.pose = pose.get(inst.part_name)

    def _anim_tick(self):
        anims = self.__dict__.get('_anims', {})
        now = time.monotonic()
        dt = max(0.0, now - getattr(self, '_anim_last', now))
        self._anim_last = now
        dead = []
        for k, st in anims.items():
            if k not in self.obj_instances:
                dead.append(k)
                continue
            r = self._anim_resources(st['obj'].template)
            n = r[0].frame_count(st['name']) if r else 0
            if n <= 0:
                dead.append(k)
                continue
            st['frame'] = (st['frame'] + self.ANIMATION_FPS * dt) % n
            self._apply_pose(st)
        for k in dead:
            anims.pop(k, None)
        if not anims:
            timer = self.__dict__.get('_anim_timer')
            if timer is not None:
                timer.stop()
        self.update()

    def _marker_height(self, obj):
        """Viewport height of a marker: lights/sounds/particles store an
        ABSOLUTE height, everything else an offset above the ground."""
        if mob_scene.KIND_FIELDS[obj.kind][3]:
            return obj.z
        ground_h = self.terrain.height_at_world(obj.x, obj.y) if self.terrain else 0.0
        return ground_h + obj.z

    def _instantiate_marker(self, obj):
        rings = []
        if obj.kind == 'light' and obj.radius:
            rings = [abs(obj.radius)]
        elif obj.kind == 'sound':
            rings = [r for r in (obj.radius, obj.radius2) if r and 0.05 < r < 300]
        area_rings = []
        if obj.kind == 'trap':
            for a in (obj.areas or []):
                ax, az, ar = a.get('x', 0.0), a.get('z', 0.0), a.get('radius', 0.0)
                gh = self.terrain.height_at_world(ax, az) if self.terrain else 0.0
                area_rings.append((ax, gh, az, ar))
        inst = MarkerInstance(obj, obj.x, self._marker_height(obj), obj.y, rings, area_rings)
        inst.hidden = not self.show_markers
        self.figures.append(inst)
        self.obj_instances[id(obj)] = [inst]
        return True

    def _reposition_object(self, obj):
        """Call after obj.x/y/z changed: moves its existing
        FigureInstance(s) without rebuilding their geometry."""
        if obj.kind in mob_scene.MARKER_KINDS:
            for inst in self.obj_instances.get(id(obj), ()):
                inst.x, inst.y, inst.z = obj.x, self._marker_height(obj), obj.y
            return
        ground_h = self.terrain.height_at_world(obj.x, obj.y) if self.terrain else 0.0
        height = ground_h + obj.z
        for inst in self.obj_instances.get(id(obj), ()):
            inst.x, inst.y, inst.z = obj.x, height, obj.y

    # ---- camera ------------------------------------------------------

    def toggle_top_view(self):
        self.top_view = not self.top_view
        if self.top_view:
            self._saved_pitch = self.pitch
            self.pitch = 89.9
        else:
            self.pitch = self._saved_pitch
        self.update()

    def _eye_position(self):
        yaw = math.radians(self.yaw)
        pitch = math.radians(self.pitch)
        ex = self.target[0] + self.distance * math.cos(pitch) * math.sin(yaw)
        ey = self.target[1] + self.distance * math.sin(pitch)
        ez = self.target[2] + self.distance * math.cos(pitch) * math.cos(yaw)
        return ex, ey, ez

    # ---- Qt/GL overrides -----------------------------------------------

    def _release_gl_lists(self, terrain_too=False):
        """Frees compiled display lists (figures, optionally terrain).
        Needs the widget's GL context; if it is not available yet the
        lists simply do not exist yet / die with the context."""
        try:
            self.makeCurrent()
        except Exception:
            pass
        try:
            FigureInstance.release_lists()
            if terrain_too and self.terrain is not None:
                self.terrain.release_lists()
        except Exception:
            pass
        try:
            self.doneCurrent()
        except Exception:
            pass

    def initializeGL(self):
        import crashguard
        try:
            crashguard.trace('OpenGL: %s / %s' % (gl.glGetString(gl.GL_VENDOR), gl.glGetString(gl.GL_RENDERER)))
        except Exception as ex:
            crashguard.trace('OpenGL: не удалось узнать (%s)' % ex)
        for _ in range(8):
            if not gl.glGetError():
                break
        gl.glClearColor(0.53, 0.72, 0.90, 1.0)  # sky color
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glEnable(gl.GL_LIGHTING)
        gl.glEnable(gl.GL_LIGHT0)
        gl.glLightfv(gl.GL_LIGHT0, gl.GL_POSITION, (0.3, 1.0, 0.5, 0.0))
        gl.glLightfv(gl.GL_LIGHT0, gl.GL_DIFFUSE, (1.0, 1.0, 0.95, 1.0))
        gl.glLightfv(gl.GL_LIGHT0, gl.GL_AMBIENT, (0.35, 0.35, 0.4, 1.0))
        gl.glEnable(gl.GL_COLOR_MATERIAL)
        gl.glColorMaterial(gl.GL_FRONT_AND_BACK, gl.GL_AMBIENT_AND_DIFFUSE)
        gl.glShadeModel(gl.GL_SMOOTH)

    def resizeGL(self, w, h):
        gl.glViewport(0, 0, max(w, 1), max(h, 1))

    def paintGL(self):
        try:
            self._paint_scene()
        except Exception as ex:      # ошибка GL не должна ронять программу окном-исключением
            if not getattr(self, '_gl_failed', False):
                self._gl_failed = True
                import traceback
                traceback.print_exc()
                self.statusChanged.emit('Ошибка OpenGL: %s (подробности в консоли)' % (ex.__class__.__name__,))

    def _paint_scene(self):
        # сбросить «залипшие» ошибки предыдущих вызовов: PyOpenGL проверяет glGetError
        # после каждого вызова и иначе приписал бы их glClear
        for _ in range(8):
            if not gl.glGetError():
                break
        tod = getattr(self, 'time_of_day', None)
        if tod is not None:
            lt = daylight.lighting(tod)
            gl.glClearColor(*lt['sky'])
        else:
            gl.glClearColor(0.53, 0.72, 0.90, 1.0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)

        w, h = max(self.width(), 1), max(self.height(), 1)
        gl.glMatrixMode(gl.GL_PROJECTION)
        gl.glLoadIdentity()
        glu.gluPerspective(50.0, w / h, 0.5, 2000.0)

        gl.glMatrixMode(gl.GL_MODELVIEW)
        gl.glLoadIdentity()
        ex, ey, ez = self._eye_position()
        glu.gluLookAt(ex, ey, ez,
                      self.target[0], self.target[1], self.target[2],
                      0.0, 1.0, 0.0)

        if tod is not None:
            gl.glLightfv(gl.GL_LIGHT0, gl.GL_POSITION, lt['dir'])
            gl.glLightfv(gl.GL_LIGHT0, gl.GL_DIFFUSE, lt['diffuse'])
            gl.glLightfv(gl.GL_LIGHT0, gl.GL_AMBIENT, lt['ambient'])
        else:
            gl.glLightfv(gl.GL_LIGHT0, gl.GL_POSITION, (0.3, 1.0, 0.5, 0.0))
            gl.glLightfv(gl.GL_LIGHT0, gl.GL_DIFFUSE, (1.0, 1.0, 0.95, 1.0))
            gl.glLightfv(gl.GL_LIGHT0, gl.GL_AMBIENT, (0.35, 0.35, 0.4, 1.0))

        if self.terrain is not None:
            self.terrain.draw()

        for figure in self.figures:
            figure.draw()

        if self.terrain_mode and self._hover is not None and self.terrain is not None:
            self._draw_brush_ring()
        self._draw_patrols()
        self._draw_zone_exits()
        self._draw_ai_overlay()

    def set_ai_overlay(self, rgba, alpha=0.45):
        """rgba: (h, w, 4) цвета клеток AI-графа (клетка = 4 ед.) или None, чтобы убрать наложение."""
        if rgba is not None:
            rgba = rgba.copy()
            rgba[..., 3] *= alpha
        self._ai_overlay = None if rgba is None else (rgba, alpha)
        if getattr(self, '_ai_list', None) is not None:
            self._ai_trash = getattr(self, '_ai_trash', []) + [self._ai_list]
        self._ai_list = None          # пересоздать список отрисовки
        self.update()

    def _draw_ai_overlay(self):
        for lst in getattr(self, '_ai_trash', []):
            gl.glDeleteLists(lst, 1)
        self._ai_trash = []
        ov = getattr(self, '_ai_overlay', None)
        if ov is None or self.terrain is None:
            return
        rgba, alpha = ov
        if getattr(self, '_ai_list', None) is None:
            lst = gl.glGenLists(1)
            gl.glNewList(lst, gl.GL_COMPILE)
            hh, ww = rgba.shape[:2]
            hf = self.terrain.height_at_world
            c = 4.0
            gl.glBegin(gl.GL_QUADS)
            for y in range(hh):
                for x in range(ww):
                    col = rgba[y, x]
                    if col[3] <= 0:
                        continue
                    gl.glColor4f(float(col[0]), float(col[1]), float(col[2]), float(col[3]))
                    x0, y0, x1, y1 = x * c, y * c, x * c + c, y * c + c
                    for xx, yy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                        gl.glVertex3f(xx, hf(xx, yy) + 0.12, yy)
            gl.glEnd()
            gl.glEndList()
            self._ai_list = lst
        gl.glDisable(gl.GL_LIGHTING)
        gl.glDisable(gl.GL_TEXTURE_2D)
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
        gl.glDepthMask(gl.GL_FALSE)
        gl.glColor4f(1, 1, 1, 1)
        gl.glCallList(self._ai_list)
        gl.glDepthMask(gl.GL_TRUE)
        gl.glDisable(gl.GL_BLEND)

    def set_zone_exits(self, exits):
        """exits: list of (label, kind, x1, y1, x2, y2), kind 'deploy' (green) or 'remove' (orange).
        Shown as a translucent floor patch + a low wall along the outline (the spark wall's place is not known)."""
        self.zone_exits = list(exits or [])
        self.update()

    def _draw_zone_exits(self):
        ex = getattr(self, 'zone_exits', None)
        if not ex or self.terrain is None:
            return
        gl.glDisable(gl.GL_LIGHTING)
        gl.glDisable(gl.GL_TEXTURE_2D)
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
        gl.glDepthMask(gl.GL_FALSE)
        h = self.terrain.height_at_world
        for _label, kind, x1, y1, x2, y2 in ex:
            col = (0.2, 0.9, 0.2) if kind == 'deploy' else (1.0, 0.55, 0.1)
            n = 12
            gl.glColor4f(col[0], col[1], col[2], 0.25)
            gl.glBegin(gl.GL_QUADS)
            for i in range(n):
                for j in range(n):
                    xa, xb = x1 + (x2 - x1) * i / n, x1 + (x2 - x1) * (i + 1) / n
                    ya, yb = y1 + (y2 - y1) * j / n, y1 + (y2 - y1) * (j + 1) / n
                    for (xx, yy) in ((xa, ya), (xb, ya), (xb, yb), (xa, yb)):
                        gl.glVertex3f(xx, h(xx, yy) + 0.15, yy)
            gl.glEnd()
            gl.glColor4f(col[0], col[1], col[2], 0.45)
            gl.glBegin(gl.GL_QUADS)
            pts = [(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)]
            for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
                steps = max(2, int(math.hypot(xb - xa, yb - ya)))
                for k in range(steps):
                    p0 = (xa + (xb - xa) * k / steps, ya + (yb - ya) * k / steps)
                    p1 = (xa + (xb - xa) * (k + 1) / steps, ya + (yb - ya) * (k + 1) / steps)
                    h0, h1 = h(*p0), h(*p1)
                    gl.glVertex3f(p0[0], h0, p0[1]); gl.glVertex3f(p1[0], h1, p1[1])
                    gl.glVertex3f(p1[0], h1 + 2.5, p1[1]); gl.glVertex3f(p0[0], h0 + 2.5, p0[1])
            gl.glEnd()
        gl.glDepthMask(gl.GL_TRUE)
        gl.glDisable(gl.GL_BLEND)

    # ---- selection / editing (move, duplicate, delete, save) -----------
    # A plain left-click (not a drag) picks the object under the cursor;
    # the picked object gets a bright wireframe outline. Editing commands
    # act on self.selected_obj (a mob_scene.SceneObject) and, through
    # self.mob_doc, on the real parsed .mob field tree -- so Save writes
    # out actual, valid changes, not just a moved-around 3D view.

    def _camera_basis(self):
        """(eye, forward, right, up) unit vectors for the current camera
        -- used both by paintGL (indirectly, via gluLookAt) and by click
        picking, computed the same way so a picked ray always matches
        what's on screen."""
        ex, ey, ez = self._eye_position()
        tx, ty, tz = self.target
        fx, fy, fz = tx - ex, ty - ey, tz - ez
        flen = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
        fx, fy, fz = fx / flen, fy / flen, fz / flen
        # world up = (0,1,0); right = forward x worldUp... but that
        # degenerates when looking straight up/down, which is exactly
        # top_view -- use the same formula gluLookAt itself would use
        # internally, it's well-defined as long as forward isn't
        # parallel to world up, which the pitch clamp (5..89.9) ensures.
        ux, uy, uz = 0.0, 1.0, 0.0
        rx, ry, rz = fy * uz - fz * uy, fz * ux - fx * uz, fx * uy - fy * ux
        rlen = math.sqrt(rx * rx + ry * ry + rz * rz) or 1.0
        rx, ry, rz = rx / rlen, ry / rlen, rz / rlen
        upx, upy, upz = ry * fz - rz * fy, rz * fx - rx * fz, rx * fy - ry * fx
        return (ex, ey, ez), (fx, fy, fz), (rx, ry, rz), (upx, upy, upz)

    def _pick_ray(self, pos):
        """World-space ray (origin, direction) through screen point pos,
        matching paintGL's gluPerspective(50, aspect, ...) exactly (same
        standard perspective-unprojection formula, done in plain Python
        instead of querying GL matrices so it works without a current
        GL context)."""
        w, h = max(self.width(), 1), max(self.height(), 1)
        eye, fwd, right, up = self._camera_basis()
        fov_y = 50.0
        tan_half = math.tan(math.radians(fov_y) / 2.0)
        aspect = w / h
        ndc_x = (2.0 * pos.x() / w) - 1.0
        ndc_y = 1.0 - (2.0 * pos.y() / h)
        dx = fwd[0] + right[0] * ndc_x * tan_half * aspect + up[0] * ndc_y * tan_half
        dy = fwd[1] + right[1] * ndc_x * tan_half * aspect + up[1] * ndc_y * tan_half
        dz = fwd[2] + right[2] * ndc_x * tan_half * aspect + up[2] * ndc_y * tan_half
        dlen = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
        return eye, (dx / dlen, dy / dlen, dz / dlen)

    @staticmethod
    def _ray_sphere_closest_t(origin, direction, center, radius):
        """Returns the ray parameter t (along direction, t>=0) of the
        closest approach to `center`, and that closest distance -- used
        both for an exact hit (distance <= radius) and, failing that, as
        a forgiving "nearly clicked it" fallback."""
        ox, oy, oz = origin
        dx, dy, dz = direction
        cx, cy, cz = center
        lx, ly, lz = cx - ox, cy - oy, cz - oz
        t = lx * dx + ly * dy + lz * dz
        t = max(t, 0.0)
        px, py, pz = ox + dx * t, oy + dy * t, oz + dz * t
        dist = math.sqrt((px - cx) ** 2 + (py - cy) ** 2 + (pz - cz) ** 2)
        return t, dist

    def _pick_instance(self, pos):
        """Returns the FigureInstance under screen point pos (nearest
        exact bounding-sphere hit; if none, the nearest near-miss within
        3x its radius, so small/thin models are still clickable), or
        None."""
        origin, direction = self._pick_ray(pos)
        best = None
        best_t = None
        best_margin_hit = None
        best_margin_t = None
        for inst in self.figures:
            if getattr(inst, 'hidden', False):
                continue
            center, radius = inst.world_bounds()
            t, dist = self._ray_sphere_closest_t(origin, direction, center, radius)
            if dist <= radius:
                if best_t is None or t < best_t:
                    best, best_t = inst, t
            elif dist <= radius * 3.0:
                if best_margin_t is None or t < best_margin_t:
                    best_margin_hit, best_margin_t = inst, t
        return best or best_margin_hit

    def set_time_of_day(self, hour):
        """Предпросмотр освещения: hour 0..24 или None (обычный свет)."""
        self.time_of_day = hour
        self.update()

    def set_object_filter(self, kinds=None, text=''):
        """Скрывает объекты, не подходящие под фильтр (только показ, в файл ничего не пишется).
        kinds -- набор видов (object/unit/lever/... ) или None = все; text -- часть имени/шаблона/ID."""
        text = (text or '').strip().lower()
        shown = 0
        for insts in list(self.obj_instances.values()):
            for inst in insts:
                o = inst.scene_obj
                ok = (kinds is None or o.kind in kinds)
                if ok and text:
                    ok = text in ('%s %s %s' % (o.name or '', o.template or '', o.nid if o.nid is not None else '')).lower()
                if o.kind in mob_scene.MARKER_KINDS and not self.show_markers:
                    ok = False
                inst.hidden = not ok
                shown += 1 if ok else 0
        self._filter_active = kinds is not None or bool(text)
        self.update()
        return shown

    def set_markers_visible(self, visible):
        """Shows/hides light, sound, particle and trap markers (hidden ones
        can't be picked either)."""
        self.show_markers = bool(visible)
        for inst in self.figures:
            if isinstance(inst, MarkerInstance):
                inst.hidden = not self.show_markers
        self.update()

    def selected_marker_info(self):
        """(kind, text) describing the selected marker's editable parameters,
        or None when the selection isn't a light/sound/particle."""
        o = self.selected_obj
        if o is None or o.kind not in ('light', 'sound', 'particle'):
            return None
        return o.kind, mob_scene.format_marker_params(o)

    def apply_marker_params(self, text):
        """Applies text typed for the selected marker (see
        mob_scene.parse_marker_params), rebuilds its drawing, autosaves."""
        o = self.selected_obj
        if o is None or self.mob_doc is None:
            return
        params = mob_scene.parse_marker_params(o.kind, text)   # may raise ValueError
        self.mob_doc.set_marker_param(o, **params)
        for inst in self.obj_instances.pop(id(o), ()):
            if inst in self.figures:
                self.figures.remove(inst)
        self._instantiate_marker(o)
        self._set_selection(o)
        self._edited()
        self.statusChanged.emit('Параметры изменены: %s «%s»' % (o.kind, o.name))

    def _set_selection(self, scene_obj):
        for inst in self.figures:
            inst.selected = False
        self.selected_obj = scene_obj
        if scene_obj is not None:
            for inst in self.obj_instances.get(id(scene_obj), ()):
                inst.selected = True
        self.update()

    def _handle_click(self, pos):
        cb = getattr(self, 'pick_callback', None)
        if cb is not None:
            hit = self._terrain_hit(pos)
            if hit is not None:
                self.pick_callback = None
                cb(hit[0], hit[1])
                return
        inst = self._pick_instance(pos)
        scene_obj = inst.scene_obj if inst is not None else None
        self._set_selection(scene_obj)
        if scene_obj is not None:
            extra = ''
            if scene_obj.kind in ('light', 'sound', 'particle'):
                extra = ' [параметры: %s]' % mob_scene.format_marker_params(scene_obj)
            self.statusChanged.emit(
                'Выбран: %s "%s" (ID %s)%s — M передвинуть сюда, R повернуть, Ctrl+D дублировать, Del удалить'
                % (scene_obj.kind, scene_obj.name or scene_obj.template, scene_obj.nid, extra)
            )
        else:
            self.statusChanged.emit('Выделение снято')

    def _edited(self):
        """Called after EVERY edit: schedules a (debounced, ~1 s) autosave so
        a crash loses at most the last moment of work."""
        if self.mob_doc is None:
            return
        if self._autosave_timer is None:
            self._autosave_timer = QTimer(self)
            self._autosave_timer.setSingleShot(True)
            self._autosave_timer.timeout.connect(self._do_autosave)
        self._autosave_timer.start(1000)

    def _do_autosave(self):
        doc = self.mob_doc
        if doc is None or not doc.dirty:
            return
        try:
            doc.autosave()
        except Exception as ex:
            self.statusChanged.emit('Автосохранение не удалось: %s' % ex)

    def flush_autosave(self):
        if self._autosave_timer is not None:
            self._autosave_timer.stop()
        self._do_autosave()

    def mob_is_dirty(self):
        return self.mob_doc is not None and self.mob_doc.dirty

    def move_selected_to_target(self):
        """Moves the selected object to the current camera target point
        (self.target -- the orbit pivot, which panning already lets the
        person aim anywhere), snapping its height to the real terrain
        plus the object's own original height offset (same convention
        load_mob_objects places everything with)."""
        if self.selected_obj is None or self.mob_doc is None:
            self.statusChanged.emit('Сначала выбери объект (щёлкни по нему)')
            return
        obj = self.selected_obj
        new_x, new_y = self.target[0], self.target[2]
        self.mob_doc.move_object(obj, new_x, new_y, obj.z)
        self._reposition_object(obj)
        self._edited()
        self.update()
        self.statusChanged.emit('Перемещено: %s "%s"' % (obj.kind, obj.name or obj.template))

    def nudge_selected(self, dx=0.0, dy=0.0, dz=0.0):
        if self.selected_obj is None or self.mob_doc is None:
            return
        obj = self.selected_obj
        self.mob_doc.move_object(obj, obj.x + dx, obj.y + dy, obj.z + dz)
        self._reposition_object(obj)
        self._edited()
        self.update()

    def rotate_selected(self, delta_deg=None, yaw_deg=None):
        """Поворот выбранного объекта вокруг вертикали (на delta_deg или до yaw_deg); пишется в ID_OBJROTATION."""
        if self.selected_obj is None or self.mob_doc is None:
            self.statusChanged.emit('Сначала выбери объект (щёлкни по нему)')
            return
        obj = self.selected_obj
        try:
            yaw = self.mob_doc.rotate_object(obj, delta_deg=delta_deg, yaw_deg=yaw_deg)
        except ValueError as ex:
            self.statusChanged.emit('%s: %s' % (obj.name or obj.template, ex))
            return
        for inst in self.obj_instances.get(id(obj), ()):
            inst.yaw_deg = -yaw
        self._edited()
        self.update()
        self.statusChanged.emit('Повёрнут: %s "%s", угол %.1f°' % (obj.kind, obj.name or obj.template, yaw))

    def duplicate_selected(self):
        if self.selected_obj is None or self.mob_doc is None:
            self.statusChanged.emit('Сначала выбери объект (щёлкни по нему)')
            return
        new_obj = self.mob_doc.duplicate_object(self.selected_obj)
        self._edited()
        # The template is already resolved/cached (it's a copy of an
        # object that's already on screen), so no figures.res needed.
        if self._instantiate_object(new_obj, None):
            self._set_selection(new_obj)
            self.statusChanged.emit('Дублировано: %s "%s" (NID %s)' % (new_obj.kind, new_obj.name, new_obj.nid))
        else:
            self.statusChanged.emit('Дублировано в данных, но не удалось отрисовать (обратись к модели заново)')
        self.update()

    def close_object_textures(self):
        """Releases the open textures.res handle (needed before the file is rewritten on Windows)."""
        if self.obj_textures is not None:
            self.obj_textures.close()

    def reopen_object_textures(self):
        """Re-reads textures.res after it was changed and re-points every placed model at the new library."""
        path = getattr(self, '_obj_tex_path', None)
        if path is None:
            return
        self._release_gl_lists()
        self.obj_textures = ObjectTextureLibrary(path)
        for f in self.figures:
            f.texture_library = self.obj_textures
        self._mesh_cache = {}
        self._morph_variants = {}
        self.update()

    def create_object(self, kind, opts):
        """Creates a brand-new object of `kind` at the point the camera looks
        at (see mob_factory.create for opts), selects and draws it."""
        import mob_factory
        if self.mob_doc is None:
            self.statusChanged.emit('Сначала открой .mob зоны')
            return None
        x, h, y = self.target[0], self.target[1], self.target[2]
        if self.terrain is not None:
            try:
                h = self.terrain.height_at_world(x, y)
            except Exception:
                pass
        z = (h + 1.0) if kind in ('light', 'sound', 'particle') else 0.0
        new_obj = mob_factory.create(self.mob_doc, kind, (x, y, z), **opts)
        self._edited()
        res = None
        try:
            res = ResFile(str(self._figures_res_path)) if self._figures_res_path else None
            ok = self._instantiate_object(new_obj, res)
        finally:
            if res is not None:
                res.close()
        self._set_selection(new_obj)
        self.statusChanged.emit('Создано: %s «%s»%s' % (new_obj.kind, new_obj.name,
                                '' if ok else ' (в данных есть, но модель не отрисована)'))
        self.update()
        return new_obj

    def remove_objects(self, objs):
        """Deletes many placed objects at once (used by the load/thinning
        dialog). Returns how many were removed."""
        if self.mob_doc is None or not objs:
            return 0
        gone = set()
        for obj in objs:
            for inst in self.obj_instances.pop(id(obj), ()):
                gone.add(id(inst))
            self.mob_doc.remove_object(obj)
        if self.selected_obj is not None and self.selected_obj not in self.mob_doc.objects:
            self._set_selection(None)
        self.figures = [f for f in self.figures if id(f) not in gone]
        self._edited()
        self.update()
        self.statusChanged.emit('Удалено объектов: %d' % len(objs))
        return len(objs)

    def delete_selected(self):
        if self.selected_obj is None or self.mob_doc is None:
            self.statusChanged.emit('Сначала выбери объект (щёлкни по нему)')
            return
        obj = self.selected_obj
        for inst in self.obj_instances.pop(id(obj), ()):
            if inst in self.figures:
                self.figures.remove(inst)
        self.mob_doc.remove_object(obj)
        self._edited()
        self._set_selection(None)
        self.update()
        self.statusChanged.emit('Удалено: %s "%s"' % (obj.kind, obj.name or obj.template))

    def save_mob(self, path=None):
        if self.mob_doc is None:
            self.statusChanged.emit('Нет загруженного .mob для сохранения')
            return None
        if self._autosave_timer is not None:
            self._autosave_timer.stop()
        out_path = self.mob_doc.save(path)
        self.statusChanged.emit('Сохранено: %s (копия оригинала — .bak рядом, если файл перезаписан впервые)' % out_path)
        return out_path

    # ---- terrain editing -----------------------------------------------
    # Pick a brush (toolbar / keys), then LEFT-drag over the ground to paint;
    # Ctrl+left-drag orbits the camera while a brush is active.

    BRUSH_NAMES = {'raise': 'поднять', 'lower': 'опустить', 'smooth': 'сгладить', 'flatten': 'выровнять',
                   'water': 'вода', 'unwater': 'убрать воду', 'paint': 'плитки',
                   'ai_close': 'граф ИИ: нельзя ходить', 'ai_open': 'граф ИИ: можно ходить'}
    graph_brush_cb = None        # функция (режим, x, y, радиус), её задаёт окно «Граф ИИ»

    def reload_ground_textures(self):
        """После переноса текстуры: перечитать исходные текстуры земли и перепечь все сектора."""
        t = self.terrain
        if t is None or not self.mpr_path:
            return
        res_path = self._find_textures_res(Path(self.mpr_path))
        if not res_path or t.mpr.n_texture == 0:
            return
        self.close_object_textures()
        try:
            with ResFile(str(res_path)) as res:
                t.sources = terrain_texture._load_source_textures(res, t.mpr.zone_name, t.mpr.n_texture)
        finally:
            self.reopen_object_textures()
        for k in t.mpr.sectors:
            t.set_image(k, terrain_texture.bake_sector(t.sources, t.mpr, k))
        t.rebuild(set(t.mpr.sectors))
        self._mpr_edited()
        self.update()

    def set_paint(self, texture, index, rotation=0):
        """Параметры кисти «плитки»: текстура (файл <зона>NNN.mmp), номер плитки 0–63 в ней, поворот."""
        self.paint_tile_spec = (int(texture), int(index), int(rotation))
        self.set_terrain_mode('paint')

    def set_water(self, level, material):
        """Параметры кисти «вода»: уровень (мировые единицы) и номер материала воды."""
        self.water_level, self.water_material = float(level), int(material)
        self.set_terrain_mode('water')

    def set_terrain_mode(self, mode):
        if mode is not None and self.terrain is None:
            self.statusChanged.emit('Сначала открой рельеф (.mpr)')
            return
        self.terrain_mode = mode
        self._hover = None
        if mode == 'flatten' and self.flatten_level is None and self.terrain is not None:
            self.flatten_level = self.terrain.height_at_world(self.target[0], self.target[2])
        self.statusChanged.emit(
            'Кисть: %s (радиус %.0f, сила %.1f; [ ] — радиус, - = — сила). Левая кнопка — рисовать, Ctrl+левая — вращать камеру'
            % (self.BRUSH_NAMES[mode], self.brush_radius, self.brush_strength) if mode else 'Кисть выключена')
        self.update()

    def _terrain_hit(self, pos):
        """(x, mob_y, height) where the mouse ray meets the ground, or None."""
        if self.terrain is None:
            return None
        mpr = self.terrain.mpr
        (ox, oy, oz), (dx, dy, dz) = self._pick_ray(pos)
        t, step, far = 0.0, 1.0, self.distance * 4.0 + 200.0

        def below(tt):
            x, z = ox + dx * tt, oz + dz * tt
            if not (0 <= x <= mpr.world_w and 0 <= z <= mpr.world_h):
                return None
            return (oy + dy * tt) - self.terrain.height_at_world(x, z)

        prev_t, prev_d = None, None
        while t < far:
            d = below(t)
            if d is not None:
                if d <= 0 and prev_d is not None and prev_d > 0:
                    lo, hi = prev_t, t
                    for _ in range(14):
                        mid = (lo + hi) / 2.0
                        dm = below(mid)
                        if dm is None or dm > 0:
                            lo = mid
                        else:
                            hi = mid
                    x, z = ox + dx * hi, oz + dz * hi
                    return x, z, self.terrain.height_at_world(x, z)
                prev_t, prev_d = t, d
            else:
                prev_t, prev_d = None, None
            t += step
        return None

    PATROL_COLORS = ((1.0, 0.3, 0.3), (0.3, 1.0, 0.3), (0.3, 0.6, 1.0), (1.0, 0.9, 0.2), (1.0, 0.4, 1.0))

    def _draw_patrols(self):
        """Patrol routes of the selected unit (patrol points hold ABSOLUTE heights)."""
        o = self.selected_obj
        if o is None or o.kind != 'unit' or o.field is None:
            return
        gl.glDisable(gl.GL_LIGHTING)
        gl.glLineWidth(2.0)
        for i, slot in enumerate(unit_behavior.slots(o.field)):
            pts = unit_behavior.read_slot(slot)['points']
            if not pts:
                continue
            gl.glColor3f(*self.PATROL_COLORS[i % 5])
            gl.glBegin(gl.GL_LINE_STRIP)
            for x, y, z in pts:
                gl.glVertex3f(x, z + 0.4, y)
            gl.glEnd()
            gl.glPointSize(7.0)
            gl.glBegin(gl.GL_POINTS)
            for x, y, z in pts:
                gl.glVertex3f(x, z + 0.4, y)
            gl.glEnd()
        gl.glEnable(gl.GL_LIGHTING)

    PROPS_KINDS = ('object', 'lever', 'torch', 'trap', 'unit')

    def edit_properties(self, parent=None):
        """Opens the properties dialog (lever / torch / trap settings, common fields)
        for the selected object and refreshes its drawing (trap zones may have changed)."""
        o = self.selected_obj
        if o is None or o.kind not in self.PROPS_KINDS or self.mob_doc is None:
            self.statusChanged.emit('Выбери кликом декорацию, рычаг, факел, ловушку или существо')
            return False
        from props_dialog import PropsDialog
        dlg = PropsDialog(o, parent)
        if dlg.exec() != PropsDialog.Accepted:
            return False
        import object_props
        name_f = mob_parser_find(o.field, 'ID_OBJNAME')
        o.name = name_f.value if name_f is not None else o.name
        if o.kind == 'trap':
            o.areas = [{'x': a[0], 'z': a[1], 'radius': a[2]}
                       for a in object_props.read(o.field, 'trap')['areas']]
            for inst in self.obj_instances.pop(id(o), ()):
                if inst in self.figures:
                    self.figures.remove(inst)
            self._instantiate_marker(o)
            self._set_selection(o)
        self.mob_doc.dirty = True
        self._edited()
        self.update()
        self.statusChanged.emit('Свойства изменены: %s «%s»' % (o.kind, o.name))
        return True

    def show_animation_dialog(self, parent=None):
        """Opens the (non-modal) animation preview for the selected unit /
        multi-part object."""
        o = self.selected_obj
        if o is None or self.mob_doc is None:
            self.statusChanged.emit('Выбери кликом существо (юнита)')
            return False
        if not self.animation_names(o):
            self.statusChanged.emit('У модели "%s" нет анимаций' % o.template)
            return False
        from anim_dialog import AnimationDialog
        old = self.__dict__.get('_anim_dialog')
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        dlg = AnimationDialog(self, o, parent)
        self._anim_dialog = dlg
        dlg.show()
        return True

    def edit_behavior(self, parent=None):
        """Opens the behaviour dialog for the selected unit; edits go straight
        to the .mob field tree (autosaved like every other edit)."""
        o = self.selected_obj
        if o is None or o.kind != 'unit' or self.mob_doc is None:
            self.statusChanged.emit('Выбери кликом существо (юнита)')
            return False
        from behavior_dialog import BehaviorDialog
        dlg = BehaviorDialog(o, self, parent)
        if dlg.exec() != BehaviorDialog.Accepted:
            return False
        self.mob_doc.dirty = True
        self._edited()
        self.update()
        self.statusChanged.emit('Поведение изменено: %s' % (o.name or o.template))
        return True

    def _draw_brush_ring(self):
        x, y = self._hover
        gl.glDisable(gl.GL_LIGHTING)
        gl.glLineWidth(2.0)
        gl.glColor3f(1.0, 0.9, 0.1)
        gl.glBegin(gl.GL_LINE_LOOP)
        for i in range(64):
            a = 2 * math.pi * i / 64
            px, py = x + math.cos(a) * self.brush_radius, y + math.sin(a) * self.brush_radius
            gl.glVertex3f(px, self.terrain.height_at_world(px, py) + 0.15, py)
        gl.glEnd()
        gl.glEnable(gl.GL_LIGHTING)

    def _paint_at(self, pos):
        hit = self._terrain_hit(pos)
        if hit is None:
            return
        x, y, h = hit
        self._hover = (x, y)
        if self.terrain_mode in ('ai_close', 'ai_open'):
            if self.graph_brush_cb is not None:
                self.graph_brush_cb(self.terrain_mode, x, y, self.brush_radius)
            self.update()
            return
        if self.terrain_mode == 'water':
            lvl = getattr(self, 'water_level', None)
            if lvl is None:
                lvl = h + 0.3
            touched = terrain_edit.add_water(self.terrain.mpr, x, y, self.brush_radius, lvl,
                                             getattr(self, 'water_material', terrain_edit.water_materials(
                                                 self.terrain.mpr)[0][0]))
            self.terrain.rebuild(touched)
            self._brush_touched |= touched
            self._mpr_edited()
            self.update()
            return
        if self.terrain_mode == 'paint':
            tex, idx, rot = getattr(self, 'paint_tile_spec', (0, 0, 0))
            mpr = self.terrain.mpr
            touched = terrain_edit.paint_tiles(mpr, x, y, self.brush_radius, tex, idx, rot)
            if self.terrain.sources:
                for k in touched:
                    self.terrain.set_image(k, terrain_texture.bake_sector(self.terrain.sources, mpr, k))
            self.terrain.rebuild(touched)
            self._brush_touched |= touched
            self._mpr_edited()
            self.update()
            return
        if self.terrain_mode == 'unwater':
            touched = terrain_edit.remove_water(self.terrain.mpr, x, y, self.brush_radius)
            self.terrain.rebuild(touched)
            self._brush_touched |= touched
            self._mpr_edited()
            self.update()
            return
        touched = terrain_edit.apply_brush(
            self.terrain.mpr, x, y, self.brush_radius, self.terrain_mode,
            strength=(self.brush_strength if self.terrain_mode in ('raise', 'lower') else min(1.0, self.brush_strength)),
            level=self.flatten_level)
        self.terrain.rebuild(touched)
        self._brush_touched |= touched
        self._mpr_edited()
        self.update()

    def _after_stroke(self):
        """Objects stand on the ground by an offset, so after a stroke they follow the new terrain."""
        if self.mob_doc is not None and self.terrain_mode not in ('ai_close', 'ai_open'):
            for obj in self.mob_doc.objects:
                self._reposition_object(obj)
        self._brush_touched = set()
        self.update()

    def _mpr_edited(self):
        self.mpr_dirty = True
        if self._mpr_timer is None:
            self._mpr_timer = QTimer(self)
            self._mpr_timer.setSingleShot(True)
            self._mpr_timer.timeout.connect(self._do_mpr_autosave)
        self._mpr_timer.start(3000)

    def _do_mpr_autosave(self):
        if self.terrain is None or not self.mpr_dirty or not self.mpr_path:
            return
        try:
            mpr_writer.write(self.terrain.mpr, safesave.autosave_path(self.mpr_path))
        except Exception as ex:
            self.statusChanged.emit('Автосохранение рельефа не удалось: %s' % ex)

    def mpr_is_dirty(self):
        return self.terrain is not None and self.mpr_dirty

    def flush_mpr_autosave(self):
        if self._mpr_timer is not None:
            self._mpr_timer.stop()
        self._do_mpr_autosave()

    def save_mpr(self, path=None):
        if self.terrain is None:
            self.statusChanged.emit('Нет загруженного рельефа')
            return None
        out = str(path or self.mpr_path)
        if self._mpr_timer is not None:
            self._mpr_timer.stop()
        safesave.backup_once(out)
        mpr_writer.write(self.terrain.mpr, out)
        safesave.clear_autosave(out)
        self.mpr_path = out
        self.mpr_dirty = False
        self.statusChanged.emit('Рельеф сохранён: %s' % out)
        return out

    def set_brush(self, radius=None, strength=None):
        if radius is not None:
            self.brush_radius = max(1.0, min(40.0, radius))
        if strength is not None:
            self.brush_strength = max(0.1, min(10.0, strength))
        if self.terrain_mode:
            self.statusChanged.emit('Кисть: радиус %.0f, сила %.1f' % (self.brush_radius, self.brush_strength))
        self.update()

    # ---- mouse / camera controls ----------------------------------------
    # Left drag: orbit. Right/middle drag: pan. Wheel: zoom.
    # This mirrors the control scheme used by MapED/ZoneView so it feels
    # familiar, while 'T' snaps to a clean top-down view for placement.

    def mousePressEvent(self, event):
        self._last_pos = event.position().toPoint()
        self._press_pos = self._last_pos
        if event.button() == Qt.LeftButton:
            if self.terrain_mode and not (event.modifiers() & Qt.ControlModifier):
                self._painting = True
                self._paint_at(self._last_pos)
            else:
                self._dragging_rotate = True
        elif event.button() in (Qt.RightButton, Qt.MiddleButton):
            self._dragging_pan = True

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._painting:
            self._painting = False
            self._after_stroke()
            return
        if event.button() == Qt.LeftButton:
            self._dragging_rotate = False
            # A left click that barely moved is a pick, not a camera
            # orbit -- the tiny movement during the click is harmless.
            pos = event.position().toPoint()
            moved = (pos - self._press_pos).manhattanLength() if hasattr(self, '_press_pos') else 999
            if moved <= 4:
                self._handle_click(pos)
        elif event.button() in (Qt.RightButton, Qt.MiddleButton):
            self._dragging_pan = False

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        dx = pos.x() - self._last_pos.x()
        dy = pos.y() - self._last_pos.y()
        self._last_pos = pos

        if self._painting:
            self._paint_at(pos)
        elif self.terrain_mode and not self._dragging_rotate and not self._dragging_pan:
            hit = self._terrain_hit(pos)
            self._hover = (hit[0], hit[1]) if hit else None
            self.update()
        if self._painting:
            pass
        elif self._dragging_rotate and not self.top_view:
            self.yaw = (self.yaw - dx * 0.4) % 360.0
            self.pitch = max(5.0, min(89.0, self.pitch - dy * 0.4))
            self.update()
        elif self._dragging_pan:
            yaw = math.radians(self.yaw)
            right = (math.cos(yaw), 0.0, -math.sin(yaw))
            fwd = (math.sin(yaw), 0.0, math.cos(yaw))
            scale = self.distance * 0.0015
            self.target[0] -= right[0] * dx * scale - fwd[0] * dy * scale
            self.target[2] -= right[2] * dx * scale - fwd[2] * dy * scale
            self.update()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        factor = 0.9 if delta > 0 else 1.1
        self.distance = max(5.0, min(1500.0, self.distance * factor))
        self.update()

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        step = 2.0 if (mods & Qt.ShiftModifier) else 0.5
        if key == Qt.Key_T:
            self.toggle_top_view()
        elif key == Qt.Key_Delete:
            self.delete_selected()
        elif key == Qt.Key_D and (mods & Qt.ControlModifier):
            self.duplicate_selected()
        elif key == Qt.Key_M:
            self.move_selected_to_target()
        elif key == Qt.Key_R:
            # R — на 15° против часовой, Shift+R — по часовой, Ctrl — на 90°, Alt — на 1°
            d = 90.0 if (mods & Qt.ControlModifier) else (1.0 if (mods & Qt.AltModifier) else 15.0)
            self.rotate_selected(delta_deg=-d if (mods & Qt.ShiftModifier) else d)
        elif key == Qt.Key_S and (mods & Qt.ControlModifier):
            self.save_mob()
        elif key == Qt.Key_BracketLeft:
            self.set_brush(radius=self.brush_radius - 1)
        elif key == Qt.Key_BracketRight:
            self.set_brush(radius=self.brush_radius + 1)
        elif key == Qt.Key_Minus:
            self.set_brush(strength=self.brush_strength - 0.25)
        elif key == Qt.Key_Equal:
            self.set_brush(strength=self.brush_strength + 0.25)
        elif key == Qt.Key_Escape and self.terrain_mode:
            self.set_terrain_mode(None)
        elif key in (Qt.Key_PageUp, Qt.Key_PageDown):
            # height: offset above ground for objects, absolute for lights/sounds/particles
            self.nudge_selected(dz=(0.25 if not (mods & Qt.ShiftModifier) else 1.0)
                                * (1 if key == Qt.Key_PageUp else -1))
        elif key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            dx = (key == Qt.Key_Right) - (key == Qt.Key_Left)
            dy = (key == Qt.Key_Up) - (key == Qt.Key_Down)
            self.nudge_selected(dx=dx * step, dy=dy * step)
        else:
            super().keyPressEvent(event)


if USE_GL:
    Viewport = _ViewportCore
else:
    from soft_viewport import SoftMixin

    class Viewport(SoftMixin, _ViewportCore):
        pass
