"""
Voice-over for quest briefings.

Layout in Res/speech.res (checked on the game's own archive, 1485 voice lines):
  t\\briefing\\<quest>\\<N>.mp3   and an IDENTICAL copy at   s\\briefing\\<quest>\\<N>.mp3
where <quest> is the quest file name with 'q' -> '_' (z12q1 -> z12_1) and N is the
phrase number. Files are MP3, 44100 Hz, mono, 64 kbit/s (all 40 sampled).
Voice is optional: most quests of the game have none for most phrases.
Adding appends to the archive (existing entries stay byte-identical, verified);
speech.res.bak is kept on the first write.
"""
import os
import re
import shutil
import subprocess
import tempfile

import safesave
from resfile import ResFile

BRANCHES = ('t', 's')
GAME_FORMAT = 'MP3, 44100 Гц, моно, 64 кбит/с'


class SpeechError(Exception):
    pass


def quest_folder(quest_id):
    m = re.match(r'^(.*?)q(\d+)$', quest_id.lower())
    if not m:
        raise SpeechError('имя квеста должно быть вида z12q1')
    return '%s_%s' % (m.group(1), m.group(2))


def entry_names(quest_id, number):
    return ['%s\\briefing\\%s\\%d.mp3' % (b, quest_folder(quest_id), number) for b in BRANCHES]


def list_voices(speech_res, quest_id):
    """Phrase numbers that already have voice for this quest."""
    folder = '\\briefing\\%s\\' % quest_folder(quest_id)
    with ResFile(speech_res) as r:
        nums = {int(n.rsplit('\\', 1)[1][:-4]) for n in r.get_filename_list()
                if n.startswith('t') and folder in n.lower()[1:] and n.lower().endswith('.mp3')}
    return sorted(nums)


def _probe(path):
    ff = shutil.which('ffprobe')
    if not ff:
        return None
    out = subprocess.run([ff, '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                          'stream=codec_name,sample_rate,channels', '-of', 'csv=p=0', path],
                         capture_output=True, text=True).stdout.strip()
    return out or None


def prepare_mp3(src, work_dir=None):
    """Returns (path_to_game_format_mp3, note). Converts with ffmpeg when the file is not
    already MP3 / 44100 Hz / mono; raises SpeechError if it needs converting and ffmpeg is absent."""
    with open(src, 'rb') as f:
        head = f.read(4)
    is_mp3 = head[:3] == b'ID3' or (len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
    info = _probe(src)
    ok = is_mp3 and (info is None or info == 'mp3,44100,1')
    if ok:
        return src, 'файл уже в формате игры' if info else 'формат не проверен (нет ffprobe), файл взят как есть'
    ff = shutil.which('ffmpeg')
    if not ff:
        raise SpeechError('файл не в формате игры (%s), а ffmpeg не найден для конвертации. '
                          'Сконвертируй сам: %s' % (info or 'не MP3', GAME_FORMAT))
    out = os.path.join(work_dir or tempfile.mkdtemp(), 'voice.mp3')
    r = subprocess.run([ff, '-y', '-v', 'error', '-i', src, '-ac', '1', '-ar', '44100', '-b:a', '64k', out],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isfile(out):
        raise SpeechError('ffmpeg не смог сконвертировать файл: %s' % r.stderr.strip()[:200])
    return out, 'сконвертировано в %s' % GAME_FORMAT


def add_voice(speech_res, quest_id, number, mp3_path):
    """Writes the voice line for phrase `number` of the quest (both branches).
    Returns the note from prepare_mp3."""
    if number < 1:
        raise SpeechError('номер реплики начинается с 1')
    if not os.path.isfile(speech_res):
        raise SpeechError('нет файла %s' % speech_res)
    names = entry_names(quest_id, number)
    path, note = prepare_mp3(mp3_path)
    with open(path, 'rb') as f:
        data = f.read()
    if not data:
        raise SpeechError('пустой файл')
    safesave.backup_once(speech_res)
    with ResFile(speech_res, 'a') as r:
        for n in names:
            with r.open(n, 'w') as f:
                f.write(data)
    return note
