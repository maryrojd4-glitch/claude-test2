"""
Typed view over eidb.py rows, driven by the field-type / column-name tables
from the EIDBEditor project (dbformat/*.txt, MIT licence, (c) 2012 Max
Medovshchikov / chemmalion -- bundled here unchanged).

Python value for each type:
  String            str (Windows-1251, trailing NULs dropped)
  UnsignedLong      int          SignedLong  int         Byte  int
  Float             float
  FloatList / UnsignedLongList / ByteList   list of numbers
  StringList / MinfixedStringList(X)        list of str
  IndexedFloat(List)  list of (index, float)
  BitList(X)        list of bool (X = effective bit count)
  TypeList(X)       list of (sub_field_id, value) typed by sub-block X
  AcksUniqueType(X) list of (capsule_id, [(sub_field_id, value), ...])
  Hex / unknown     hex str
"""
import os
import re
import struct

import eidb

CODEPAGE = 'cp1251'
_HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dbformat')

# file name -> schema name in dbtypes.txt
def schema_name_for(filename):
    n = filename.lower()
    if n == 'prints.db':
        return 'Prints'
    if n == 'acks.db':
        return 'Acks'
    ext = os.path.splitext(n)[1]
    return {'.idb': 'Items', '.ldb': 'Levers', '.pdb': 'Perks',
            '.sdb': 'Spells', '.udb': 'Units', '.qdb': 'Quests'}.get(ext)


class Schema:
    """types[db][block][field] = (typename, arg); headers[db][block][field] = [names];
    block_names[db][block] = name."""

    def __init__(self, folder=_HERE):
        self.types = {}
        self.headers = {}
        self.block_names = {}
        self.file_names = {}
        self._load_types(os.path.join(folder, 'dbtypes.txt'))
        self._load_headers(os.path.join(folder, 'dbheaders.txt'))
        self._load_blocks(os.path.join(folder, 'dbblocks.txt'))

    @staticmethod
    def _lines(path):
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                line = line.rstrip('\r\n')
                if line.strip() and not line.lstrip().startswith('#'):
                    yield line

    def _load_types(self, path):
        db = None
        for line in self._lines(path):
            s = line.strip()
            if s.startswith('[') and s.endswith(']'):
                db = s[1:-1]
                self.types[db] = {}
                continue
            p = line.split('\t')
            if len(p) < 3 or db is None:
                continue
            m = re.match(r'(\w+)\s*(?:\((.*)\))?', p[2].strip())
            name = m.group(1)
            arg = m.group(2)
            if arg is not None:
                arg = int(arg.split(',')[0])
            self.types[db].setdefault(int(p[0]), {})[int(p[1])] = (name, arg)

    def _load_headers(self, path):
        db = None
        for line in self._lines(path):
            s = line.strip()
            if s.startswith('[') and s.endswith(']'):
                db = s[1:-1]
                self.headers[db] = {}
                continue
            p = line.split('\t')
            if len(p) < 5 or db is None:
                continue
            blk, fld, idx = int(p[0]), int(p[1]), int(p[2])
            names = self.headers[db].setdefault(blk, {}).setdefault(fld, {})
            names[idx] = p[4]

    def _load_blocks(self, path):
        for line in self._lines(path):
            p = line.split('\t')
            if len(p) >= 3:
                title = p[4] if len(p) > 4 and p[4] else p[2]
                self.block_names.setdefault(p[0], {})[int(p[1])] = title

    # Fields whose real bytes contradict the published type table (checked
    # against the game's own files: values decode to NaN/denormals, i.e. not
    # floats at all). Shown as Hex so they are never rewritten by accident.
    OVERRIDES = {('Levers', 1, 1): ('Hex', None)}

    def field_type(self, db, block, field):
        if (db, block, field) in self.OVERRIDES:
            return self.OVERRIDES[(db, block, field)]
        return self.types.get(db, {}).get(block, {}).get(field, ('Hex', None))

    def field_title(self, db, block, field):
        names = self.headers.get(db, {}).get(block, {}).get(field)
        if names:
            return names.get(0) or next(iter(names.values()))
        return 'Field %d' % field


# ---- nested record helpers ---------------------------------------------

def _records(raw):
    out = []
    off = 0
    while off < len(raw):
        rid, s, l, e = eidb.read_record(raw, off)
        out.append((rid, raw[s:e]))
        off = e
    return out


def _pack_records(recs):
    return b''.join(eidb.write_record(i, p) for i, p in recs)


def _dec_str(b):
    return b.rstrip(b'\0').decode(CODEPAGE, errors='replace')


def _enc_str(s):
    s = ''.join(' ' if (c.isspace() and c != ' ') else c for c in s)
    return s.encode(CODEPAGE, errors='replace') + b'\0'


# ---- decode / encode ---------------------------------------------------

def decode(raw, tname, arg, schema=None, db=None):
    if tname == 'String':
        return _dec_str(raw)
    if tname == 'FixedString':
        return _dec_str(raw)
    if tname == 'UnsignedLong':
        return struct.unpack_from('<I', raw)[0] if len(raw) >= 4 else 0
    if tname == 'SignedLong':
        return struct.unpack_from('<i', raw)[0] if len(raw) >= 4 else 0
    if tname == 'Float':
        return struct.unpack_from('<f', raw)[0] if len(raw) >= 4 else 0.0
    if tname == 'Byte':
        return raw[0] if raw else 0
    if tname == 'BitByte':
        return raw[0] if raw else 0
    if tname == 'FloatList':
        return list(struct.unpack('<%df' % (len(raw) // 4), raw[:len(raw) // 4 * 4]))
    if tname == 'UnsignedLongList':
        return list(struct.unpack('<%dI' % (len(raw) // 4), raw[:len(raw) // 4 * 4]))
    if tname == 'ByteList':
        return list(raw)
    if tname in ('StringList', 'MinfixedStringList'):
        return [_dec_str(p) for _i, p in _records(raw)]
    if tname in ('IndexedFloat', 'IndexedFloatList'):
        return [(i, struct.unpack_from('<f', p)[0]) for i, p in _records(raw)]
    if tname == 'BitList':
        n = min(arg or 0, len(raw) * 8)
        return [bool(raw[i // 8] & (1 << (i % 8))) for i in range(n)]
    if tname == 'TypeList':
        return [(i, _dec_sub(i, p, arg, schema, db)) for i, p in _records(raw)]
    if tname == 'AcksUniqueType':
        return [(cid, [(i, _dec_sub(i, p, arg, schema, db)) for i, p in _records(cap)])
                for cid, cap in _records(raw)]
    return raw.hex()


def _dec_sub(fid, raw, subblock, schema, db):
    if schema is None:
        return raw.hex()
    tn, ar = schema.field_type(db, subblock, fid)
    return decode(raw, tn, ar, schema, db)


def encode(value, tname, arg, schema=None, db=None, original=b''):
    if tname == 'String':
        return _enc_str(value)
    if tname == 'FixedString':
        size = len(original) or (arg or 0)
        b = value.encode(CODEPAGE, errors='replace')[:max(size - 1, 0)]
        return b.ljust(size, b'\0')
    if tname == 'UnsignedLong':
        return struct.pack('<I', int(round(value)) & 0xFFFFFFFF)
    if tname == 'SignedLong':
        return struct.pack('<i', int(round(value)))
    if tname == 'Float':
        return struct.pack('<f', float(value))
    if tname in ('Byte', 'BitByte'):
        return bytes([int(round(value)) & 0xFF])
    if tname == 'FloatList':
        return struct.pack('<%df' % len(value), *[float(v) for v in value])
    if tname == 'UnsignedLongList':
        return struct.pack('<%dI' % len(value), *[int(v) for v in value])
    if tname == 'ByteList':
        return bytes(int(v) & 0xFF for v in value)
    if tname in ('StringList', 'MinfixedStringList'):
        # record id of every string, in the real files, is 0 -- keep the
        # original's ids when the count matches, else use 0.
        ids = [i for i, _p in _records(original)] if original else []
        minlen = arg or 0
        recs = []
        for k, s in enumerate(value):
            b = _enc_str(s)
            while len(b) < minlen:
                b += b'\0'
            recs.append((ids[k] if k < len(ids) else 0, b))
        return _pack_records(recs)
    if tname in ('IndexedFloat', 'IndexedFloatList'):
        return _pack_records([(int(i), struct.pack('<f', float(v))) for i, v in value])
    if tname == 'BitList':
        nbytes = max(len(original), (len(value) + 7) // 8)
        b = bytearray(original.ljust(nbytes, b'\0'))
        for i, on in enumerate(value):
            if on:
                b[i // 8] |= 1 << (i % 8)
            else:
                b[i // 8] &= ~(1 << (i % 8)) & 0xFF
        return bytes(b)
    if tname == 'TypeList':
        return _pack_records([(i, _enc_sub(i, v, arg, schema, db)) for i, v in value])
    if tname == 'AcksUniqueType':
        return _pack_records([
            (cid, _pack_records([(i, _enc_sub(i, v, arg, schema, db)) for i, v in subs]))
            for cid, subs in value])
    return bytes.fromhex(value)


def _enc_sub(fid, value, subblock, schema, db):
    tn, ar = schema.field_type(db, subblock, fid)
    return encode(value, tn, ar, schema, db)


# ---- convenient row access ---------------------------------------------

class TypedDb:
    """A loaded database file plus its schema; get/set field values by
    (block id, row index, field id)."""

    def __init__(self, filename, raw, schema=None):
        self.filename = filename
        self.schema = schema or Schema()
        self.db_name = schema_name_for(filename)
        self.file = eidb.parse_db(raw)

    def block(self, bid):
        return self.file.block(bid)

    def get(self, bid, row_index, fid, which=0):
        row = self.file.block(bid).rows[row_index]
        fl = row.get_all(fid)
        if not fl:
            return None
        tn, ar = self.schema.field_type(self.db_name, bid, fid)
        return decode(fl[which].raw, tn, ar, self.schema, self.db_name)

    def set(self, bid, row_index, fid, value, which=0):
        row = self.file.block(bid).rows[row_index]
        fl = row.get_all(fid)
        tn, ar = self.schema.field_type(self.db_name, bid, fid)
        if fl:
            fl[which].raw = encode(value, tn, ar, self.schema, self.db_name, fl[which].raw)
        else:
            f = eidb.Field(fid, encode(value, tn, ar, self.schema, self.db_name))
            row.fields.append(f)
            row.fields.sort(key=lambda x: x.id)

    def row_dict(self, bid, row_index):
        row = self.file.block(bid).rows[row_index]
        seen, out = set(), {}
        for f in row.fields:
            if f.id in seen:
                continue
            seen.add(f.id)
            out[f.id] = self.get(bid, row_index, f.id)
        return out

    def to_bytes(self):
        return self.file.to_bytes()


# ---- text <-> value for table cells (used by the GUI, testable headless) ---

EDITABLE = {'String', 'FixedString', 'UnsignedLong', 'SignedLong', 'Float', 'Byte',
            'BitByte', 'FloatList', 'UnsignedLongList', 'ByteList', 'StringList',
            'MinfixedStringList', 'BitList'}
_LIST_SEP = ' | '


def _f32(v):
    """Shortest decimal text that parses back to exactly the same float32."""
    if v != v or v in (float('inf'), float('-inf')):
        return repr(v)
    target = struct.pack('<f', v)
    for prec in range(1, 10):
        t = '%.*g' % (prec, v)
        if struct.pack('<f', float(t)) == target:
            if 'e+' in t and float(t).is_integer():
                t = '%d' % float(t)
            return t
    return '%.9g' % v


def format_value(value, tname):
    if tname in ('StringList', 'MinfixedStringList'):
        return _LIST_SEP.join(value)
    if tname == 'BitList':
        return ''.join('1' if b else '0' for b in value)
    if tname in ('FloatList', 'UnsignedLongList', 'ByteList'):
        return ', '.join(_f32(v) if isinstance(v, float) else str(v) for v in value)
    if tname == 'Float':
        return _f32(value)
    if tname in ('TypeList', 'IndexedFloatList', 'IndexedFloat', 'AcksUniqueType'):
        return repr(value)
    return str(value)


def parse_value(text, tname):
    """Inverse of format_value for EDITABLE types; raises ValueError on junk."""
    t = text.strip()
    if tname in ('String', 'FixedString'):
        return text
    if tname in ('UnsignedLong', 'SignedLong', 'Byte', 'BitByte'):
        return int(float(t))
    if tname == 'Float':
        return float(t)
    if tname in ('FloatList',):
        return [float(x) for x in t.split(',')] if t else []
    if tname in ('UnsignedLongList', 'ByteList'):
        return [int(float(x)) for x in t.split(',')] if t else []
    if tname in ('StringList', 'MinfixedStringList'):
        return [x.strip() for x in text.split('|')] if t else []
    if tname == 'BitList':
        if any(c not in '01' for c in t):
            raise ValueError('only 0 and 1')
        return [c == '1' for c in t]
    raise ValueError('type %s is not editable as text' % tname)
