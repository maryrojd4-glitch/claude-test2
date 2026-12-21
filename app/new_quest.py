"""
new_quest.py -- builds one simple quest in a zone (a COPY of the game files).

What a quest consists of in Evil Islands (found by reading zone1 / texts.res / quests.qdb):
  * the visual script inside the zone's .mob (ID_VSS_SECTION: CHECK = conditions, TRIGER = actions, PATH = link);
    the quest state is the game variable  q.<zone>.<quest>  (1 = given, 2 = done) and  q.<zone>.<quest>.<N>  per objective;
    QuestComplete(0,"<quest>") pays the experience
  * the text entry  'quest <id>'  in texts.res (title, description, "#subobj  N" + objective title/description)
  * the pink spot on the map / minimap: block  "#quest <id>"  at the end of map.txt (global-map xyz + x y in the zone)
  * a row in quests.qdb (name, experience, zone number, comment, record number)
"""
import copy
import os
import re
import struct

import mob_parser
import mob_scene
import new_object
import safesave
from resfile import ResFile


class QuestError(Exception):
    pass


def _set_str(node, name, text):
    f = mob_parser.find_first(node.children, name)
    f.value = text
    f.payload = text.encode('cp1251')


def _set_byte(node, name, v):
    f = mob_parser.find_first(node.children, name)
    f.value = v
    f.payload = bytes([v])


def _set_dword(node, name, v):
    f = mob_parser.find_first(node.children, name)
    f.value = v
    f.payload = struct.pack('<I', v)


def _walk(fs):
    for x in fs:
        yield x
        if x.children:
            yield from _walk(x.children)


def add_script_chain(mob_path, out_path, chains, var_prefix=None):
    """УСТАРЕЛО: пишет в графовую секцию VSS (0x1E00), которую игра НЕ исполняет (подтверждено в игре 2026-12-20);
    рабочий путь - app/mob_script_text.py (текстовый чанк).
    chains = list of dicts: {'check': (title, [condition lines]), 'action': (title, [command lines])}.
    Every chain = a root CHECK linked (PATH) to a TRIGER. Returns the list of new ids."""
    fields, _ = mob_parser.parse_mob_file(mob_path)
    sec = [x for x in _walk(fields) if x.name == 'ID_VSS_SECTION']
    if not sec:
        raise QuestError('в .mob нет визуального скрипта (ID_VSS_SECTION)')
    sec = sec[0]
    checks = [x for x in sec.children if x.name == 'ID_VSS_CHECK']
    trigs = [x for x in sec.children if x.name == 'ID_VSS_TRIGER']
    paths = [x for x in sec.children if x.name == 'ID_VSS_PATH']
    if not (checks and trigs and paths):
        raise QuestError('в скрипте нет образцов узлов')
    ids = [c.value for x in sec.children for c in (x.children or []) if c.name == 'ID_VSS_ID']
    nid = max(ids) + 1
    max_y = max(struct.unpack('<4i', c.payload[:16])[3] for x in sec.children for c in (x.children or [])
                if c.name == 'ID_VSS_RECT')
    y = max_y + 60
    new_ids = []
    for ch in chains:
        # one chain = check -> action [-> check -> action ...] linked by PATHs ('more' = further (check, action) pairs);
        # only the first check is a START node, like the original quest chains (see zone1: 197 -> 199 -> 201 -> 203 -> 209 -> 210)
        steps = [(ch['check'], ch['action'])] + list(ch.get('more', []))
        first_ids = None
        prev = None
        x = 100
        for k, ((ct, cl), (at, al)) in enumerate(steps):
            ck = copy.deepcopy(checks[0])
            tr = copy.deepcopy(trigs[0])
            _set_dword(ck, 'ID_VSS_ID', nid)
            _set_str(ck, 'ID_VSS_TITLE', ct)
            _set_str(ck, 'ID_VSS_COMMANDS', '\r\n'.join(cl))
            _set_byte(ck, 'ID_VSS_ISSTART', 1 if (k == 0 and ch.get('start', True)) else 0)
            mob_parser.find_first(ck.children, 'ID_VSS_RECT').payload = struct.pack('<4i', x, x + 120, y, y + 60)
            _set_dword(tr, 'ID_VSS_ID', nid + 1)
            _set_str(tr, 'ID_VSS_TITLE', at)
            _set_str(tr, 'ID_VSS_COMMANDS', '\r\n'.join(al))
            _set_str(tr, 'ID_VSS_GROUP', 'none')
            _set_byte(tr, 'ID_VSS_ISSTART', 0)
            _set_byte(tr, 'ID_VSS_IS_USE_GROUP', 0)
            mob_parser.find_first(tr.children, 'ID_VSS_RECT').payload = struct.pack('<4i', x + 200, x + 320, y, y + 60)
            sec.children += [ck, tr]
            pairs = [(nid, nid + 1)] + ([(prev, nid)] if prev is not None else [])
            pid = nid + 2
            for src, dst in pairs:
                pa = copy.deepcopy(paths[0])
                _set_dword(pa, 'ID_VSS_ID', pid)
                _set_dword(pa, 'ID_VSS_SRC_ID', src)
                _set_dword(pa, 'ID_VSS_DST_ID', dst)
                sec.children.append(pa)
                pid += 1
            if first_ids is None:
                first_ids = (nid, nid + 1, nid + 2)
            prev = nid + 1
            nid = pid
            x += 450
        new_ids.append(first_ids)
        y += 100
    data = mob_parser.write_chunks(fields)
    if os.path.abspath(out_path) == os.path.abspath(mob_path):
        safesave.backup_once(out_path)
    with open(out_path + '.tmp', 'wb') as f:
        f.write(data)
    os.replace(out_path + '.tmp', out_path)
    return new_ids


def quest_text(title, description, objectives):
    """objectives = [(title, description), ...] -> the text of the 'quest <id>' entry."""
    parts = [title, description]
    for i, (t, d) in enumerate(objectives, 1):
        parts += ['#subobj  %d' % i, t, d]
    return '\r\n'.join(parts) + '\r\n'


def map_block(qid, globe_xyz, zone_xy):
    return '#quest %s\r\n%s\r\n%s\r\n' % (qid, ' '.join('%g' % v for v in globe_xyz), '%g %g' % tuple(zone_xy))


def add_quest_row(database_res, out_path, qid, exp, zone_number, comment, clone_from='q0g', insert_after=None):
    import eidb_schema
    res = ResFile(str(database_res))
    with res.open('quests.qdb') as f:
        raw = f.read()
    res.close()
    t = eidb_schema.TypedDb('quests.qdb', raw)
    blk = t.file.block(1)
    src = None
    recs = []
    for i in range(len(blk.rows)):
        n = t.get(1, i, 0)
        if n == qid:
            raise QuestError('в quests.qdb уже есть «%s»' % qid)
        if n == clone_from:
            src = i
        recs.append(t.get(1, i, 6))
    if src is None:
        raise QuestError('в quests.qdb нет образца «%s»' % clone_from)
    new_row = copy.deepcopy(blk.rows[src])
    if insert_after is None:
        blk.rows.append(new_row)
        n = len(blk.rows) - 1
    else:      # в «свою» группу между строками 'dummy' (одна группа = одна зона), а не в конец таблицы
        pos = [i for i in range(len(blk.rows)) if t.get(1, i, 0) == insert_after]
        if not pos:
            raise QuestError('в quests.qdb нет «%s»' % insert_after)
        n = pos[0] + 1
        blk.rows.insert(n, new_row)
    t.set(1, n, 0, qid)
    t.set(1, n, 1, float(exp))
    t.set(1, n, 3, int(zone_number))
    t.set(1, n, 4, comment)
    t.set(1, n, 6, max(recs) + 1)
    new_object._rewrite_res(database_res, out_path, {'quests.qdb': t.to_bytes()})
    return n


def add_texts(texts_res, out_path, qid, text, block):
    res = ResFile(str(texts_res))
    with res.open('map.txt') as f:
        mp = f.read().decode('cp1251')
    res.close()
    if re.search(r'^#quest\s+%s\s*$' % re.escape(qid), mp, re.M):
        raise QuestError('в map.txt уже есть квест «%s»' % qid)
    if not mp.endswith('\n'):
        mp += '\r\n'
    mp += '\r\n' + block
    new_object._rewrite_res(texts_res, out_path, {
        'quest ' + qid: text.encode('cp1251'),
        'map.txt': mp.encode('cp1251')})


def simple_chains(qid, zone, spot, radius=2.5, delay=60):
    """The two script chains of the simplest quest: give it a moment after the zone starts, complete it in a circle."""
    var = 'q.%s.%s' % (zone, qid)
    flag = 'QS_%s' % qid
    return [
        {'start': True, 'check': ('%s start' % qid, ['Not(IsEqual(GSGetVar(0,"%s"),1))' % flag]),
         'action': ('%s give' % qid, ['GSSetVar(0,"%s",1)' % flag, 'Sleep(%d)' % delay,
                                      'GSSetVarMax(0,"%s",1)' % var, 'GSSetVarMax(0,"%s.1",1)' % var])},
        {'start': True, 'check': ('%s in place' % qid, ['IsEqual(GSGetVar(0,"%s"),1)' % var,
                                         'IsLess(DistanceUnitPoint(GetUnitOfPlayer(0,0),%g,%g),%g)'
                                         % (spot[0], spot[1], radius)]),
         'action': ('%s done' % qid, ['GSSetVarMax(0,"%s.1",2)' % var, 'GSSetVarMax(0,"%s",2)' % var,
                                      'QuestComplete(0,"%s")' % qid])},
    ]


def script_has_quest(mob_path, qid):
    fields, _ = mob_parser.parse_mob_file(mob_path)
    key = ('%s start' % qid)
    for x in _walk(fields):
        if x.name == 'ID_VSS_TITLE' and x.value == key:
            return True
    return False


def zone_name_for(texts_res, mob_stem):
    """Zone name in map.txt (e.g. 'gz1g') whose '#res' line mentions the mob's file stem (e.g. 'zone1')."""
    res = ResFile(str(texts_res))
    try:
        with res.open('map.txt') as f:
            text = f.read().decode('cp1251', 'replace')
    finally:
        res.close()
    zone = None
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if ln.startswith('#zone '):
            zone = ln.split()[1]
        elif ln.startswith('#res') and zone:
            for nxt in lines[i + 1:i + 4]:
                if nxt.split()[:1] == [mob_stem] or (len(nxt.split()) > 1 and nxt.split()[1] == mob_stem):
                    return zone
    return None
