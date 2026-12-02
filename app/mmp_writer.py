"""Writes .mmp textures (the game's texture container). DXT1 (opaque / 1-bit alpha) or ARGB8.

Header layout confirmed against real game files (76 bytes, 19 x uint32): the DXT1 files of the game carry the
A1RGB5-style channel masks, ARGB8 files the plain 8-bit masks. Mip chains of the game's DXT1 files stop at 4x4.
"""
import struct
import numpy as np
from PIL import Image

SIG = 0x504D4D
_DXT1_HEADER = (0x31545844, 4, 32768, 15, 1, 31744, 10, 5, 992, 5, 5, 31, 0, 5, 0)
_ARGB8_HEADER = (0x8888, 32, 0xFF000000, 24, 8, 0x00FF0000, 16, 8, 0x0000FF00, 8, 8, 0x000000FF, 0, 8, 0)


def _mip_sizes(w, h, min_side):
    sizes = [(w, h)]
    while min(w, h) // 2 >= min_side:
        w, h = max(1, w // 2), max(1, h // 2)
        sizes.append((w, h))
    return sizes


def _to565(rgb):
    r = np.rint(rgb[..., 0] * 31 / 255).astype(np.uint16)
    g = np.rint(rgb[..., 1] * 63 / 255).astype(np.uint16)
    b = np.rint(rgb[..., 2] * 31 / 255).astype(np.uint16)
    return (r << 11) | (g << 5) | b


def _from565(c):
    r = ((c >> 11) & 31).astype(np.float32) * 255 / 31
    g = ((c >> 5) & 63).astype(np.float32) * 255 / 63
    b = (c & 31).astype(np.float32) * 255 / 31
    return np.stack([r, g, b], axis=-1)


def encode_dxt1(rgb):
    """rgb: uint8 array (H, W, 3), H and W multiples of 4 -> DXT1 bytes (4-colour mode only)."""
    h, w, _ = rgb.shape
    blocks = rgb.reshape(h // 4, 4, w // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 3).astype(np.float32)
    lo, hi = blocks.min(axis=1), blocks.max(axis=1)
    inset = (hi - lo) / 16.0                        # standard inset towards the middle improves the fit
    lo, hi = lo + inset, hi - inset
    c0 = _to565(np.clip(hi, 0, 255))
    c1 = _to565(np.clip(lo, 0, 255))
    swap = c0 < c1
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    p0, p1 = _from565(c0), _from565(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], axis=1)       # (n, 4, 3)
    d = ((blocks[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(axis=3)           # (n, 16, 4)
    idx = d.argmin(axis=2).astype(np.uint32)
    flat = c0 == c1                                                               # 3-colour mode: use index 0 only
    idx[flat] = 0
    bits = np.zeros(len(idx), np.uint32)
    for p in range(16):
        bits |= idx[:, p] << (2 * p)
    out = np.zeros(len(idx), dtype=[('c0', '<u2'), ('c1', '<u2'), ('bits', '<u4')])
    out['c0'], out['c1'], out['bits'] = c0, c1, bits
    return out.tobytes()


def decode_check(data):
    """Round trip helper for tests: parse with the viewer's own reader."""
    import mmp_parser
    m = mmp_parser.parse(data)
    return m, m.rgba_mip0()


def write_mmp(img, fmt='dxt1'):
    """img: PIL image. Returns the .mmp file bytes (with mip maps)."""
    img = img.convert('RGBA')
    w, h = img.size
    if fmt == 'dxt1':
        if w % 4 or h % 4:
            raise ValueError('DXT1 needs width and height divisible by 4')
        sizes = _mip_sizes(w, h, 4)
    else:
        sizes = _mip_sizes(w, h, 1)
    body = bytearray()
    for mw, mh in sizes:
        m = img if (mw, mh) == (w, h) else img.resize((mw, mh), Image.BOX)
        a = np.asarray(m, dtype=np.uint8)
        if fmt == 'dxt1':
            body += encode_dxt1(a[..., :3])
        else:
            body += a[..., [2, 1, 0, 3]].tobytes()          # B, G, R, A little-endian ARGB word
    hdr = _DXT1_HEADER if fmt == 'dxt1' else _ARGB8_HEADER
    return struct.pack('<19I', SIG, w, h, len(sizes), *hdr) + bytes(body)
