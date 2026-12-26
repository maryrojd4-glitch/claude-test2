#!/usr/bin/env python3
"""Dump raw bytes and best-effort x86 disassembly around known character-panel routines."""
from __future__ import annotations
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_inventory_hooks import parse_pe, read_va

WINDOWS = [
    ("screen_activate", 0x60C870, 0x260),
    ("panel_create_site", 0x60D220, 0x120),
    ("panel_constructor", 0x5FE700, 0x180),
    ("panel_build", 0x622DB0, 0x520),
    ("panel_click_handlers", 0x6232D0, 0x420),
    ("panel_text_writer", 0x623880, 0x380),
]
VTABLES = [
    ("panel_vtable_final", 0x741ABC, 0x60),
    ("panel_vtable_intermediate", 0x741B58, 0x60),
]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("game_exe", type=Path)
    ap.add_argument("--report", type=Path, required=True)
    args = ap.parse_args()
    data, base, sections = parse_pe(args.game_exe)
    out = [
        "# Character statistics panel: executable dump", "",
        f"- Executable: {args.game_exe.name}",
        f"- Image base: 0x{base:08X}",
        "- Static byte/disassembly dump only; the game is not launched.", "",
        "## Code windows", ""
    ]
    try:
        from capstone import Cs, CS_ARCH_X86, CS_MODE_32
        md = Cs(CS_ARCH_X86, CS_MODE_32)
        have_capstone = True
    except Exception:
        md = None
        have_capstone = False
    if not have_capstone:
        out.append("Capstone is unavailable; only raw hex bytes are included.")
    for name, va, length in WINDOWS:
        try:
            raw, section, offset = read_va(data, base, sections, va, length)
        except Exception as exc:
            out += [f"### {name} @ 0x{va:08X}", "", f"Read error: {exc}", ""]
            continue
        out += [f"### {name} @ 0x{va:08X}", "", f"- Section: {section}; file offset: 0x{offset:X}; length: 0x{length:X}", "",
                "Raw bytes:", ""]
        for pos in range(0, len(raw), 16):
            out.append(f"{va + pos:08X}: {raw[pos:pos+16].hex(' ')}")
        if have_capstone:
            out += ["", "Linear x86 decode (window boundaries are approximate; verify function boundaries):", ""]
            for ins in md.disasm(raw, va):
                out.append(f"{ins.address:08X}: {ins.bytes.hex(' '):<24} {ins.mnemonic} {ins.op_str}".rstrip())
        out.append("")
    out += ["## Vtable/data windows", ""]
    for name, va, length in VTABLES:
        try:
            raw, section, offset = read_va(data, base, sections, va, length)
            out += [f"### {name} @ 0x{va:08X}", "", f"- Section: {section}; file offset: 0x{offset:X}", ""]
            for pos in range(0, len(raw), 16):
                out.append(f"{va + pos:08X}: {raw[pos:pos+16].hex(' ')}")
            out.append("")
        except Exception as exc:
            out += [f"### {name} @ 0x{va:08X}", "", f"Read error: {exc}", ""]
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))

if __name__ == "__main__":
    main()
