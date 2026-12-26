#!/usr/bin/env python3
"""Static verification of inventory-hook signatures in the original 32-bit game.exe.
Does not launch the game or execute/inject any ASI.
"""
from __future__ import annotations
import argparse
import struct
import sys
from pathlib import Path

LAYOUT_HOOKS = [
    ("ui_e70e0", 0x5E70E0, "83 ec 10 53 8b d9"),
    ("ui_e7680", 0x5E7680, "83 ec 18 53 8b d9"),
    ("ui_e8450", 0x5E8450, "83 ec 20 53 8b d9"),
    ("item_draw", 0x5ECA10, "55 8b ec 6a ff"),
    ("slot_click", 0x5EE310, "56 8d 54 24 0c"),
]
GRID_PATCHES = [
    ("region8", 0x62052E, "8b 86 80 01 00 00 8b ce 8d 50 64 52 68 ee 02 00 00 50 6a 32"),
    ("getitem", 0x621FA4, "8b 54 24 10 8b 8e 50 01 00 00 83 c2 ce 89 54 24 18 db 44 24 18 d8 0d 9c d0 73 00 d8 84 8e 5c 01 00 00 e8 71 65 0c 00"),
    ("clamp1", 0x620D96, "8b 96 88 01 00 00"),
    ("clamp2", 0x621BCD, "8b 86 a0 01 00 00"),
    ("render", 0x621B50, "6a ff 68 58 ca 72 00"),
    ("item", 0x5ECA10, "55 8b ec 6a ff"),
    ("text", 0x5FDE20, "83 ec 38 57 8b f9"),
    ("quad", 0x5E70E0, "83 ec 10 53 8b d9"),
    ("inside", 0x5FFD30, "83 ec 08 8b 44 24 0c"),
    ("blit", 0x5FDA80, "81 ec 84 00 00 00"),
    ("wheel", 0x6210F0, "8b 44 24 10 56 8b f1"),
    ("bdraw", 0x5E6D90, "55 8b ec 83 ec 5c"),
]

def parse_pe(path: Path):
    data = path.read_bytes()
    if len(data) < 0x100 or data[:2] != b"MZ":
        raise ValueError("File is not a PE executable (missing MZ signature).")
    peoff = struct.unpack_from("<I", data, 0x3C)[0]
    if data[peoff:peoff + 4] != b"PE\0\0":
        raise ValueError("PE signature not found.")
    machine, nsections, _, _, _, opt_size, _ = struct.unpack_from("<HHIIIHH", data, peoff + 4)
    opt = peoff + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    if machine != 0x14C or magic != 0x10B:
        raise ValueError(f"Expected 32-bit x86 PE; machine=0x{machine:04X}, optional_magic=0x{magic:04X}.")
    image_base = struct.unpack_from("<I", data, opt + 28)[0]
    sections = []
    sec_off = opt + opt_size
    for i in range(nsections):
        off = sec_off + i * 40
        name = data[off:off + 8].split(b"\0", 1)[0].decode("ascii", "replace")
        virtual_size, virtual_address, raw_size, raw_ptr = struct.unpack_from("<IIII", data, off + 8)
        sections.append((name, virtual_address, virtual_size, raw_ptr, raw_size))
    return data, image_base, sections

def read_va(data, image_base, sections, va, length):
    rva = va - image_base
    for name, sec_va, virtual_size, raw_ptr, raw_size in sections:
        if sec_va <= rva < sec_va + max(virtual_size, raw_size):
            delta = rva - sec_va
            if delta + length > raw_size:
                raise ValueError(f"VA 0x{va:08X}: section {name} has insufficient raw bytes.")
            start = raw_ptr + delta
            return data[start:start + length], name, start
    raise ValueError(f"VA 0x{va:08X} is outside all PE sections.")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("game_exe", type=Path)
    ap.add_argument("--report", type=Path, required=True)
    args = ap.parse_args()
    lines = [
        "# Inventory hook static verification", "",
        f"- Executable: {args.game_exe.name}",
        f"- File size: {args.game_exe.stat().st_size:,} bytes",
        "- Test type: static PE/signature check; game and ASI were NOT executed.", ""
    ]
    failed = False
    try:
        data, image_base, sections = parse_pe(args.game_exe)
        lines += [f"- PE image base: 0x{image_base:08X}", "- Architecture: 32-bit x86", ""]
        for heading, checks in (("Claude's five inventory hooks", LAYOUT_HOOKS),
                                ("Additional inv_grid safety guards", GRID_PATCHES)):
            lines += [f"## {heading}", "",
                      "| Site | VA | Result | Expected | Actual |",
                      "|---|---:|---|---|---|"]
            for name, va, hex_bytes in checks:
                expected = bytes.fromhex(hex_bytes)
                try:
                    actual, section, offset = read_va(data, image_base, sections, va, len(expected))
                    ok = actual == expected
                    status = "PASS" if ok else "MISMATCH"
                    lines.append(
                        f"| {name} | 0x{va:08X} | {status} ({section}, file+0x{offset:X}) "
                        f"| {expected.hex(' ')} | {actual.hex(' ')} |"
                    )
                    failed |= not ok
                except ValueError as exc:
                    lines.append(f"| {name} | 0x{va:08X} | ERROR | {expected.hex(' ')} | {exc} |")
                    failed = True
    except Exception as exc:
        lines += ["## FATAL ERROR", "", f"{type(exc).__name__}: {exc}"]
        failed = True
    lines += [
        "", "## Interpretation", "",
        "- PASS means the expected original bytes are present at that virtual address in this executable.",
        "- MISMATCH means the ASI's hard-coded address/signature must not be trusted for this executable.",
        "- This test does not prove a hook is called at runtime, its calling convention is correct, or the inventory UI works.",
        "- Runtime confirmation still requires a game session with a loaded save, the diagnostic ASI, and an inventory trace log.", ""
    ]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
