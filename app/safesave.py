"""
Crash-safety helpers shared by the .mob editor and the database editor.

- atomic_write: write to <path>.tmp, then os.replace -- a crash in the middle
  of saving can never leave a half-written file in place of the real one.
- backup_once: before the FIRST overwrite of a real game file, keep the
  untouched original next to it as <path>.bak (never overwritten again).
- autosave files: <path>.autosave, written (debounced) after every edit, so
  a crash loses at most the last second or so. Saving for real removes it.
"""
import os
import shutil


def autosave_path(path):
    return path + '.autosave'


def atomic_write(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp, path)


def backup_once(path):
    """Copies path -> path.bak if path exists and no .bak exists yet.
    Returns the .bak path when a backup was made, else None."""
    bak = path + '.bak'
    if os.path.isfile(path) and not os.path.exists(bak):
        shutil.copy2(path, bak)
        return bak
    return None


def write_autosave(path, data):
    atomic_write(autosave_path(path), data)


def has_autosave(path):
    return os.path.isfile(autosave_path(path))


def clear_autosave(path):
    try:
        os.remove(autosave_path(path))
    except FileNotFoundError:
        pass
