"""
.mmp texture format reader.

Ported from the open-source "Cursed Earth" / open-evil-islands engine
(engine/sources/mmpfile.cpp, GPLv3, (C) Yanis Kurganov), which is the
real, confirmed reverse-engineering of this format. This is a direct
port of that logic to Python, not a guess.

Format (little-endian):
    header: 19 x uint32 (76 bytes)
        signature            'MMP\0' as uint32 -> 0x00504d4d... actually
                              stored value is 0x504d4d (see below)
        width, height, mipmap_count
        format_signature      (fourcc-like, e.g. 'DXT1','DXT3','PNT3',...
                                or a small code for uncompressed formats)
        bit_count
        amask, ashift, acount
        rmask, rshift, rcount
        gmask, gshift, gcount
        bmask, bshift, bcount
        user_data_offset
    pixel data (mipmap_count mip levels, tightly packed)
    optional extension footer (3 x uint32): ext_signature, version, user_info
"""
import struct

MMP_SIGNATURE = 0x504D4D
MMP_SIGNATURE_EXT = 0x45434D4D
HEADER_SIZE = 76

FORMAT_UNKNOWN = 'unknown'
FORMAT_DXT1 = 'dxt1'
FORMAT_DXT3 = 'dxt3'
FORMAT_PNT3 = 'pnt3'
FORMAT_R5G6B5 = 'r5g6b5'
FORMAT_A1RGB5 = 'a1rgb5'
FORMAT_ARGB4 = 'argb4'
FORMAT_ARGB8 = 'argb8'

_FORMAT_BY_SIGNATURE = {
    0x0: FORMAT_UNKNOWN,
    0x31545844: FORMAT_DXT1,   # 'DXT1'
    0x33545844: FORMAT_DXT3,   # 'DXT3'
    0x33544e50: FORMAT_PNT3,   # 'PNT3'
    0x5650: FORMAT_R5G6B5,
    0x5551: FORMAT_A1RGB5,
    0x4444: FORMAT_ARGB4,
    0x8888: FORMAT_ARGB8,
}

_BIT_COUNTS = {
    FORMAT_UNKNOWN: 0, FORMAT_DXT1: 4, FORMAT_DXT3: 8, FORMAT_PNT3: 0,
    FORMAT_R5G6B5: 16, FORMAT_A1RGB5: 16, FORMAT_ARGB4: 16, FORMAT_ARGB8: 32,
}


class MmpFile:
    def __init__(self):
        self.width = 0
        self.height = 0
        self.mipmap_count = 0
        self.format = FORMAT_UNKNOWN
        self.bit_count = 0
        self.amask = self.ashift = self.acount = 0
        self.rmask = self.rshift = self.rcount = 0
        self.gmask = self.gshift = self.gcount = 0
        self.bmask = self.bshift = self.bcount = 0
        self.texels = b''  # raw mip-0 pixel bytes (compressed or packed)

    def rgba_mip0(self):
        """Return (width, height, bytes) as tightly packed RGBA8 for mip 0."""
        w, h = self.width, self.height
        if self.format in (FORMAT_DXT1, FORMAT_DXT3):
            return w, h, _decode_dxt(self.texels, w, h, self.format)
        if self.format in (FORMAT_R5G6B5, FORMAT_A1RGB5, FORMAT_ARGB4):
            return w, h, _decode_16bit(self.texels, w, h, self)
        if self.format in (FORMAT_ARGB8, FORMAT_PNT3):
            return w, h, _decode_argb8(self.texels, w, h)
        # Unknown / PNT3 (RLE, rare on ground/object textures): flat grey
        # placeholder so the viewport still has *something* mapped rather
        # than crashing; safe to extend later if we hit real PNT3 files.
        return w, h, bytes([160, 160, 160, 255]) * (w * h)


def _decode_argb8(data, w, h):
    out = bytearray(w * h * 4)
    for i in range(w * h):
        a, r, g, b = data[i * 4 + 3], data[i * 4 + 2], data[i * 4 + 1], data[i * 4 + 0]
        # stored ARGB8 little-endian word -> (b,g,r,a) byte order already
        # matches struct layout used by the engine's argb8 masks; swap to RGBA
        out[i * 4 + 0] = r
        out[i * 4 + 1] = g
        out[i * 4 + 2] = b
        out[i * 4 + 3] = a
    return bytes(out)


def _unpack_channel(value, mask, shift, count):
    if mask == 0 or count == 0:
        return 255
    field_max = mask >> shift
    return (((value & mask) >> shift) * 255) // field_max


def _decode_16bit(data, w, h, mmp):
    out = bytearray(w * h * 4)
    for i in range(w * h):
        (v,) = struct.unpack_from('<H', data, i * 2)
        r = _unpack_channel(v, mmp.rmask, mmp.rshift, mmp.rcount)
        g = _unpack_channel(v, mmp.gmask, mmp.gshift, mmp.gcount)
        b = _unpack_channel(v, mmp.bmask, mmp.bshift, mmp.bcount)
        a = 255 if mmp.amask == 0 else _unpack_channel(v, mmp.amask, mmp.ashift, mmp.acount)
        out[i * 4 + 0] = r
        out[i * 4 + 1] = g
        out[i * 4 + 2] = b
        out[i * 4 + 3] = a
    return bytes(out)


def _dxt1_block_colors(c0, c1):
    def rgb565(c):
        r = ((c >> 11) & 0x1F) * 255 // 31
        g = ((c >> 5) & 0x3F) * 255 // 63
        b = (c & 0x1F) * 255 // 31
        return r, g, b

    r0, g0, b0 = rgb565(c0)
    r1, g1, b1 = rgb565(c1)
    colors = [(r0, g0, b0, 255), (r1, g1, b1, 255)]
    if c0 > c1:
        colors.append(((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3, 255))
        colors.append(((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3, 255))
    else:
        colors.append(((r0 + r1) // 2, (g0 + g1) // 2, (b0 + b1) // 2, 255))
        colors.append((0, 0, 0, 0))
    return colors


def _decode_dxt(data, w, h, fmt):
    """Minimal pure-Python DXT1/DXT3 block decompressor (no external deps,
    so this runs the same on the sandbox and on the user's machine without
    extra installs beyond what's already in requirements.txt)."""
    out = bytearray(w * h * 4)
    blocks_w = max(1, (w + 3) // 4)
    blocks_h = max(1, (h + 3) // 4)
    pos = 0
    block_size = 8 if fmt == FORMAT_DXT1 else 16

    for by in range(blocks_h):
        for bx in range(blocks_w):
            block = data[pos:pos + block_size]
            pos += block_size

            if fmt == FORMAT_DXT3:
                alpha_bits = struct.unpack_from('<Q', block, 0)[0]
                color_block = block[8:16]
            else:
                alpha_bits = None
                color_block = block[0:8]

            c0, c1, idx_bits = struct.unpack('<HHI', color_block)
            colors = _dxt1_block_colors(c0, c1)

            for py in range(4):
                for px in range(4):
                    x, y = bx * 4 + px, by * 4 + py
                    if x >= w or y >= h:
                        continue
                    shift = 2 * (py * 4 + px)
                    ci = (idx_bits >> shift) & 0x3
                    r, g, b, a = colors[ci]
                    if alpha_bits is not None:
                        nibble_shift = 4 * (py * 4 + px)
                        a4 = (alpha_bits >> nibble_shift) & 0xF
                        a = a4 * 17  # 0..15 -> 0..255
                    out_idx = (y * w + x) * 4
                    out[out_idx + 0] = r
                    out[out_idx + 1] = g
                    out[out_idx + 2] = b
                    out[out_idx + 3] = a
    return bytes(out)


def _unpack_pnt3(src, npix, comp_size=None):
    """PNT3 = ARGB8 with run-length packing of transparent pixels (engine source: ce_mmpfile_decompress_pnt3).
    The header's mipmap_count field holds the stored size in bytes; when it is not smaller than the raw size
    (w*h*4) the data is plain ARGB8. Otherwise the stream is 32-bit words: a word that is 0 or > 1000000 is a
    literal pixel; any other word v is a run: the literals collected since the previous run are emitted, then
    v BYTES of zeros (v/4 transparent pixels). Trailing literals are emitted at the end."""
    raw = npix * 4
    if comp_size is None or comp_size >= raw:
        return bytes(src[:raw]).ljust(raw, b'\0')
    n = min(comp_size, len(src)) // 4
    words = struct.unpack_from('<%dI' % n, src, 0)
    out = []
    lit = []
    for v in words:
        if v == 0 or v > 1000000:
            lit.append(v)
        else:
            out.extend(lit); lit = []
            out.extend([0] * (v // 4))
    out.extend(lit)
    out = out[:npix] + [0] * max(0, npix - len(out))
    return struct.pack('<%dI' % npix, *out)


def parse(data):
    """Parse raw .mmp file bytes (e.g. read from inside a .res archive)
    into an MmpFile. `data` is the whole file's bytes."""
    (sig,) = struct.unpack_from('<I', data, 0)
    if sig != MMP_SIGNATURE:
        raise ValueError('bad .mmp signature: 0x%x' % sig)

    mmp = MmpFile()
    off = 4
    (mmp.width, mmp.height, mmp.mipmap_count, fmt_sig, mmp.bit_count,
     mmp.amask, mmp.ashift, mmp.acount,
     mmp.rmask, mmp.rshift, mmp.rcount,
     mmp.gmask, mmp.gshift, mmp.gcount,
     mmp.bmask, mmp.bshift, mmp.bcount,
     user_data_offset) = struct.unpack_from('<18I', data, off)

    mmp.format = _FORMAT_BY_SIGNATURE.get(fmt_sig, FORMAT_UNKNOWN)

    pixel_start = HEADER_SIZE
    # mip 0 size only (we only render the base level in the viewport)
    if mmp.format in (FORMAT_DXT1,):
        mip0_size = max(8, mmp.width * mmp.height // 2)
    elif mmp.format in (FORMAT_DXT3,):
        mip0_size = max(16, mmp.width * mmp.height)
    elif mmp.format in (FORMAT_R5G6B5, FORMAT_A1RGB5, FORMAT_ARGB4):
        mip0_size = mmp.width * mmp.height * 2
    elif mmp.format == FORMAT_ARGB8:
        mip0_size = mmp.width * mmp.height * 4
    else:
        mip0_size = 0

    if mmp.format == FORMAT_PNT3:
        mmp.texels = _unpack_pnt3(data[pixel_start:], mmp.width * mmp.height, mmp.mipmap_count)
        return mmp
    mmp.texels = data[pixel_start:pixel_start + mip0_size]
    return mmp
