"""
Evil Islands game database (.idb items, .udb units, .sdb spells, .qdb quests,
.pdb perks, .ldb levers, prints.db, acks.db) -- reader/writer.

Format (confirmed from the EIDBEditor project's eidbfile.cpp, then checked
byte-for-byte against the real files from database.res):

Everything is nested records of the form  <id:1 byte> <size> <payload>.
  size byte  b even -> payload length = b / 2
  size byte  b odd  -> the size is a 4-byte little-endian value v at the same
                       position (the 'b' byte is its first byte); payload
                       length = (v - 1) / 2
The encoder uses the 1-byte form while length <= 127, else the 4-byte form.

  file    = record(file_id, blocks...)  + 10-byte trailer 00 00 02 0C 02 08 01 00 00 00
  block   = record(block_id, rows...)      (Items: 1 Materials, 2 Weapons, ...)
  row     = record(row_id, fields...)      (one prototype / item / quest ...)
  field   = record(field_id, raw bytes)    (meaning of the bytes depends on the
                                            field's type -- dbtypes.txt)

Round-trip safety: the structure keeps every field's raw bytes, so a file that
is loaded and saved without edits is byte-identical. Typed decoding
(decode_field / encode_field) is layered on top and only touches a field's
bytes when you actually set a new value.
"""
import struct

TRAILER = bytes.fromhex('0000020C020801000000')


def read_record(data, off):
    """-> (id, payload_start, payload_len, next_offset)"""
    if off + 2 > len(data):
        raise ValueError('truncated record at %d' % off)
    rid = data[off]
    b = data[off + 1]
    if b % 2:
        if off + 5 > len(data):
            raise ValueError('truncated size at %d' % off)
        v = struct.unpack_from('<I', data, off + 1)[0]
        length = (v - 1) // 2
        start = off + 5
    else:
        length = b // 2
        start = off + 2
    length = min(length, len(data) - start)
    return rid, start, length, start + length


def write_record(rid, payload):
    n = len(payload)
    if n > 127:
        head = bytes([rid]) + struct.pack('<I', n * 2 + 1)
    else:
        head = bytes([rid, n * 2])
    return head + payload


class Field:
    __slots__ = ('id', 'raw')

    def __init__(self, fid, raw):
        self.id = fid
        self.raw = raw


class Row:
    __slots__ = ('id', 'fields')

    def __init__(self, rid, fields):
        self.id = rid
        self.fields = fields

    def get(self, fid):
        for f in self.fields:
            if f.id == fid:
                return f
        return None

    def get_all(self, fid):
        return [f for f in self.fields if f.id == fid]


class Block:
    __slots__ = ('id', 'rows')

    def __init__(self, bid, rows):
        self.id = bid
        self.rows = rows


class DbFile:
    def __init__(self, file_id=0, blocks=None, trailer=TRAILER):
        self.file_id = file_id
        self.blocks = blocks or []
        self.trailer = trailer

    def block(self, bid):
        for b in self.blocks:
            if b.id == bid:
                return b
        return None

    def to_bytes(self):
        body = b''
        for b in self.blocks:
            bb = b''
            for r in b.rows:
                rb = b''.join(write_record(f.id, f.raw) for f in r.fields)
                bb += write_record(r.id, rb)
            body += write_record(b.id, bb)
        return write_record(self.file_id, body) + self.trailer


def parse_db(data):
    fid, start, length, end = read_record(data, 0)
    blocks = []
    off = start
    while off < end:
        bid, bs, bl, bend = read_record(data, off)
        rows = []
        o2 = bs
        while o2 < bend:
            rid, rs, rl, rend = read_record(data, o2)
            fields = []
            o3 = rs
            while o3 < rend:
                xid, xs, xl, xend = read_record(data, o3)
                fields.append(Field(xid, bytes(data[xs:xend])))
                o3 = xend
            rows.append(Row(rid, fields))
            o2 = rend
        blocks.append(Block(bid, rows))
        off = bend
    return DbFile(fid, blocks, bytes(data[end:]))
