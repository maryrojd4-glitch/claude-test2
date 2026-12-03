"""
Writer for .mpr landscapes (inverse of mpr_parser.parse).

A .mpr is a .res archive holding "<zone>.mp" (header, materials, tile types,
animated tiles) and one "<zone>NNNMMM.sec" per 32x32-tile sector. Every part is
re-serialised from the parsed structure; correctness is checked byte-for-byte
against all real game maps (see README step 14).
"""
import os
import struct

import mpr_parser as P
from resfile import ResFile


def serialize_mp(mpr):
    out = struct.pack(P._HEADER_FMT, P.MAP_SIGNATURE, mpr.max_z, mpr.n_x_sector, mpr.n_y_sector,
                      mpr.n_texture, mpr.texture_size, mpr.n_tile, mpr.tile_size,
                      len(mpr.materials), len(mpr.anim_tiles))
    for m in mpr.materials:
        out += struct.pack(P._MATERIAL_FMT, *m)
    for t in mpr.tile_types:
        out += struct.pack('<i', t)
    for a in mpr.anim_tiles:
        out += struct.pack(P._ANIMTILE_FMT, *a)
    return out


def _verts(grid):
    out = bytearray()
    for row in range(P.N_VERTEX):
        for col in range(P.N_VERTEX):
            v = grid[row][col]
            out += struct.pack(P._VERTEX_FMT, v.x_offset, v.y_offset, v.z, v.packed_normal)
    return out


def _tiles(grid):
    out = bytearray()
    for row in range(P.N_TILE):
        for col in range(P.N_TILE):
            t = grid[row][col]
            out += struct.pack('<H', t.index | (t.texture << 6) | (t.rotation << 14))
    return out


def serialize_sector(sec):
    out = bytearray(struct.pack('<IB', P.SEC_SIGNATURE, 3 if sec.has_water else 0))
    out += _verts(sec.land_vertices)
    if sec.has_water:
        out += _verts(sec.water_vertices)
    out += _tiles(sec.land_tiles)
    if sec.has_water:
        out += _tiles(sec.water_tiles)
        for row in range(P.N_TILE):
            for col in range(P.N_TILE):
                out += struct.pack('<h', sec.water_material[row][col])
    return bytes(out)


def write(mpr, path):
    """Writes mpr to path atomically (tmp file + replace)."""
    tmp = path + '.tmp'
    if os.path.exists(tmp):
        os.remove(tmp)
    with ResFile(tmp, 'w') as res:
        with res.open(mpr.zone_name + '.mp', 'w') as f:
            f.write(serialize_mp(mpr))
        for y in range(mpr.n_y_sector):
            for x in range(mpr.n_x_sector):
                name = '%s%s.sec' % (mpr.zone_name, P.gen_sector_suffix(x, y))
                with res.open(name, 'w') as f:
                    f.write(serialize_sector(mpr.sectors[(x, y)]))
    os.replace(tmp, path)
