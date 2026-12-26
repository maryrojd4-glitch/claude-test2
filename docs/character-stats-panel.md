# Character statistics panel: source tracing and bottom-strip layout

Status: static reverse-engineering notes; no runtime validation and no game patch has been made.

## Scope

Investigate the left-hand character information/statistics panel on the camp Equipment screen. The backpack viewport remains 4 columns x 6 rows. Do not change its dimensions, item scale, item storage, or hit-testing as part of this task.

The goal is to move the contents of the 200x300 panel into the 800x100 strip at the bottom, arranged as three side-by-side columns, each 200x100.

## Confirmed from current static analysis (docs/inventory-analysis.md, section 12)

- During screen activation, code around 0x60C870 creates a 0x17C-byte panel object.
- The panel pointer is stored at [screen + 0x1D8].
- Its constructor is called at 0x5FE700; the vtable is subsequently set to 0x741ABC (after an intermediate 0x741B58).
- Panel build/draw method: 0x622DB0 (vtable slot +0x48).
- The panel frame rectangle is stored at panel+0xD8..0xE4, values (0,100,200,400).
- The build method emits 12 atlas-0 sprites and creates click regions. Known sprite coordinate ranges include arrows at x=8..24 and 176..192, y=125..145; frame pieces around x=14..186, y=110..160; and eight small icons around x=140..180, y=165..255.
- Click regions are created around (0,125,30,145) and (170,125,200,145); additional clickable "+" regions are created in 0x6232D0.
- A 200x300 text surface is created with 0x5FCC00(tf,0,100,200,400,5,1).
- Text is written by 0x623880 through 0x5FDE20, using local rectangles on that surface.
- Text keys observed in panel construction include magic_skills, lmp_pers_tall, lmp_points_left, and infounit_*. These identify the panel, but do not yet establish the exact live data fields or getter functions supplying every displayed value.
- The panel is the left character-statistics block, not the right selected-item description panel. The right-side elements at screen+0x164 / screen+0x1DC belong to a different class.

## Proposed three-column mapping

Treat the original panel's local 200x300 content as three horizontal bands of 200x100, then place those bands side by side:

- source band 0: local y 0..99 -> destination x 0..199;
- source band 1: local y 100..199 -> destination x 200..399;
- source band 2: local y 200..299 -> destination x 400..599;
- destination y is the bottom strip's y origin plus the source y within its 100-pixel band.

Conceptually: column = floor(local_y / 100), dest_x = local_x + 200*column, dest_y = strip_y + (local_y % 100).

This is a layout hypothesis, not a patch specification yet. The 800x100 strip has room for three 200-pixel columns (600x100), leaving 200 pixels unused. Preserve original scale and typography; do not shrink the entire 200x300 panel to 200x100.

Every visual and interactive layer must use the same mapping:
1. atlas sprites and frame quads;
2. text surface content;
3. click/hit rectangles, including "+" controls;
4. any hover/tooltip regions or invalidation rectangles.

Do not simply move the outer frame rectangle. The text surface and hit regions are independent objects and must be relocated consistently.

## Unresolved questions for the next analysis

1. Trace the data flow for every dynamic value displayed in the panel: text key, caller, getter/function, object pointer, field offset, formatting, and final text rectangle.
2. Identify whether the panel is rebuilt on every update or only on activation; find the update path for changing health/attributes/skill points.
3. Disassemble the complete call paths around 0x60C870, 0x60D255, 0x5FE700, 0x622DB0, 0x6232D0, and 0x623880.
4. Determine how the 200x300 text surface is composited to the screen. Establish whether it can be drawn as three clipped 200x100 slices or whether a 600x100 destination surface is safer.
5. Check every sprite and hit rectangle against the proposed band boundaries. Any element crossing y=100 or y=200 needs deliberate clipping or a separately mapped placement; do not silently split its interaction region.
6. Identify panel vtable entries and object fields used for live character data. Do not guess offsets from displayed text labels.
7. Only after the above is documented, implement a diagnostic-only runtime trace. Verify original bytes/signatures and calling conventions before installing hooks.

## Required output from the research

Produce a table with: visible label/key, source function, source object, field offset or getter, formatting routine, original rectangle, proposed destination column/rectangle, and confidence (static / runtime-confirmed / unknown).

No modifications to game.exe, no changes to backpack grid, no changes to equipment/quick slots, and no workflow execution without explicit approval.
