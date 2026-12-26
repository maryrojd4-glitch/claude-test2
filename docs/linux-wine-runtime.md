# Headless Linux/Wine runtime test

## Purpose

This workflow attempts to launch the original 32-bit PZ-1 game on a GitHub-hosted Ubuntu runner, with a virtual X11 display and no physical GPU/monitor. It is intended to collect real process-startup and ASI-loader logs without using the user's Acer.

Workflow: `.github/workflows/linux-wine-inventory-runtime.yml`

Trigger: manual `workflow_dispatch` only. Creating or editing this file does not run it.

## Runtime stack

- Ubuntu 24.04 GitHub-hosted runner.
- 32-bit Wine prefix (`WINEARCH=win32`).
- Xvfb virtual display at 1280x720x24.
- Full extraction of the public `PZ-1/3dfpfpu.zip` release archive. The game is launched from its own directory so relative resource paths resolve.
- DxWrapper DirectDraw 7 package v1.10.8800.25, using its `ddraw.dll` stub and ASI plugin loader.
- `ei_inv_grid.asi` and `ei_inv_trace.asi` are placed in the game's `plugins` directory.

The workflow does not download or use a Windows VM, remote desktop, user credentials, or repository secrets.

## Trace plugin compatibility

`inv_trace.c` was changed for unattended execution:

- Removed its blocking `MessageBoxW`; hook installation starts automatically.
- The trace plugin deliberately skips its wheel hook at `0x6210F0`, because `inv_grid.asi` already owns that address.
- The other trace hooks remain enabled: `set_layout`, `mousedown`, `btn_down`, and `getitem`.

`layout_probe` is intentionally excluded from this runtime workflow and is not built or loaded.

## Artifacts

The workflow uploads `linux-wine-inventory-runtime` with:

- `inv_grid.log`
- `inv_trace.log`
- DxWrapper log, if produced
- Wine initialization output and game stderr/stdout
- `runtime-smoke-report.md`
- game exit status and process snapshot

## Important limitation: startup smoke test, not yet an inventory interaction test

This first cloud runtime stage launches the game for up to 100 seconds and verifies whether DxWrapper and the two ASI plugins start. It does **not** yet load a save, navigate the menus, or click/scroll the inventory.

That final step needs a known-good test save and verified menu/navigation procedure. No save file is currently part of this repository workflow, and guessing the game's save format/path or menu keystrokes would make the test unreliable.

Interpretation:
- `START` and `HOOK` lines prove that the plugin loaded and installed its hooks in the game process.
- They do not prove that the inventory screen opened or that the 4x6 grid behaves correctly.
- A 100-second timeout may simply mean the game stayed open; it is not automatically a crash.
- Wine/Xvfb/DirectDraw compatibility is still an experimental assumption until this workflow has actually been run.

## Next stage after first successful launch

1. Confirm the game starts and both ASI logs appear.
2. Add a dedicated test-save fixture in a safe, redistributable form.
3. Establish deterministic menu navigation or a small in-game test harness.
4. Automate inventory open, hover, click, drag/drop, and wheel events.
5. Assert expected log events and archive the complete trace.

No workflow execution is performed automatically by commits to this repository.
