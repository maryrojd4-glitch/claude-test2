"""Мини-карта зоны: вид сверху 256x256 из текстур земли, рельефа (тени) и воды.

Игра берёт мини-карту из textures.res (имя задаётся в map.txt строкой «#maps»: размер в секторах, затем
«<миникарта> <картинка заданий>»), например zone1map.mmp. Картинка всегда 256x256: зона вписана по большей стороне
в левый верхний угол, остальное чёрное (проверено на zone1map: 8x6 секторов -> 256x192 содержимого)."""
import numpy as np
from PIL import Image

import mpr_parser
import terrain_texture

SIZE = 256
V = mpr_parser.N_VERTEX - 1          # 32 клетки рельефа на сектор


def _grids(mpr):
    """Высоты суши и воды в виде массивов (H, W), строка 0 = север."""
    W, H = mpr.n_x_sector * V, mpr.n_y_sector * V
    land = np.zeros((H, W), np.float32)
    water = np.full((H, W), -1e9, np.float32)
    for (sx, sy), sec in mpr.sectors.items():
        for vy in range(V):
            row = H - 1 - (sy * V + vy)
            lz = [sec.land_vertices[vy][vx].world_z(mpr.max_z) for vx in range(V)]
            land[row, sx * V:(sx + 1) * V] = lz
            if sec.has_water:
                # воды нет там, где материал плитки воды = -1 (плитка = 2x2 клетки рельефа)
                wz = [sec.water_vertices[vy][vx].world_z(mpr.max_z) if sec.water_material[vy // 2][vx // 2] != -1
                      else -1e9 for vx in range(V)]
                water[row, sx * V:(sx + 1) * V] = wz
    return land, water


def render(mpr, res, size=SIZE):
    """-> PIL RGB size x size."""
    W, H = mpr.n_x_sector * V, mpr.n_y_sector * V
    comp = terrain_texture.bake_sector_textures(res, mpr, tile_px=8)
    ts = 8 * mpr_parser.N_TILE
    color = Image.new('RGB', (mpr.n_x_sector * ts, mpr.n_y_sector * ts))
    for (sx, sy), im in comp.items():
        color.paste(im.convert('RGB'), (sx * ts, (mpr.n_y_sector - 1 - sy) * ts))
    color = np.asarray(color.resize((W, H), Image.BOX), np.float32)
    land, water = _grids(mpr)
    gy, gx = np.gradient(land)
    shade = np.clip(0.5 + (gx - gy) * 0.8, 0.0, 1.0)             # свет с северо-запада
    color *= (0.72 + 0.56 * shade)[..., None]
    depth = water - land
    wet = depth > 0.05
    k = np.clip(depth / 3.0, 0, 1)[..., None]
    sea = np.array([24, 58, 112], np.float32)
    shallow = np.array([70, 120, 150], np.float32)
    wc = shallow * (1 - k) + sea * k
    color = np.where(wet[..., None], color * 0.35 + wc * 0.65, color)
    # в мини-карте игры верх картинки = юг зоны (проверено на zone1map: корреляция 0.72 против 0.16 без переворота)
    img = Image.fromarray(np.clip(color, 0, 255).astype(np.uint8), 'RGB').transpose(Image.FLIP_TOP_BOTTOM)
    scale = size / max(W, H)
    nw, nh = max(1, round(W * scale)), max(1, round(H * scale))
    img = img.resize((nw, nh), Image.LANCZOS)
    out = Image.new('RGB', (size, size), (0, 0, 0))
    out.paste(img, (0, 0))
    return out
