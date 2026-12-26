"""Распаковка .sav / .mp Evil Islands (LZ-контейнер, разобран по game.exe 0x430960).
Заголовок: u32 тип, u32 версия 0x74, u32 контрольная сумма, u8 1, u32 размер, данные."""
import struct, sys

def _checksum(d):
    u = 0
    for i in range(0, len(d) // 4 * 4, 4):
        w = struct.unpack_from('<I', d, i)[0]
        x = (u ^ w) & 0xFFFFFFFF
        u = (x * ((x & 0xFC) | 3)) & 0xFFFFFFFF
    return u

def unpack(b):
    head, ver, chk = struct.unpack_from('<III', b, 0)
    assert b[12] == 1, 'не сжатый контейнер'
    size = struct.unpack_from('<I', b, 13)[0]
    p = 17; bb = 0; nb = 0; out = bytearray()

    def bit():
        nonlocal p, bb, nb
        if nb < 1:
            bb = b[p]; p += 1; nb = 8
        v = bb & 1; bb >>= 1; nb -= 1
        return v

    def bits(n):
        v = 0
        for i in range(n): v |= bit() << i
        return v

    while len(out) < size:
        if not bit():                       # литерал: целый байт из потока
            out.append(b[p]); p += 1; continue
        if not bit(): ln = 2 + 2 * bit()
        elif not bit():
            if not bit(): ln = 3 if not bit() else bits(3) + 11
            else: ln = bits(2) + 7
        elif not bit():
            ln = 5 if not bit() else bits(6) + 35
        elif not bit(): ln = 6
        elif not bit(): ln = bits(4) + 19
        else: ln = bits(7) + 99
        if not bit():
            if bit(): off = bits(8) + 98 if bit() else bits(6) + 34
            elif bit():
                if not bit(): off = bits(2) + 6
                elif not bit(): off = bits(4) + 18
                else: off = bits(1)
            else: off = bits(2) + 2 if bit() else bits(3) + 10
        else:
            off = bits(10) + 354 if bit() else bits(12) + 1378
        ln = min(ln, size - len(out))
        for _ in range(ln):
            out.append(out[-off - 1] if len(out) > off else 0)
    return head, ver, chk, bytes(out), _checksum(bytes(out)) == chk

if __name__ == '__main__':
    for f in sys.argv[1:]:
        h, v, c, d, ok = unpack(open(f, 'rb').read())
        print(f, hex(h), 'size', len(d), 'checksum', 'OK' if ok else 'BAD')
        open(f + '.raw', 'wb').write(d)
