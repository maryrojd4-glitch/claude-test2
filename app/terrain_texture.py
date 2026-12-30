"""
Bakes real ground textures for a parsed .mpr terrain, one composite image
per sector, using the real source .mmp textures from textures.res.

Confirmed naming/layout from the open-evil-islands engine source
(engine/sources/terrain.cpp + mprhelpers.cpp, GPLv3):
  - A map "<zone>" with N ground textures uses source files named
    "<zone>000.mmp", "<zone>001.mmp", ... "<zone>%03d.mmp" inside
    textures.res (verified against real data: zonemainmenunew has
    n_texture=3 and textures.res really contains zonemainmenunew000/1/2.mmp).
  - Each source texture is itself an 8x8 grid of 64 selectable sub-tiles.
  - A land tile's packed value (already decoded by mpr_parser.Tile) picks:
      texture   -> which source file (0..n_texture-1)
      index     -> which of the 64 sub-tiles (col = index % 8, row = 7 - index // 8)
      rotation  -> 0..3, rotate the sub-tile 90*rotation degrees
  Each 64x64 cell carries an 8 px mirrored gutter; the game shows only the inner 48x48.
"""
from PIL import Image

import mmp_parser
import mpr_parser


def _load_source_textures(res, zone_name, n_texture):
    """Returns list of PIL Images (RGBA), one per source texture index."""
    images = []
    for i in range(n_texture):
        name = '%s%03d.mmp' % (zone_name, i)
        with res.open(name) as f:
            data = f.read()
        mmp = mmp_parser.parse(data)
        w, h, rgba = mmp.rgba_mip0()
        images.append(Image.frombytes('RGBA', (w, h), rgba))
    return images


def bake_sector(sources, mpr, key, tile_px=None):
    """One baked ground-texture composite for sector `key` (sources = list of PIL images)."""
    tile_px = tile_px or mpr.tile_size or 64
    side = tile_px * mpr_parser.N_TILE
    sector = mpr.sectors[key]
    composite = Image.new('RGBA', (side, side))
    for row in range(mpr_parser.N_TILE):
        for col in range(mpr_parser.N_TILE):
            tile = sector.land_tiles[row][col]
            src = sources[tile.texture % len(sources)]
            sub_w = src.width // 8
            sub_h = src.height // 8
            u = tile.index % 8
            v = 7 - (tile.index // 8)
            bx, by = sub_w // 8, sub_h // 8          # зеркальная кайма ячейки (8 из 64 пикселей): игра её не показывает
            patch = src.crop((u * sub_w + bx, v * sub_h + by, (u + 1) * sub_w - bx, (v + 1) * sub_h - by))
            if patch.size != (tile_px, tile_px):
                patch = patch.resize((tile_px, tile_px), Image.BILINEAR)
            if tile.rotation:
                patch = patch.rotate(-90 * tile.rotation)
            # row 0 = south-most tile row; image row 0 = north edge
            composite.paste(patch, (col * tile_px, (mpr_parser.N_TILE - 1 - row) * tile_px))
    return composite


def bake_sector_textures(res, mpr: mpr_parser.MprFile, tile_px=None, sources=None):
    """
    Returns dict (sx, sy) -> PIL.Image, one baked ground-texture composite
    per sector (16x16 tiles at `tile_px` pixels each).
    """
    if mpr.n_texture == 0:
        return {}
    if sources is None:
        sources = _load_source_textures(res, mpr.zone_name, mpr.n_texture)
    return {key: bake_sector(sources, mpr, key, tile_px) for key in mpr.sectors}
