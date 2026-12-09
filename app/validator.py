"""
Consistency checks for a mod. Every check here was run against the game's own
unmodified files first and must report ZERO problems there (99 .mob, 28 .mq,
both databases) -- checks that could not meet that bar (quest-name and
dialogue-speaker cross references, whose real rules are not understood) are
deliberately NOT included, so a reported problem is a real one.

Checks:
  mob   unit prototype exists in a database (units.udb: monsters / NPC)
        duplicate object IDs (ID_NID)
        3D model of an object/unit can be built from figures.res
        texture names exist in textures.res / redress.res / menus.res
  mq    file parses with the verified structure
"""
import collections
import os

import mob_parser
import mob_scene
import mq_file
from resfile import ResFile

ERROR, WARN = 'error', 'warning'


class Issue:
    def __init__(self, severity, where, message):
        self.severity, self.where, self.message = severity, where, message

    def __repr__(self):
        return '[%s] %s: %s' % (self.severity, self.where, self.message)


def unit_names_from_db(archive):
    """Monster + NPC prototype names of a db_store.DbArchive."""
    u = archive.dbs.get('units.udb')
    names = set()
    if u is not None:
        for bid in (3, 4):
            blk = u.block(bid)
            if blk is not None:
                names |= {u.get(bid, i, 0) for i in range(len(blk.rows))}
    return names


def texture_names(res_dir):
    out = set()
    for fn in ('textures.res', 'redress.res', 'menus.res'):
        p = os.path.join(res_dir, fn)
        if os.path.isfile(p):
            with ResFile(p) as r:
                out |= {n.lower().rsplit('.', 1)[0] for n in r.get_filename_list()}
    return out


def validate_mob_doc(doc, res_dir=None, unit_names=None, label=None, check_models=True):
    """doc: mob_scene.MobDocument (may contain unsaved edits)."""
    label = label or os.path.basename(doc.path)
    issues = []

    # duplicate IDs
    c = collections.Counter(o.nid for o in doc.objects if o.nid is not None)
    for nid, n in sorted(c.items()):
        if n > 1:
            issues.append(Issue(ERROR, label, 'ID %s используется %d раза (ID должны быть уникальны)' % (nid, n)))

    # unit prototypes
    if unit_names:
        seen = set()
        for o in doc.objects:
            if o.kind != 'unit' or o.field is None:
                continue
            pr = mob_parser.find_first(o.field.children, 'ID_UNIT_PROTOTYPE')
            if pr is not None and pr.value not in unit_names and pr.value not in seen:
                seen.add(pr.value)
                issues.append(Issue(ERROR, label, 'Юнит «%s» (ID %s): прототип «%s» не найден в базе данных'
                                    % (o.name or o.template, o.nid, pr.value)))

    # textures
    if res_dir:
        tex = texture_names(res_dir)
        if tex:
            seen = set()
            for o in doc.objects:
                for t in (o.primary_texture, o.secondary_texture):
                    if t and t.lower() not in tex and (o.template, t) not in seen:
                        seen.add((o.template, t))
                        issues.append(Issue(ERROR, label, 'Объект «%s»: текстура «%s» не найдена в textures/redress/menus.res'
                                            % (o.name or o.template, t)))

    # models
    if res_dir and check_models:
        fp = os.path.join(res_dir, 'figures.res')
        if os.path.isfile(fp):
            seen = set()
            with ResFile(fp) as res:
                for o in doc.objects:
                    if o.kind in mob_scene.MARKER_KINDS:
                        continue                      # points/areas have no model
                    key = (o.template, tuple(o.body_parts))
                    if key in seen:
                        continue
                    seen.add(key)
                    if mob_scene.resolve_model_parts(o.template, res, body_parts=o.body_parts) is None:
                        # a dangling model reference exists in the ORIGINAL game too
                        # (zonemainmenunew.mob -> 'unmoco2'), so it is a warning
                        issues.append(Issue(WARN, label, 'Объект «%s»: модель «%s» не найдена в figures.res '
                                            '(объект не будет виден; в оригинале игры так бывает)'
                                            % (o.name or o.template, o.template)))
    return issues


def validate_mq_file(path):
    label = os.path.basename(path)
    try:
        m = mq_file.MqFile.open(path)
        m.to_bytes()
    except Exception as ex:
        return [Issue(ERROR, label, 'файл квеста не разобран: %s' % ex)]
    return []


def _walk(fields):
    for f in fields:
        yield f
        if f.children:
            yield from _walk(f.children)


def validate_extra(mob_path, mpr_path=None, label=None):
    """Проверки зоны, которые найденные на практике ошибки модов делают заметными (на 99 оригинальных .mob
    все дают ноль замечаний):
      * объект стоит за пределами карты;
      * размер AI-графа не равен 8 x число секторов карты;
      * визуальный скрипт: ссылка (PATH) на несуществующий узел.
    Правило «корневая проверка без отметки стартовая» сюда НЕ включено: в оригинале таких узлов сотни (их, видимо,
    запускают группы), так что это не доказанная ошибка."""
    import struct
    import ai_graph
    import mpr_parser
    label = label or os.path.basename(mob_path)
    issues = []
    with open(mob_path, 'rb') as fh:
        fields = mob_parser.parse_chunks(fh.read())
    mpr_path = mpr_path or os.path.splitext(mob_path)[0] + '.mpr'
    mpr = None
    if os.path.isfile(mpr_path):
        try:
            mpr = mpr_parser.parse(mpr_path)
        except Exception as ex:
            issues.append(Issue(WARN, label, 'карта .mpr не прочитана: %s' % ex))
    if mpr is not None:
        ww, hh = mpr.world_w, mpr.world_h
        doc = mob_scene.load_mob_document(mob_path)
        for o in (doc.objects if doc else []):
            if o.x is None or o.y is None:
                continue
            if not (-1.0 <= o.x <= ww + 1.0 and -1.0 <= o.y <= hh + 1.0):
                issues.append(Issue(ERROR, label, 'Объект «%s» (ID %s) стоит за пределами карты: (%.1f, %.1f), '
                                    'размер карты %g x %g' % (o.name or o.template, o.nid, o.x, o.y, ww, hh)))
        ai = [f for f in fields if f.name == 'ID_AIGRAPH']
        if ai and ai[0].payload:
            w, h = struct.unpack_from('<II', ai[0].payload, 0)
            if (w, h) != (8 * mpr.n_x_sector, 8 * mpr.n_y_sector):
                issues.append(Issue(ERROR, label, 'AI-граф %d x %d не подходит карте (нужно %d x %d)'
                                    % (w, h, 8 * mpr.n_x_sector, 8 * mpr.n_y_sector)))
    sec = [f for f in _walk(fields) if f.name == 'ID_VSS_SECTION']
    if sec:
        nodes, paths = {}, []
        for x in sec[0].children or []:
            d = {c.name: c.value for c in (x.children or [])}
            if x.name in ('ID_VSS_CHECK', 'ID_VSS_TRIGER'):
                nodes[d.get('ID_VSS_ID')] = (x.name, d)
            elif x.name == 'ID_VSS_PATH':
                paths.append((d.get('ID_VSS_SRC_ID'), d.get('ID_VSS_DST_ID')))
        for s, d in paths:
            for end in (s, d):
                if end not in nodes:
                    issues.append(Issue(ERROR, label, 'Скрипт: связь ведёт в несуществующий узел %s' % end))
    return issues


def validate_scripts(mob_path, label=None, catalog=None):
    """Команды визуальных скриптов против каталога команд (см. script_catalog): неизвестное имя и неверное число
    аргументов у штатной команды -- предупреждения (на 99 оригинальных .mob: одно замечание про GSSetVar с двумя
    аргументами в zone14 -- видимо, ошибка самого оригинала). Без каталога проверка пропускается."""
    import difflib
    import re
    import script_catalog
    cat = catalog or script_catalog.load()
    if cat is None:
        return []
    label = label or os.path.basename(mob_path)
    with open(mob_path, 'rb') as fh:
        fields = mob_parser.parse_chunks(fh.read())
    texts = [f.value for f in _walk(fields) if f.name == 'ID_VSS_COMMANDS' and isinstance(f.value, str)]
    texts += [f.value for f in _walk(fields) if f.name == 'ID_VSS_TITLE' and isinstance(f.value, str)]
    declared = {m.group(1).lower() for t in texts for m in re.finditer(r'(?:Script|DeclareScript)\s+([A-Za-z_]\w*)', t)}
    declared |= {t.strip().lower() for t in texts}
    seen, issues = set(), []
    for t in texts:
        for name, n in script_catalog.calls(t):
            low = name.lower()
            c = cat.native.get(low)
            if c is None:
                if not cat.known(name) and low not in declared and low not in ('if', 'for', 'then') and ('u', low) not in seen:
                    seen.add(('u', low))
                    near = difflib.get_close_matches(low, list(cat.native) + list(cat.addon), 1, 0.82)
                    if near:      # только похожие на настоящую команду: имена скриптов из других файлов -- не ошибка
                        issues.append(Issue(WARN, label, 'Скрипт: неизвестная команда «%s», возможно опечатка в «%s»'
                                            % (name, (cat.native.get(near[0]) or cat.addon[near[0]])['name'])))
            elif n != len(c['parameters']) and ('a', low, n) not in seen:
                seen.add(('a', low, n))
                issues.append(Issue(WARN, label, 'Скрипт: %s вызвана с %d аргументами, по каталогу нужно %d (%s)'
                                    % (name, n, len(c['parameters']), c['signature'])))
    return issues
