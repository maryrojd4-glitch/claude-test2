"""
Structured view of the .mq text strings: briefing dialogues (strings 0-2) and the
quest text (string 3). parse_* / format_* are exact inverses on all of the game's
own 28 files (checked), so editing through this layer changes only what you touch.

Briefing:  <title>
           #show <Name> | #CAMERA <args> | #NOLIPS | #phrase <Name>  <N> + text lines
Quest:     <title> / <description lines> / (#subobj  <N> / <title> / <description lines>)*
"""
import re

CAMERA_WORDS = {'show': '#show', 'camera': '#CAMERA', 'nolips': '#NOLIPS', 'phrase': '#phrase'}
_HEAD = re.compile(r'^#(\w+)(\s*)(.*)$')


class Step:
    """cmd: 'show' | 'camera' | 'nolips' | 'phrase' | 'raw'.
    show: arg = name; camera: arg = numbers as typed; phrase: speaker, num, text."""
    def __init__(self, cmd, arg='', speaker='', num=0, text='', head=None, raw=''):
        self.cmd, self.arg, self.speaker, self.num, self.text = cmd, arg, speaker, num, text
        self.head = head or CAMERA_WORDS.get(cmd, '')
        self.raw = raw
        self.sep = ' '

    def label(self):
        if self.cmd == 'phrase':
            t = self.text.replace('\n', ' ')
            return '%d. %s: %s' % (self.num, self.speaker, t[:70] + ('…' if len(t) > 70 else ''))
        if self.cmd == 'show':
            return 'показать: %s' % self.arg
        if self.cmd == 'camera':
            return 'камера: %s' % self.arg
        if self.cmd == 'nolips':
            return 'без анимации губ'
        return self.raw


def parse_briefing(text):
    lines = text.split('\n')
    if lines and lines[-1] == '':
        lines.pop()                      # texts end with a newline
    title = lines[0] if lines else ''
    steps, cur = [], None
    for ln in lines[1:]:
        m = _HEAD.match(ln)
        if m:
            cur = None
            word, sep, rest = m.group(1).lower(), m.group(2), m.group(3)
            head = '#' + m.group(1)
            if word == 'phrase':
                mm = re.match(r'^(\S+)\s+(\d+)\s*$', rest)
                if mm is None:
                    steps.append(Step('raw', raw=ln)); continue
                cur = Step('phrase', speaker=mm.group(1), num=int(mm.group(2)), head=head, text='')
                cur._first = True
                steps.append(cur)
            elif word == 'show':
                steps.append(Step('show', arg=rest, head=head)); steps[-1].sep = sep
            elif word == 'camera':
                steps.append(Step('camera', arg=rest, head=head)); steps[-1].sep = sep
            elif word == 'nolips' and not rest:
                steps.append(Step('nolips', head=head))
            else:
                steps.append(Step('raw', raw=ln))
        elif cur is not None:
            cur.text = ln if getattr(cur, '_first', False) else cur.text + '\n' + ln
            cur._first = False
        else:
            steps.append(Step('raw', raw=ln))
    return title, steps


def format_briefing(title, steps):
    out = [title]
    for s in steps:
        if s.cmd == 'phrase':
            out.append('%s %s  %d' % (s.head or '#phrase', s.speaker, s.num))
            out.extend(s.text.split('\n'))
        elif s.cmd in ('show', 'camera'):
            out.append((s.head + s.sep + s.arg) if s.arg else s.head)
        elif s.cmd == 'nolips':
            out.append(s.head)
        else:
            out.append(s.raw)
    return '\n'.join(out) + '\n'


def new_step(cmd, steps):
    if cmd == 'phrase':
        nums = [s.num for s in steps if s.cmd == 'phrase']
        last = next((s.speaker for s in reversed(steps) if s.cmd == 'phrase'), 'Hero')
        return Step('phrase', speaker=last, num=(max(nums) + 1 if nums else 1), text='Текст реплики')
    if cmd == 'show':
        return Step('show', arg='Hero')
    if cmd == 'camera':
        return Step('camera', arg='5')
    return Step('nolips')


# ---- quest text -------------------------------------------------------------------

class Objective:
    def __init__(self, num, title, text):
        self.num, self.title, self.text = num, title, text


def parse_quest(text):
    lines = text.split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    title = lines[0] if lines else ''
    desc, objs, cur, state = [], [], None, 'desc'
    for ln in lines[1:]:
        m = re.match(r'^#subobj\s+(\d+)\s*$', ln)
        if m:
            cur = Objective(int(m.group(1)), None, [])
            objs.append(cur)
            state = 'otitle'
        elif state == 'desc':
            desc.append(ln)
        elif state == 'otitle':
            cur.title = ln
            state = 'otext'
        else:
            cur.text.append(ln)
    for o in objs:
        o.text = '\n'.join(o.text)
        o.title = o.title or ''
    return title, '\n'.join(desc), objs


def format_quest(title, desc, objs):
    out = [title] + desc.split('\n')
    for o in objs:
        out.append('#subobj  %d' % o.num)
        out.append(o.title)
        out.extend(o.text.split('\n'))
    return '\n'.join(out) + '\n'
