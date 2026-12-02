"""
Nival ".reg" files (res/music.reg, aiinfo.res/tiledesc.reg, config/ai.reg, quest.reg inside .mq ...).

Layout (little-endian), confirmed byte-exact on every .reg found in the game:
  u32 magic 0x45AB3EFB, u16 section_count
  section index: section_count x (u16 chain, u32 offset)      -- a hash table with collision chains
  section (at its offset): u16 key_count, u16 name_len, name, key index: key_count x (u16 chain, u32 offset
          relative to the section start), then the key records (physical order differs from index order)
  key record: u8 type (bit 0x80 = array), u16 key_len, key, value
          type 0 = int32, 1 = float32, 2 = string (u16 len + bytes, Windows-1251)
          array: u16 count, then count values
Index hash (reproduced, verified byte-exact by regenerating all 155 tables of the 36 game files):
  slot = (sum of the lowercased cp1251 name bytes) % entry_count; on a collision the entry goes to the LAST free
  slot and is linked from the tail of the chain that starts at its home slot; entries are inserted in physical order.
So keys and sections can be added and removed (add_key / remove_key / add_section / remove_section).
"""
import struct

MAGIC = 0x45AB3EFB
CODEPAGE = 'cp1251'


class RegError(Exception):
    pass


class RegKey:
    def __init__(self, chain, name, vtype, is_array, value):
        self.chain, self.name, self.vtype, self.is_array, self.value = chain, name, vtype, is_array, value


class RegSection:
    def __init__(self, chain, name):
        self.chain, self.name = chain, name
        self.keys = []          # in INDEX order
        self.key_phys = []      # indices into keys, in physical record order


class RegFile:
    def __init__(self, data=None):
        self.sections = []      # in INDEX order
        self.sec_phys = []      # section indices, physical order
        self._orig = None
        if data is not None:
            self._parse(bytes(data))
            self._orig = self.to_bytes()
            if self._orig != bytes(data):
                self._orig = None   # unusual padding: still usable, but not byte-exact

    # ------------------------------------------------------------------ read
    def _value(self, d, vtype, p):
        if vtype == 0:
            return struct.unpack_from('<i', d, p)[0], p + 4
        if vtype == 1:
            return struct.unpack_from('<f', d, p)[0], p + 4
        if vtype == 2:
            n = struct.unpack_from('<H', d, p)[0]
            return d[p + 2:p + 2 + n].decode(CODEPAGE), p + 2 + n
        raise RegError('unknown value type %d' % vtype)

    def _parse(self, d):
        if len(d) < 6 or struct.unpack_from('<I', d, 0)[0] != MAGIC:
            raise RegError('not a .reg file')
        n = struct.unpack_from('<H', d, 4)[0]
        offs = []
        for i in range(n):
            chain, off = struct.unpack_from('<HI', d, 6 + i * 6)
            offs.append(off)
            kc, nl = struct.unpack_from('<HH', d, off)
            sec = RegSection(chain, d[off + 4:off + 4 + nl].decode(CODEPAGE))
            p = off + 4 + nl
            koffs = []
            for k in range(kc):
                kchain, ko = struct.unpack_from('<HI', d, p + k * 6)
                q = off + ko
                t = d[q]
                kl = struct.unpack_from('<H', d, q + 1)[0]
                name = d[q + 3:q + 3 + kl].decode(CODEPAGE)
                q += 3 + kl
                if t & 0x80:
                    cnt = struct.unpack_from('<H', d, q)[0]
                    q += 2
                    arr = []
                    for _ in range(cnt):
                        v, q = self._value(d, t & 0x7f, q)
                        arr.append(v)
                    sec.keys.append(RegKey(kchain, name, t & 0x7f, True, arr))
                else:
                    v, q = self._value(d, t, q)
                    sec.keys.append(RegKey(kchain, name, t, False, v))
                koffs.append(ko)
            sec.key_phys = sorted(range(kc), key=lambda i: koffs[i])
            self.sections.append(sec)
        self.sec_phys = sorted(range(n), key=lambda i: offs[i])

    # ------------------------------------------------------------------ access
    def get(self, section, key, default=None):
        for s in self.sections:
            if s.name == section:
                for k in s.keys:
                    if k.name == key:
                        return k.value
        return default

    def set(self, section, key, value):
        """Replaces the value of an existing key (same type; arrays stay arrays)."""
        for s in self.sections:
            if s.name == section:
                for k in s.keys:
                    if k.name == key:
                        if k.is_array != isinstance(value, (list, tuple)):
                            raise RegError('%s/%s: array/scalar mismatch' % (section, key))
                        k.value = list(value) if k.is_array else value
                        return
        raise RegError('no key %s/%s (use add_key)' % (section, key))

    # ------------------------------------------------------------------ add / remove
    @staticmethod
    def _hash(name):
        return sum(name.encode(CODEPAGE).lower())

    @classmethod
    def _layout(cls, names):
        """names in physical order -> (slot_of[i], chain_of_slot)."""
        n = len(names)
        slots = [None] * n
        chain = [0xFFFF] * n
        slot_of = [0] * n
        for i, nm in enumerate(names):
            h = cls._hash(nm) % n
            if slots[h] is None:
                slots[h] = i
                slot_of[i] = h
                continue
            t = h
            while chain[t] != 0xFFFF:
                t = chain[t]
            free = max(j for j in range(n) if slots[j] is None)
            slots[free] = i
            slot_of[i] = free
            chain[t] = free
        return slot_of, chain

    def _relayout(self, objs, phys):
        """Re-creates index order/chains for objs; returns (new_objs, new_phys)."""
        if not objs:
            return [], []
        names = [objs[i].name for i in phys]
        slot_of, chain = self._layout(names)
        new = [None] * len(objs)
        for pi, oi in enumerate(phys):
            new[slot_of[pi]] = objs[oi]
        for j, o in enumerate(new):
            o.chain = chain[j]
        return new, [slot_of[pi] for pi in range(len(phys))]

    def _sec(self, section):
        sec = next((s for s in self.sections if s.name == section), None)
        if sec is None:
            raise RegError('no section ' + section)
        return sec

    def add_key(self, section, key, vtype, value, is_array=False):
        """vtype: 0 int, 1 float, 2 string. Appended at the end of the section's records."""
        sec = self._sec(section)
        if any(k.name == key for k in sec.keys):
            raise RegError('key exists: %s/%s' % (section, key))
        objs = [sec.keys[i] for i in sec.key_phys]
        objs.append(RegKey(0xFFFF, key, vtype, bool(is_array), list(value) if is_array else value))
        sec.keys, sec.key_phys = self._relayout(objs, list(range(len(objs))))

    def remove_key(self, section, key):
        sec = self._sec(section)
        objs = [sec.keys[i] for i in sec.key_phys if sec.keys[i].name != key]
        if len(objs) == len(sec.keys):
            raise RegError('no key %s/%s' % (section, key))
        sec.keys, sec.key_phys = self._relayout(objs, list(range(len(objs))))

    def add_section(self, name):
        if any(s.name == name for s in self.sections):
            raise RegError('section exists: ' + name)
        objs = [self.sections[i] for i in self.sec_phys] + [RegSection(0xFFFF, name)]
        self.sections, self.sec_phys = self._relayout(objs, list(range(len(objs))))

    def remove_section(self, name):
        objs = [self.sections[i] for i in self.sec_phys if self.sections[i].name != name]
        if len(objs) == len(self.sections):
            raise RegError('no section ' + name)
        self.sections, self.sec_phys = self._relayout(objs, list(range(len(objs))))

    def as_dict(self):
        return {s.name: {k.name: k.value for k in s.keys} for s in self.sections}

    # ------------------------------------------------------------------ write
    def _enc_value(self, vtype, v):
        if vtype == 0:
            return struct.pack('<i', int(v))
        if vtype == 1:
            return struct.pack('<f', float(v))
        raw = str(v).encode(CODEPAGE)
        return struct.pack('<H', len(raw)) + raw

    def to_bytes(self):
        n = len(self.sections)
        head_size = 6 + n * 6
        blobs = {}
        sec_off = {}
        pos = head_size
        for si in self.sec_phys:
            sec = self.sections[si]
            name = sec.name.encode(CODEPAGE)
            kc = len(sec.keys)
            recs = {}
            for ki in sec.key_phys:
                k = sec.keys[ki]
                kn = k.name.encode(CODEPAGE)
                if k.is_array:
                    body = struct.pack('<H', len(k.value)) + b''.join(self._enc_value(k.vtype, v) for v in k.value)
                    t = k.vtype | 0x80
                else:
                    body = self._enc_value(k.vtype, k.value)
                    t = k.vtype
                recs[ki] = bytes([t]) + struct.pack('<H', len(kn)) + kn + body
            rel = 4 + len(name) + kc * 6
            koff = {}
            for ki in sec.key_phys:
                koff[ki] = rel
                rel += len(recs[ki])
            out = struct.pack('<HH', kc, len(name)) + name
            for ki, k in enumerate(sec.keys):
                out += struct.pack('<HI', k.chain, koff[ki])
            for ki in sec.key_phys:
                out += recs[ki]
            blobs[si] = out
            sec_off[si] = pos
            pos += len(out)
        out = struct.pack('<IH', MAGIC, n)
        for si, sec in enumerate(self.sections):
            out += struct.pack('<HI', sec.chain, sec_off[si])
        for si in self.sec_phys:
            out += blobs[si]
        return out
