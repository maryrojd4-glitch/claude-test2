"""
Evil Islands quest/mission script files (Maps/z<N>q<M>.mq).

Reverse-engineered from the game's own 28 .mq files (no public format
description exists; nothing below comes from documentation):

  header   4 x uint32 LE:  magic 0x019CE23C, version 6, heap_end, <81 or 87>
  heap     file offsets 16 .. heap_end : exactly SIX strings, back to back,
           each starting on a 16-byte boundary and occupying align16(length)
           bytes (NUL padded; no terminator when length is a multiple of 16)
  tail     heap_end .. EOF : records; for each heap string there is ONE
           (uint32 length, uint32 file_offset) pair somewhere in the tail.
           The rest of the tail (pointers, short-string lengths and the
           resource-name strings at the very end) does not depend on the
           heap layout.

The six strings, in file order (confirmed on all 28 files):
  0,1,2  briefing scripts: "receive", "reject", "complete".
         first line = title, then "#show Name", "#CAMERA ...", "#phrase Name  N"
         + the spoken text on the next line(s)
  3      the quest text: title, description, then "#subobj  N" blocks
         (objective title + description)
  4      zone script: "## name", "#zone ...", "#res", "#maps", "#exit",
         "#deploy", "#remove", "#view" ...
  5      the quest data: a Nival .reg file (the entry "<quest>\\quest.reg") -- reward exp / money /
         items of the three briefings, the quests given on receive, the quest places on the map.
         Edited as structured values (reg_file.py); keys cannot be added.

The whole file is in fact an ordinary RES archive (same magic): its six entries are
"briefing <q>_1/_2/_3", "quest <q>", "<q>\\map.txt", "<q>\\quest.reg", physically in this order; the
"tail" is simply the archive's entry table.

Because the heap is rebuilt from the strings, any text may become longer or
shorter: the heap is re-laid-out, the (length, offset) records and heap_end
are rewritten, and everything else is copied through byte-for-byte. A file
loaded and saved without edits is byte-identical (checked on all 28 files).
Text is Windows-1251 with CRLF line breaks.
"""
import struct

MAGIC = 0x019CE23C
CODEPAGE = 'cp1251'
STRING_NAMES = ['Брифинг: получение', 'Брифинг: отказ', 'Брифинг: выполнено',
                'Квест (название, описание, цели)', 'Скрипт зоны', 'Данные квеста (двоичные)']
TEXT_STRINGS = (0, 1, 2, 3, 4)


def _al(n):
    return (n + 15) // 16 * 16


class MqError(Exception):
    pass


class MqFile:
    def __init__(self, data):
        if len(data) < 16:
            raise MqError('file too short')
        self.magic, self.version, heap_end, self.extra = struct.unpack_from('<4I', data, 0)
        if self.magic != MAGIC:
            raise MqError('not an .mq file (magic %#x)' % self.magic)
        if heap_end > len(data) or heap_end < 16:
            raise MqError('bad heap_end')
        cand = {}
        for k in range(heap_end, len(data) - 7):
            L, O = struct.unpack_from('<II', data, k)
            if O % 16 == 0 and 16 <= O < heap_end and 0 < L <= heap_end - O:
                cand.setdefault(O, {}).setdefault(L, []).append(k)

        def chain(pos):
            if pos == heap_end:
                return []
            for L, ks in cand.get(pos, {}).items():
                nxt = pos + _al(L)
                if nxt <= heap_end:
                    r = chain(nxt)
                    if r is not None:
                        return [(pos, L, ks)] + r
            return None

        ch = chain(16)
        if ch is None or len(ch) != 6 or any(len(ks) != 1 for _p, _l, ks in ch):
            raise MqError('heap layout not recognised (expected 6 referenced strings)')
        self.strings = [bytes(data[p:p + L]) for p, L, _ks in ch]
        self._rec_pos = [ks[0] for _p, _l, ks in ch]       # tail position of each (len, ofs) record
        self.tail = bytearray(data[heap_end:])
        self._tail_base = heap_end                          # original heap_end (for record positions)
        self._orig_strings = list(self.strings)

    @classmethod
    def open(cls, path):
        with open(path, 'rb') as f:
            return cls(f.read())

    # -- text access ---------------------------------------------------------
    def get_text(self, i):
        return self.strings[i].decode(CODEPAGE, errors='replace').replace('\r\n', '\n')

    def set_text(self, i, text):
        """Replaces string i. Line breaks are stored as CRLF. Raises
        UnicodeEncodeError for characters not in Windows-1251. Unchanged text
        keeps its exact original bytes."""
        if i not in TEXT_STRINGS:
            raise MqError('string %d is not text' % i)
        if text == self.get_text(i):
            return
        raw = text.replace('\r\n', '\n').replace('\n', '\r\n').encode(CODEPAGE)
        if not raw:
            raise MqError('a script string cannot be empty')
        self.strings[i] = raw

    # -- quest data (string 5 = quest.reg) -------------------------------------
    def get_reg(self):
        """The quest data as a reg_file.RegFile (a fresh copy on every call)."""
        import reg_file
        return reg_file.RegFile(self.strings[5])

    def set_reg(self, reg):
        """Stores an edited reg_file.RegFile; unchanged data keeps its exact bytes."""
        raw = reg.to_bytes()
        if raw != self.strings[5]:
            self.strings[5] = raw

    def is_modified(self):
        return self.strings != self._orig_strings

    # -- serialisation ---------------------------------------------------------
    def to_bytes(self):
        heap = bytearray()
        offsets = []
        for s in self.strings:
            offsets.append(16 + len(heap))
            heap += s + b'\0' * (_al(len(s)) - len(s))
        heap_end = 16 + len(heap)
        tail = bytearray(self.tail)
        for i, rec in enumerate(self._rec_pos):
            struct.pack_into('<II', tail, rec - self._tail_base, len(self.strings[i]), offsets[i])
        head = struct.pack('<4I', self.magic, self.version, heap_end, self.extra)
        return head + bytes(heap) + bytes(tail)
