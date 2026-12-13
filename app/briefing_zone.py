"""Clone of a "briefing zone" (the game's 'brief' type location: base camps / villages such as bz10k, where the
briefing dialogues and the hub life happen).

A briefing zone is made of:
  Maps/<n>.mpr             landscape (inner zone name = n, it selects the ground textures <n>000..)
  Maps/<n>.mob             objects, NPCs, lights, script (+ Maps/<n>-lmp.mob for the LMP database, where it exists)
  Camera/<n>.cam           the briefing camera path (map.txt: #camera <n>)
  Res/textures.res         <n>000.mmp ... ground textures
  Res/texts.res            map.txt block "#zone <n> <allod> brief" (+ entry "zone <n>" = the place's display name)
  Res/textslmp.res         map-lmp.txt, same block, when the original has one

clone_briefing_zone() copies all of it under a new name. The exits (#exit blocks: links to the edge zones of the
global map) are NOT copied: they point to the original's neighbours, so the clone is not reachable from the world
map until you connect it (that is the next step).  Works on a COPY of the game folder (game_dir -> out_dir)."""
import os
import re
import shutil

import mpr_parser
import mpr_writer
import new_object
import safesave
from resfile import ResFile

NAME_RE = re.compile(r'^[a-z][a-z0-9]{1,15}$')


class BriefingError(Exception):
    pass


def split_zone_block(text, zone):
    """-> (start, end, block_lines) of the '#zone <zone> ...' block in map.txt text (lines kept with endings)."""
    lines = text.splitlines(keepends=True)
    start = None
    for i, ln in enumerate(lines):
        p = ln.split()
        if len(p) >= 2 and p[0] == '#zone' and p[1].lower() == zone.lower():
            start = i
            break
    if start is None:
        return None
    zline = start
    if start > 0 and lines[start - 1].startswith('##') and not lines[start - 1].startswith('####'):
        start -= 1                                   # the "## title" comment above the #zone line
    end = len(lines)
    for j in range(zline + 1, len(lines)):
        p = lines[j].split()
        if lines[j].startswith('####') or (p and p[0] == '#zone'):
            end = j
            break
    return start, end, lines[start:end]


def res_names(block_lines, src):
    """(mpr_name, mob_name) from the '#res' line of a zone block (usually both == zone; the base camp bz1g has
    'basegipat basecam')."""
    for k, ln in enumerate(block_lines):
        if ln.strip() == '#res':
            for nxt in block_lines[k + 1:]:
                w = nxt.split()
                if w and not nxt.startswith('#'):
                    return w[0], (w[1] if len(w) > 1 else w[0])
    return src, src


def clone_block(block_lines, src, new, title=None):
    """The zone block renamed, without its #exit parts."""
    eol = '\r\n' if block_lines and block_lines[0].endswith('\r\n') else '\n'
    out = []
    for k, ln in enumerate(block_lines):
        if ln.startswith('#exit'):
            while out and out[-1].startswith('##') and not out[-1].startswith('####'):
                out.pop()                             # the "## To ..." comment of that exit
            break
        out.append(ln)
    names = {src.lower(), *[n.lower() for n in res_names(block_lines, src)]}
    res = []
    section = None
    for ln in out:
        s = ln.strip()
        if s.startswith('#') and not s.startswith('##'):
            section = s.split()[0]
            parts = s.split()
            if section == '#zone':
                parts[1] = new
                ln = ' '.join(parts) + eol
        elif s and not s.startswith('##') and section in ('#res', '#camera'):
            ln = ' '.join(new if w.lower() in names else w for w in s.split()) + eol
        res.append(ln)
    while res and not res[-1].strip():
        res.pop()
    if title:
        res = ['## %s%s' % (title, eol)] + [l for l in res if not (l is res[0] and l.startswith('##'))]
    return res, eol


def _insert_block(text, zone_src, new, title):
    found = split_zone_block(text, zone_src)
    if found is None:
        return None
    start, end, block = found
    new_lines, eol = clone_block(block, zone_src, new, title)
    lines = text.splitlines(keepends=True)
    ins = [eol] + new_lines + [eol]
    return ''.join(lines[:end] + ins + lines[end:])


def _text_of(res_path, name):
    r = ResFile(str(res_path))
    try:
        low = {n.lower(): n for n in r.get_filename_list()}
        if name.lower() not in low:
            return None
        with r.open(low[name.lower()]) as f:
            return f.read().decode('cp1251')
    finally:
        r.close()


EMPTY_SCRIPT_SAMPLE = 'bz7g-lmp.mob'     # a game mob without any script blocks: its (short) script is the "empty" one


def _walk_parent(fields, parent=None):
    for x in fields:
        yield parent, x
        if x.children:
            yield from _walk_parent(x.children, x)


def clear_scripts(mob_path, sample_path):
    """Replaces the zone script in mob_path (visual blocks AND the compiled/encrypted text script) by the empty
    script of the game's own script-less mob `sample_path`. Returns True when something was replaced."""
    import copy
    import mob_parser
    smp, _ = mob_parser.parse_mob_file(sample_path)
    ss = next((x for _, x in _walk_parent(smp) if x.name in ('ID_SS_TEXT', 'ID_SS_TEXT_OLD')), None)
    sec = next((x for _, x in _walk_parent(smp) if x.name == 'ID_VSS_SECTION'), None)
    if ss is None or sec is None:
        raise BriefingError('в образце «%s» нет скрипта' % os.path.basename(sample_path))
    fields, _ = mob_parser.parse_mob_file(mob_path)
    changed = False
    for par, x in list(_walk_parent(fields)):
        lst = par.children if par is not None else fields
        if x.name in ('ID_SS_TEXT', 'ID_SS_TEXT_OLD'):
            lst[lst.index(x)] = copy.deepcopy(ss); changed = True
        elif x.name == 'ID_VSS_SECTION':
            lst[lst.index(x)] = copy.deepcopy(sec); changed = True
    if changed:
        with open(mob_path + '.tmp', 'wb') as f:
            f.write(mob_parser.write_chunks(fields))
        os.replace(mob_path + '.tmp', mob_path)
    return changed


def clone_briefing_zone(game_dir, out_dir, src, new, title=None, connect=None, clean_scripts=False):
    """Copies the briefing zone `src` of the game in game_dir into out_dir as `new`. Returns a list of what was done."""
    if not NAME_RE.match(new):
        raise BriefingError('имя зоны: латиница в нижнем регистре и цифры, 2–16 знаков, начинается с буквы')
    maps = os.path.join(game_dir, 'Maps')
    texts = os.path.join(game_dir, 'Res', 'texts.res')
    if os.path.isfile(os.path.join(out_dir, 'Res', 'texts.res')):
        texts = os.path.join(out_dir, 'Res', 'texts.res')       # already changed copy: build on it
    map_txt = _text_of(texts, 'map.txt')
    if map_txt is None or split_zone_block(map_txt, src) is None:
        raise BriefingError('в map.txt нет блока «#zone %s»' % src)
    if split_zone_block(map_txt, new) is not None:
        raise BriefingError('в map.txt уже есть зона «%s»' % new)
    mpr_src, mob_src = res_names(split_zone_block(map_txt, src)[2], src)
    if not os.path.isfile(os.path.join(maps, mpr_src + '.mpr')) or not os.path.isfile(os.path.join(maps, mob_src + '.mob')):
        raise BriefingError('нет %s.mpr / %s.mob в Maps' % (mpr_src, mob_src))
    done = []

    def dst(rel):
        p = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    # landscape (zone name inside = new -> ground textures new000...)
    mpr = mpr_parser.parse(os.path.join(maps, mpr_src + '.mpr'))
    n_tex = mpr.n_texture
    mpr.zone_name = new
    mpr_writer.write(mpr, dst('Maps/%s.mpr' % new))
    done.append('Maps/%s.mpr' % new)
    for suffix in ('.mob', '-lmp.mob'):
        p = os.path.join(maps, mob_src + suffix)
        if os.path.isfile(p):
            shutil.copy(p, dst('Maps/' + new + suffix))
            done.append('Maps/' + new + suffix)
            if clean_scripts:
                smp = os.path.join(maps, EMPTY_SCRIPT_SAMPLE)
                if not os.path.isfile(smp):
                    raise BriefingError('нет образца пустого скрипта Maps/%s' % EMPTY_SCRIPT_SAMPLE)
                if clear_scripts(dst('Maps/' + new + suffix), smp):
                    done.append('скрипт %s очищен (пустой, как в %s)' % (new + suffix, EMPTY_SCRIPT_SAMPLE))
    cam = os.path.join(game_dir, 'Camera', src + '.cam')
    if os.path.isfile(cam):
        shutil.copy(cam, dst('Camera/%s.cam' % new))
        done.append('Camera/%s.cam' % new)

    # resources: textures.res, texts.res (+ textslmp.res)
    tex_out = dst('Res/textures.res')
    if not os.path.isfile(tex_out):
        shutil.copy(os.path.join(game_dir, 'Res', 'textures.res'), tex_out)
    res = ResFile(tex_out, 'a')
    try:
        for i in range(n_tex):
            with res.open('%s%03d.mmp' % (mpr_src, i)) as f:
                data = f.read()
            with res.open('%s%03d.mmp' % (new, i), 'w') as f:
                f.write(data)
    finally:
        res.close()
    done.append('Res/textures.res (+%d текстур земли)' % n_tex)

    title = title or (new + ' (копия ' + src + ')')
    if os.path.abspath(texts) != os.path.abspath(dst('Res/texts.res')):
        shutil.copy(texts, dst('Res/texts.res'))
    new_text = _insert_block(map_txt, src, new, title)
    if connect:
        new_text = connect_to_world(new_text, map_txt, src, new, **connect)
    repl = {'map.txt': new_text.encode('cp1251')}
    repl['zone %s' % new] = title.encode('cp1251')
    new_object._rewrite_res(dst('Res/texts.res'), dst('Res/texts.res'), repl)
    done.append('Res/texts.res: map.txt + «zone %s»' % new)

    lmp = os.path.join(game_dir, 'Res', 'textslmp.res')
    if os.path.isfile(lmp):
        t2 = _text_of(lmp, 'map-lmp.txt')
        if t2 is not None and split_zone_block(t2, src) is not None:
            shutil.copy(lmp, dst('Res/textslmp.res'))
            nt = _insert_block(t2, src, new, title)
            new_object._rewrite_res(dst('Res/textslmp.res'), dst('Res/textslmp.res'),
                                    {'map-lmp.txt': nt.encode('cp1251')})
            done.append('Res/textslmp.res: map-lmp.txt')
    for b in __import__('glob').glob(os.path.join(out_dir, '*', '*.bak')):
        os.remove(b)
    return done


def _exits_of(block_lines):
    """The '#exit' part of a block (with its '## To ...' comment line), lines kept."""
    for k, ln in enumerate(block_lines):
        if ln.startswith('#exit'):
            while k > 0 and block_lines[k - 1].startswith('##') and not block_lines[k - 1].startswith('####'):
                k -= 1
            return block_lines[k:]
    return []


def connect_to_world(new_text, orig_text, src, new, outer='gz1g', outer_exit=3, deploy=None, remove=None,
                     edge=None, title='Briefing', edge_position=None, outer_title='To briefing zone'):
    """Wires the cloned briefing zone into the global map the way the game does for its own camps:
         outer game zone, exit <outer_exit>  ->  <new> 1
         <new>, exit 1                       ->  edge zone <edge> 1        (the original's exit geometry is kept)
         edge zone <edge>, exit 1            ->  <outer> <outer_exit>
    `deploy` = rectangle (x1 y1 x2 y2) where the hero appears when he comes back to <outer>;
    `remove` = rectangle which, when entered, takes the hero away (to the briefing zone)."""
    edge = edge or '%s_%s' % (outer, new)
    eol = '\r\n' if '\r\n' in new_text else '\n'
    ln = lambda *t: ' '.join(str(x) for x in t) + eol
    # 1. the new zone's own exits: the original's, with the edge zone renamed
    src_blk = split_zone_block(orig_text, src)[2]
    ex = []
    for l in _exits_of(src_blk):
        w = l.split()
        if len(w) == 2 and w[0].lower().startswith('gz') and w[0].lower().endswith('_' + src.lower()):
            l = ln(edge, w[1])
        ex.append(l)
    while ex and not ex[-1].strip():
        ex.pop()
    start, end, blk = split_zone_block(new_text, new)
    lines = new_text.splitlines(keepends=True)
    cut = end
    while cut > start and not lines[cut - 1].strip():
        cut -= 1
    lines = lines[:cut] + [eol] + ex + [eol] + lines[cut:]
    text = ''.join(lines)
    # 2. exit of the outer zone + the edge zone block after it
    o = split_zone_block(text, outer)
    if o is None:
        raise BriefingError('в map.txt нет зоны «%s»' % outer)
    ostart, oend, _ = o
    lines = text.splitlines(keepends=True)
    cut = oend
    while cut > ostart and not lines[cut - 1].strip():
        cut -= 1
    outer_exit_lines = [eol, ln('##', outer_title), ln('#exit', outer_exit), ln(new, 1)]
    if deploy:
        outer_exit_lines += [ln('#deploy'), ln(*deploy)]
    if remove:
        outer_exit_lines += [ln('#remove'), ln(*remove)]
    # остров (gipat / ingos / suslanger) берём у внешней зоны, а не «ingos» по умолчанию; точка пути на глобусе -
    # у оригинального ребра <outer>_<src>, если оно есть, иначе середина между внешней зоной и новой
    zl = [t.split() for t in split_zone_block(orig_text, outer)[2] if t.startswith('#zone')]
    island = zl[0][2] if zl and len(zl[0]) > 2 else 'gipat'
    if edge_position is None:
        edge_position = _position_of(orig_text, '%s_%s' % (outer, src)) or _position_of(orig_text, outer) or '0 0 0'
    edge_lines = [eol, eol, ln('##', 'WAY from', outer, 'to', new), ln('#zone', edge, island, 'edge'),
                  ln('#position'), ln(edge_position), eol, ln('## To', outer), ln('#exit 1'), ln(outer, outer_exit)]
    lines = lines[:cut] + outer_exit_lines + lines[cut:]
    text = ''.join(lines)
    # edge block after the outer block ends (its '####' separator)
    o = split_zone_block(text, outer)
    lines = text.splitlines(keepends=True)
    cut = o[1]
    lines = lines[:cut] + [ln('################################################')] + edge_lines[1:] + [eol] + lines[cut:]
    return ''.join(lines)


def _position_of(text, zone):
    found = split_zone_block(text, zone)
    if not found:
        return None
    lines = found[2]
    for k, l in enumerate(lines):
        if l.strip() == '#position' and k + 1 < len(lines) and lines[k + 1].strip():
            return lines[k + 1].strip()
    return None


def parse_exits(text, zone):
    """[(label, kind, x1, y1, x2, y2)] of the #deploy / #remove rectangles of one zone block (for drawing)."""
    found = split_zone_block(text, zone)
    out = []
    if not found:
        return out
    exit_no, kind = None, None
    for l in found[2]:
        w = l.split()
        if not w or l.startswith('##'):
            continue
        if w[0] == '#exit':
            exit_no = w[1] if len(w) > 1 else '?'
        elif w[0] in ('#deploy', '#remove'):
            kind = w[0][1:]
        elif kind and len(w) >= 4:
            try:
                out.append(('%s exit %s' % (zone, exit_no), kind, *[float(x) for x in w[:4]]))
            except ValueError:
                pass
            kind = None
    return out
