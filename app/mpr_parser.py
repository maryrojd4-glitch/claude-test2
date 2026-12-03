"""
.mpr landscape parser (copied from combine_pkg/mpr_pkg, kept standalone here
so the desktop app has no cross-package import path issues).

Confirmed format, cross-validated against the ei_maper open-source editor
and real game files. See project notes for details.
"""
import struct

from resfile import ResFile

MAP_SIGNATURE = 0xCE4AF672
SEC_SIGNATURE = 0xCF4BF774
N_VERTEX = 33
N_TILE = 16

TILE_TYPE_NAMES = [
    'Grass', 'Ground', 'Stone', 'Sand', 'Rock', 'Field', 'Water', 'Road',
    'Undefined', 'Snow', 'Ice', 'Drygrass', 'Snowballs', 'Lava', 'Swamp',
    'Highrock',
]

# Approximate RGB per tile type (0-1 floats), used until real ground
# textures (.mmp) are decoded and wired in.
TILE_TYPE_COLORS = [
    (0.30, 0.55, 0.20),  # Grass
    (0.45, 0.38, 0.25),  # Ground
    (0.55, 0.55, 0.55),  # Stone
    (0.80, 0.72, 0.45),  # Sand
    (0.45, 0.42, 0.40),  # Rock
    (0.55, 0.60, 0.25),  # Field
    (0.15, 0.35, 0.65),  # Water
    (0.50, 0.47, 0.40),  # Road
    (0.70, 0.10, 0.70),  # Undefined
    (0.90, 0.90, 0.95),  # Snow
    (0.75, 0.85, 0.95),  # Ice
    (0.60, 0.55, 0.30),  # Drygrass
    (0.85, 0.85, 0.90),  # Snowballs
    (0.70, 0.20, 0.05),  # Lava
    (0.25, 0.40, 0.30),  # Swamp
    (0.40, 0.35, 0.35),  # Highrock
]

_HEADER_FMT = '<If6IHI'
_HEADER_SIZE = struct.calcsize(_HEADER_FMT)
_MATERIAL_FMT = '<i10f'
_MATERIAL_SIZE = struct.calcsize(_MATERIAL_FMT)
_ANIMTILE_FMT = '<HH'
_ANIMTILE_SIZE = struct.calcsize(_ANIMTILE_FMT)
_VERTEX_FMT = '<bbHI'
_VERTEX_SIZE = struct.calcsize(_VERTEX_FMT)


class Vertex:
    __slots__ = ('x_offset', 'y_offset', 'z', 'packed_normal')

    def __init__(self, x_offset, y_offset, z, packed_normal):
        self.x_offset = x_offset
        self.y_offset = y_offset
        self.z = z
        self.packed_normal = packed_normal

    def world_z(self, max_z):
        return self.z * max_z / 65535.0

    def normal(self):
        p = self.packed_normal
        nx = (((p >> 11) & 0x7FF) - 1000) / 1000.0
        ny = ((p & 0x7FF) - 1000) / 1000.0
        nz = (p >> 22) / 1000.0
        return (nx, ny, nz)


class Tile:
    __slots__ = ('index', 'texture', 'rotation')

    def __init__(self, packed):
        self.index = packed & 63
        self.texture = (packed >> 6) & 255
        self.rotation = (packed >> 14) & 3


class Sector:
    def __init__(self, x, y, has_water, land_vertices, land_tiles,
                 water_vertices=None, water_tiles=None, water_material=None):
        self.x = x
        self.y = y
        self.has_water = has_water
        self.land_vertices = land_vertices   # [y][x] -> Vertex, 33x33 (file order: y outer, x inner)
        self.land_tiles = land_tiles         # [row][col] -> Tile, 16x16
        self.water_vertices = water_vertices
        self.water_tiles = water_tiles
        self.water_material = water_material


class MprFile:
    def __init__(self):
        self.zone_name = ''
        self.max_z = 0.0
        self.n_x_sector = 0
        self.n_y_sector = 0
        self.n_texture = 0
        self.texture_size = 0
        self.n_tile = 0
        self.tile_size = 0
        self.materials = []
        self.tile_types = []
        self.anim_tiles = []
        self.sectors = {}  # (x,y) -> Sector

    @property
    def world_w(self):
        return self.n_x_sector * (N_VERTEX - 1)

    @property
    def world_h(self):
        return self.n_y_sector * (N_VERTEX - 1)


def gen_sector_suffix(x, y):
    # real names: 3 digits for x, 3 for y (zone7014009.sec = x 14, y 9). The old
    # form dropped the leading zero for x or y >= 10, so any map wider or taller
    # than 9 sectors failed to open.
    return '%03d%03d' % (x, y)


def _read_vertex_grid(buf, offset):
    verts = [[None] * N_VERTEX for _ in range(N_VERTEX)]
    pos = offset
    for row in range(N_VERTEX):          # y
        for col in range(N_VERTEX):      # x
            xo, yo, z, pn = struct.unpack_from(_VERTEX_FMT, buf, pos)
            verts[row][col] = Vertex(xo, yo, z, pn)
            pos += _VERTEX_SIZE
    return verts, pos


def _read_tile_grid(buf, offset):
    tiles = [[None] * N_TILE for _ in range(N_TILE)]
    pos = offset
    for row in range(N_TILE):
        for col in range(N_TILE):
            (val,) = struct.unpack_from('<H', buf, pos)
            tiles[row][col] = Tile(val)
            pos += 2
    return tiles, pos


def _parse_sector(buf, x, y):
    (sig, sec_type) = struct.unpack_from('<IB', buf, 0)
    if sig != SEC_SIGNATURE:
        raise ValueError('bad sector signature for %d,%d: 0x%08x' % (x, y, sig))
    pos = 5
    has_water = (sec_type == 3)
    land_vertices, pos = _read_vertex_grid(buf, pos)
    water_vertices = water_tiles = water_material = None
    # real layout (checked on zone1: tile values only make sense this way):
    # land vertices, [water vertices], land tiles, [water tiles, water material]
    if has_water:
        water_vertices, pos = _read_vertex_grid(buf, pos)
    land_tiles, pos = _read_tile_grid(buf, pos)
    if has_water:
        water_tiles, pos = _read_tile_grid(buf, pos)
        water_material = [[0] * N_TILE for _ in range(N_TILE)]
        for row in range(N_TILE):
            for col in range(N_TILE):
                (m,) = struct.unpack_from('<h', buf, pos)
                water_material[row][col] = m
                pos += 2

    return Sector(x, y, has_water, land_vertices, land_tiles,
                  water_vertices, water_tiles, water_material)


def parse(path):
    mpr = MprFile()
    with ResFile(path) as res:
        names = res.get_filename_list()
        mp_name = next(n for n in names if n.lower().endswith('.mp'))
        mpr.zone_name = mp_name[:-3]

        with res.open(mp_name) as f:
            header = f.read()
        (sig, max_z, n_x, n_y, n_tex, tex_size, n_tile, tile_size,
         n_mat, n_anim) = struct.unpack_from(_HEADER_FMT, header, 0)
        if sig != MAP_SIGNATURE:
            raise ValueError('bad .mp signature: 0x%08x' % sig)
        mpr.max_z = max_z
        mpr.n_x_sector = n_x
        mpr.n_y_sector = n_y
        mpr.n_texture = n_tex
        mpr.texture_size = tex_size
        mpr.n_tile = n_tile
        mpr.tile_size = tile_size

        pos = _HEADER_SIZE
        for _ in range(n_mat):
            vals = struct.unpack_from(_MATERIAL_FMT, header, pos)
            mpr.materials.append(vals)
            pos += _MATERIAL_SIZE
        for _ in range(n_tile):
            (t,) = struct.unpack_from('<i', header, pos)
            mpr.tile_types.append(t)
            pos += 4
        for _ in range(n_anim):
            vals = struct.unpack_from(_ANIMTILE_FMT, header, pos)
            mpr.anim_tiles.append(vals)
            pos += _ANIMTILE_SIZE

        for y in range(n_y):
            for x in range(n_x):
                suffix = gen_sector_suffix(x, y)
                sec_name = '%s%s.sec' % (mpr.zone_name, suffix)
                with res.open(sec_name) as f:
                    buf = f.read()
                mpr.sectors[(x, y)] = _parse_sector(buf, x, y)

    return mpr
