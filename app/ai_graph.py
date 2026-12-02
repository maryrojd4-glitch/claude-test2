"""ID_AIGRAPH (0x31415926): decoder/encoder.

Layout (derived from the open-evil-islands commented reversing + verified here):
  u32 w, u32 h               (w = 8*n_x_sector, h = 8*n_y_sector)
  8 layers; each layer = h rows; each row = w cells.
  file order per (layer,row):  nodes(w*8 u16)  then extras(row)
  the very first row has no extras before it; extras of a row follow its nodes:
     file = nodes(0), [extras(0), nodes(1)], ..., [extras(R-2), nodes(R-1)], extras(R-1)
  extras(row) = nib[8 u16 = w nibbles]  +  val[w u16]   (w must be multiple of 4/8)
  nodes: for each cell 8 u16 = cost to neighbours (S,SW,W,NW,N,NE,E,SE), 65535 blocked.
"""
import struct

LAYERS = 8
DIRS = ('S', 'SW', 'W', 'NW', 'N', 'NE', 'E', 'SE')
BLOCKED = 0xFFFF


class AiGraph:
    def __init__(self, w, h):
        self.w, self.h = w, h
        R = LAYERS * h
        self.nodes = [[None] * w for _ in range(R)]   # nodes[row][x] -> tuple(8)
        self.nib = [None] * R                          # raw 8 u16 per row
        self.val = [None] * R                          # w u16 per row

    @property
    def rows(self):
        return LAYERS * self.h

    def node(self, layer, y, x):
        return self.nodes[layer * self.h + y][x]


def decode(payload):
    w, h = struct.unpack_from('<II', payload, 0)
    R = LAYERS * h
    body = payload[8:]
    if len(body) != w * h * 152:
        raise ValueError('bad aigraph size')
    u = struct.unpack('<%dH' % (len(body) // 2), body)
    g = AiGraph(w, h)
    pos = 0
    nb = w // 2          # u16 count for nibble row (w nibbles = w/2 bytes = w/4 u16)?
    nib_u16 = w // 2     # observed: 8 u16 for w=16 -> w/2
    for r in range(R):
        if r > 0:
            g.nib[r - 1] = u[pos:pos + nib_u16]; pos += nib_u16
            g.val[r - 1] = u[pos:pos + w]; pos += w
        for x in range(w):
            g.nodes[r][x] = u[pos + x * 8:pos + x * 8 + 8]
        pos += 8 * w
    g.nib[R - 1] = u[pos:pos + nib_u16]; pos += nib_u16
    g.val[R - 1] = u[pos:pos + w]; pos += w
    assert pos == len(u), (pos, len(u))
    return g


def encode(g):
    w, h, R = g.w, g.h, g.rows
    out = []
    for r in range(R):
        if r > 0:
            out.extend(g.nib[r - 1]); out.extend(g.val[r - 1])
        for x in range(w):
            out.extend(g.nodes[r][x])
    out.extend(g.nib[R - 1]); out.extend(g.val[R - 1])
    return struct.pack('<II', w, h) + struct.pack('<%dH' % len(out), *out)
