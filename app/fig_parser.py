"""
.fig 3D model (mesh) reader.

This is a trimmed read-only port of the already-validated CFigure.read_fig
from combine_pkg/ei2obj/eiconv/figure.py (from earlier work on the
OBJ<->fig converter), kept standalone here, plus a small "flatten to a
drawable triangle mesh" helper that resolves the (vertex, uv) index pairs
in `v_c` into straightforward per-vertex arrays a renderer can use
directly.

Format notes (confirmed by that earlier work, cross-checked against real
extracted .fig files and the open-evil-islands figfile.hpp structure):
    - signature 'FIG8'
    - header: 9 x int32 (vertex_count, normal_count, texcoord_count,
      index_count, vertex_component_count, morph_component_count,
      unknown, material_group, texture_number) -- counts are in "blocks
      of 4", see below
    - 8 x (center xyz, min xyz, max xyz, radius) -- one per morph
      ("complection") variant: main/strength/dexterity/unique and their
      combinations; variant 0 ("main") is what we render for a first pass
    - vertices: stored in blocks of 4, each vertex has 8 morph-variant
      positions; header[0]*4 vertices total
    - normals: header[1]*4 entries, each (x,y,z,w)
    - texcoords: header[2] entries
    - indices: header[3] int16 entries, a flat triangle list indexing
      into v_c (NOT directly into vertices/texcoords)
    - v_c ("vertex components"): header[4] entries, each
      (vertex_index, normal_index, texcoord_index) -- this is the
      indirection: a drawable vertex is (vertices[0][v_c[k][0]],
      normals[v_c[k][1]], texcoords[v_c[k][2]]). CORRECTED: an earlier
      pass at this reader treated the first short as a padding field to
      discard and read the remaining two as (vertex_index, texcoord_index).
      That's wrong -- confirmed on a real file (ingm2witchhouse.fig):
      face indices range up to 165 while there are only 100 vertex
      positions but exactly 166 vertex-component entries, and the
      *first* short of each entry ranges 0..99 (matches vertex count)
      while the second ranges 0..99 (matches normal count, header[1]*4)
      and the third ranges 0..121 (matches texcoord count, header[2]).
      Rendering with the old, wrong mapping produced a mesh missing more
      than 40% of its triangles (index-out-of-range silently dropped);
      with the fix all triangles resolve and the mesh is recognizable
      (a hut, in that test file).
    - m_c ("morph components"): header[5] entries, not needed for a
      static (non-animated) first render
"""
import struct


class CByteReader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def read(self, fmt):
        size = struct.calcsize(fmt)
        vals = struct.unpack_from('<' + fmt, self.data, self.pos)
        self.pos += size
        return vals[0] if len(vals) == 1 else vals

    def is_eof(self):
        return self.pos >= len(self.data)


class Figure:
    def __init__(self):
        self.name = ''
        self.header = [0] * 9
        self.center = []
        self.fmin = []
        self.fmax = []
        self.radius = []
        self.verts = [[] for _ in range(8)]
        self.normals = []
        self.t_coords = []
        self.indices = []
        self.v_c = []
        self.m_c = []

    @property
    def vertex_count(self):
        return self.header[0] * 4

    @property
    def normal_count(self):
        return self.header[1] * 4

    @property
    def texcoord_count(self):
        return self.header[2]

    @property
    def index_count(self):
        return self.header[3]

    @property
    def material_group(self):
        return self.header[7]

    @property
    def texture_number(self):
        return self.header[8]


def parse(data, name=''):
    fig = Figure()
    fig.name = name
    r = CByteReader(data)

    signature = r.read('4s').decode('ascii', 'replace')
    if signature != 'FIG8':
        raise ValueError('not a FIG8 figure (got %r)' % signature)

    for i in range(9):
        fig.header[i] = r.read('i')

    morph_count = 8
    for _ in range(morph_count):
        fig.center.append(r.read('fff'))
    for _ in range(morph_count):
        fig.fmin.append(r.read('fff'))
    for _ in range(morph_count):
        fig.fmax.append(r.read('fff'))
    for _ in range(morph_count):
        fig.radius.append(r.read('f'))

    block = [[[0.0] * 3 for _ in range(8)] for _ in range(4)]
    for _ in range(fig.header[0]):
        for xyz in range(3):
            for i in range(morph_count):
                for cur_block in range(4):
                    block[cur_block][i][xyz] = r.read('f')
        for cur_block in range(4):
            for i in range(morph_count):
                fig.verts[i].append(tuple(block[cur_block][i][0:3]))

    for _ in range(fig.header[1] * 4):
        fig.normals.append(r.read('ffff'))

    for _ in range(fig.header[2]):
        fig.t_coords.append(r.read('ff'))

    for _ in range(fig.header[3]):
        fig.indices.append(r.read('h'))

    for _ in range(fig.header[4]):
        # (vertex_index, normal_index, texcoord_index) -- see the format
        # note above; all three fields are real data, not padding.
        vertex_index = r.read('h')
        normal_index, texcoord_index = r.read('hh')
        fig.v_c.append((vertex_index, normal_index, texcoord_index))

    for _ in range(fig.header[5]):
        fig.m_c.append(r.read('hh'))

    return fig


def flatten_mesh(fig, complection=0):
    """Resolve v_c indirection into a plain drawable mesh:
    returns (positions, normals, uvs, triangles) where triangles is a
    list of (i0, i1, i2) into the parallel positions/normals/uvs arrays.
    """
    verts = fig.verts[complection] if fig.verts[complection] else [(0.0, 0.0, 0.0)]
    positions = []
    normals = []
    uvs = []
    for vert_idx, normal_idx, uv_idx in fig.v_c:
        positions.append(verts[vert_idx] if vert_idx < len(verts) else (0.0, 0.0, 0.0))
        n = fig.normals[normal_idx] if normal_idx < len(fig.normals) else (0.0, 1.0, 0.0, 0.0)
        normals.append((n[0], n[1], n[2]))
        uvs.append(tuple(fig.t_coords[uv_idx]) if uv_idx < len(fig.t_coords) else (0.0, 0.0))

    triangles = []
    for i in range(0, len(fig.indices) - 2, 3):
        a, b, c = fig.indices[i], fig.indices[i + 1], fig.indices[i + 2]
        if a < len(positions) and b < len(positions) and c < len(positions):
            triangles.append((a, b, c))

    return positions, normals, uvs, triangles
