#!/usr/bin/env python3
"""Summarize ei_layout_probe.log and ei_inv_trace.log without executing game code."""
from __future__ import annotations
import argparse
import re
from collections import Counter
from pathlib import Path

def read_lines(path):
    return path.read_text(encoding="utf-8", errors="replace").splitlines() if path and path.exists() else []

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", type=Path)
    ap.add_argument("--trace", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    layout = read_lines(a.layout)
    trace = read_lines(a.trace)
    hooks = Counter()
    skipped = Counter()
    for line in layout:
        m = re.search(r"\bHOOK\s+(\w+)", line)
        if m: hooks[m.group(1)] += 1
        m = re.search(r"\bSKIP\s+(\w+)", line)
        if m: skipped[m.group(1)] += 1
    events = Counter()
    for line in trace:
        m = re.search(r"\b(?:\d+\s+)?(set_layout|mousedown|wheel|btn_down|getitem)\b", line)
        if m: events[m.group(1)] += 1
        if "getitem -> item=" in line: events["getitem_return"] += 1
        if "STATE " in line: events["state_change"] += 1
        if "WHEEL " in line: events["wheel_detail"] += 1
    lines = [
        "# Inventory runtime trace analysis", "",
        f"- layout_probe log: {a.layout}" if a.layout else "- layout_probe log: not supplied",
        f"- inv_trace log: {a.trace}" if a.trace else "- inv_trace log: not supplied",
        f"- layout_probe lines: {len(layout)}",
        f"- inv_trace lines: {len(trace)}", "",
        "## Hook installation", "",
        "| Hook | Installed | Skipped |",
        "|---|---:|---:|",
    ]
    names = sorted(set(hooks) | set(skipped))
    if names:
        for name in names: lines.append(f"| {name} | {hooks[name]} | {skipped[name]} |")
    else:
        lines.append("| No hook records found | 0 | 0 |")
    lines += ["", "## Runtime events", "", "| Event | Records |", "|---|---:|"]
    if events:
        for name, count in sorted(events.items()): lines.append(f"| {name} | {count} |")
    else:
        lines.append("| No recognized events | 0 |")
    source = Path("asi/inv_grid.c")
    source_note = "not found"
    if source.exists():
        src = source.read_text(encoding="utf-8", errors="replace")
        mc = re.search(r"static int COLS\s*=\s*(\d+)\s*,\s*ROWS\s*=\s*(\d+)", src)
        if mc:
            cols, rows = int(mc.group(1)), int(mc.group(2))
            source_note = f"current ASI defaults: {cols} columns x {rows} rows"
            if (cols, rows) != (4, 6):
                source_note += " — DOES NOT YET MATCH the requested 4x6 grid"
            else:
                source_note += " — matches requested 4x6 grid"
    lines += ["", "## Current ASI grid defaults", "", source_note, "", "## Interpretation", "",
        "- These counts summarize records already present in the supplied logs; they do not simulate game events.",
        "- A hook marked installed only means its diagnostic plugin wrote an installation record. It does not prove correct arguments or UI behavior.",
        "- getitem_return records are the strongest available evidence here for cursor-to-item resolution.",
        "- To verify actual draw/click behavior, logs must come from a game session in which the inventory was opened and interacted with.",
        "- GitHub-hosted Windows runners are non-interactive for this workflow; this job does not launch the game or inject ASI files.", ""]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))

if __name__ == "__main__":
    main()
