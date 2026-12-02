"""
Line-preserving editor for the zone script (string 4 of an .mq):

  ## <zone title>
  #zone <quest> <biome> game
  #res / <mob> <mob>-LMP
  #maps / <nx> <ny> / <minimap names>
  [#weather / <type>]  [#sky / <type>]
  (blank)
  ## <exit title>
  #exit <n> / <target zone> 1
  #deploy / x1 y1 x2 y2        [#remove / x1 y1 x2 y2]
  #view / <distance>

Only the lines you set are rewritten; everything else (spacing quirks included) stays
as it was, so a script loaded and saved unchanged is identical (checked on all 28 files).
Shape verified on the game's 28 scripts: a zone part (title line optional) and one exit section; biomes gipat /
ingos / suslanger; weather snow / tornado (optional, always paired with sky normal);
#remove is optional; the text has no trailing newline.
"""
BIOMES = ('gipat', 'ingos', 'suslanger')
WEATHERS = ('snow', 'tornado')
SKIES = ('normal',)


class ZoneScript:
    def __init__(self, text):
        self.lines = text.split('\n')

    def text(self):
        return '\n'.join(self.lines)

    # -- helpers
    def _find(self, key, start=0):
        for i in range(start, len(self.lines)):
            if self.lines[i].split(' ')[0] == key:
                return i
        return -1

    def _second_section(self):
        e = self._find('#exit')
        while e > 0 and self.lines[e].split(' ')[0] != '##':
            e -= 1
        if e <= 0:
            raise ValueError('в скрипте зоны нет секции выхода')
        return e

    def has(self, key, exit_section=False):
        return self._find(key, self._second_section() if exit_section else 0) >= 0

    def _data(self, key, exit_section=False):
        i = self._find(key, self._second_section() if exit_section else 0)
        if i < 0 or i + 1 >= len(self.lines):
            return None
        return self.lines[i + 1]

    def _set_data(self, key, value, exit_section=False):
        i = self._find(key, self._second_section() if exit_section else 0)
        if i < 0:
            raise ValueError('нет строки %s' % key)
        self.lines[i + 1] = value

    # -- zone section
    @property
    def title(self):
        """None when the script has no title line (5 of the game's 28 scripts start at #zone)."""
        return self.lines[0][3:] if self.lines[0].startswith('##') else None

    def set_title(self, v):
        has = self.lines[0].startswith('##')
        if not v:
            if has:
                del self.lines[0]
        elif has:
            self.lines[0] = '## ' + v
        else:
            self.lines.insert(0, '## ' + v)

    def zone_line(self):
        i = self._find('#zone')
        p = self.lines[i].split()
        return p[1], p[2], ' '.join(p[3:])

    def set_zone(self, quest, biome, mode='game'):
        self.lines[self._find('#zone')] = '#zone %s %s %s' % (quest, biome, mode)

    def res(self):
        return self._data('#res')

    def set_res(self, zone):
        self._set_data('#res', '%s %s-LMP' % (zone, zone))

    def maps(self):
        return tuple(int(x) for x in self._data('#maps').split())

    def set_maps(self, nx, ny):
        old = self._data('#maps')
        self._set_data('#maps', '%d %d' % (nx, ny) + (' ' if old.endswith(' ') else ''))

    def pictures(self):
        return self.lines[self._find('#maps') + 2]

    def set_pictures(self, v):
        self.lines[self._find('#maps') + 2] = v

    def weather(self):
        return self._data('#weather'), self._data('#sky')

    def set_weather(self, weather, sky='normal'):
        """weather None/'' removes both weather and sky lines."""
        i = self._find('#weather')
        if i >= 0:
            del self.lines[i:i + 4]               # #weather x #sky y
        if weather:
            at = self._find('#maps') + 3
            self.lines[at:at] = ['#weather', weather, '#sky', sky]

    # -- exit section
    @property
    def exit_title(self):
        return self.lines[self._second_section()][3:]

    def set_exit_title(self, v):
        self.lines[self._second_section()] = '## ' + v

    def exit(self):
        i = self._find('#exit', self._second_section())
        return int(self.lines[i].split()[1]), self.lines[i + 1]

    def set_exit(self, n, target_line):
        i = self._find('#exit', self._second_section())
        self.lines[i] = '#exit %d' % n
        self.lines[i + 1] = target_line

    def rect(self, key):
        d = self._data(key, True)
        return tuple(int(x) for x in d.split()) if d else None

    def set_rect(self, key, rect):
        """rect None removes #remove (deploy must stay)."""
        i = self._find(key, self._second_section())
        if rect is None:
            if key == '#deploy':
                raise ValueError('область высадки обязательна')
            if i >= 0:
                del self.lines[i:i + 2]
            return
        s = ' '.join('%d' % v for v in rect)
        if i >= 0:
            old = self.lines[i + 1]
            self.lines[i + 1] = s + (' ' if old.endswith(' ') else '')
        else:
            at = self._find('#view', self._second_section())
            self.lines[at:at] = [key, s]

    def view(self):
        return float(self._data('#view', True))

    def set_view(self, v):
        self._set_data('#view', ('%g' % v), True)
