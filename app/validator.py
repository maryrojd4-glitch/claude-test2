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
