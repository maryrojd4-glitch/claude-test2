"""
Load every database file out of database.res / databaselmp.res as TypedDb
objects, and write them back into a (new) .res archive. Entries that are not
database files (the .adb animation-database files) are copied through
unchanged.
"""
import os

import eidb_schema
import safesave
from resfile import ResFile


class DbArchive:
    def __init__(self, res_path, schema=None, source_path=None):
        """source_path: read from this file (e.g. an .autosave) while
        self.path stays the real archive that Save writes to."""
        self.path = res_path
        self.dirty = bool(source_path and source_path != res_path)
        self.schema = schema or eidb_schema.Schema()
        self.order = []          # original entry names, original order
        self.raw = {}            # name -> bytes for non-db entries
        self.dbs = {}            # name -> TypedDb (editable)
        with ResFile(source_path or res_path) as r:
            for name in r.get_filename_list():
                with r.open(name) as f:
                    data = f.read()
                self.order.append(name)
                if eidb_schema.schema_name_for(name):
                    self.dbs[name] = eidb_schema.TypedDb(name, data, self.schema)
                else:
                    self.raw[name] = data

    def _write(self, target):
        tmp = target + '.tmp'
        with ResFile(tmp, 'w') as r:
            for name in self.order:
                data = self.dbs[name].to_bytes() if name in self.dbs else self.raw[name]
                with r.open(name, 'w') as f:
                    f.write(data)
        os.replace(tmp, target)

    def autosave(self):
        """Writes <path>.autosave; the real archive is untouched."""
        self._write(safesave.autosave_path(self.path))

    def save(self, out_path=None):
        """Atomic write; the first overwrite of an existing archive keeps
        the untouched original as <file>.bak."""
        out_path = out_path or self.path
        safesave.backup_once(out_path)
        self._write(out_path)
        safesave.clear_autosave(self.path)
        self.path = out_path
        safesave.clear_autosave(out_path)
        self.dirty = False
        return out_path
