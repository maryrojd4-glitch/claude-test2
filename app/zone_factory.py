"""
Creates a NEW zone (blank landscape + empty object files + optional quest
script) from an existing zone used as a template.

What is made, for new zone name N:
  Maps/N.mpr        flat landscape of n_x * n_y sectors (template's materials,
                    tile types and ground-texture set; inner zone name = N)
                    (the AI path graph is built from the new landscape: the
                    game refuses a map without it, "Can't load AIGraph")
  Maps/N.mob        the template's zone-wide settings (world set: time of day,
                    light, wind; diplomacy; id ranges), with every object /
                    unit / light / sound removed, the script section reduced to
                    the minimal form used by 10 of the game's own files
  Maps/N-lmp.mob    identical copy (the game's LMP-database variant; nothing in
                    it depends on the database while it holds no units)
  Res/textures.res  gets N000.mmp ... copied from the template's ground textures
                    (appended to the file; every old entry stays byte-identical)
  Maps/<q>.mq/.mob  (optional) a quest script created from a template quest
"""
import os
import re
import shutil

import mob_parser
import mob_scene
import mpr_parser
import mpr_writer
import mq_file
import safesave
import terrain_edit
from resfile import ResFile

NAME_RE = re.compile(r'^[a-z][a-z0-9]{1,15}$')
OBJECT_CHUNKS = ('ID_OBJECT', 'ID_UNIT', 'ID_LEVER', 'ID_TORCH', 'ID_LIGHT', 'ID_SOUND',
                 'ID_PARTICL', 'ID_MAGIC_TRAP')
VSS_KEEP = ('ID_VSS_CUSTOM_SRIPT', 'ID_VSS_BS_CHECK', 'ID_VSS_BS_COMMANDS')


class ZoneError(Exception):
    pass


def _empty_mob_bytes(template_mob_path):
    with open(template_mob_path, 'rb') as f:
        fields = mob_parser.parse_chunks(f.read())
    fields = [f for f in fields if f.name != 'ID_AIGRAPH']
    sec = mob_scene._find_objsection(fields)
    if sec is None:
        raise ZoneError('в шаблоне нет секции объектов')
    sec.children = []
    vss = mob_parser.find_first(fields, 'ID_VSS_SECTION')
    if vss is not None:
        vss.children = [c for c in vss.children if c.name in VSS_KEEP]
        for c in vss.children:
            if c.name in ('ID_VSS_BS_CHECK', 'ID_VSS_BS_COMMANDS'):
                c.payload = b'\0\0\0\0'
                c.value = mob_parser._decode_payload(c.kind, c.payload, c.name)
    return mob_parser.write_chunks(fields)


def zone_script(title, quest_id, biome, new_name, n_x, n_y, pictures, exit_title, exit_zone, extra=''):
    """The quest's zone script (string 4 of an .mq), in the layout of the
    game's own scripts. Deploy/remove rectangles are put in the middle of the map."""
    cx, cy = n_x * 16, n_y * 16
    return ('## {t}\n#zone {q} {b} game\n#res\n{n} {n}-LMP\n#maps\n{x} {y}\n{p}\n{e}\n\n'
            '## {et}\n#exit 1\n{ez} 1\n#deploy\n{d}\n#remove\n{r}\n#view\n{v}').format(
        t=title, q=quest_id, b=biome, n=new_name, x=n_x, y=n_y, p=pictures,
        e=extra.strip('\n'), et=exit_title, ez=exit_zone,
        d='%d %d %d %d' % (cx - 4, cy - 3, cx + 5, cy + 2),
        r='%d %d %d %d' % (cx - 4, cy + 2, cx + 5, cy + 16), v='200.0').replace('\n\n\n', '\n\n')


def create_zone(maps_dir, template, new_name, n_x, n_y, level=None, textures_res=None,
                quest_template=None, quest_id=None, title=None, exit_zone='bz1mpg'):
    """Returns the list of paths written. On any failure everything written so
    far is removed again (textures.res is only touched last, and the
    original is kept as textures.res.bak)."""
    if not NAME_RE.match(new_name):
        raise ZoneError('имя зоны: латиница в нижнем регистре и цифры, 2–16 знаков, начинается с буквы')
    tpl_mpr = os.path.join(maps_dir, template + '.mpr')
    tpl_mob = os.path.join(maps_dir, template + '.mob')
    for p in (tpl_mpr, tpl_mob):
        if not os.path.isfile(p):
            raise ZoneError('нет файла шаблона: %s' % p)
    targets = {'mpr': os.path.join(maps_dir, new_name + '.mpr'),
               'mob': os.path.join(maps_dir, new_name + '.mob'),
               'lmp': os.path.join(maps_dir, new_name + '-lmp.mob')}
    if quest_template:
        if not quest_id or not NAME_RE.match(quest_id):
            raise ZoneError('имя квеста: латиница в нижнем регистре и цифры, например z30q1')
        targets['mq'] = os.path.join(maps_dir, quest_id + '.mq')
        targets['qmob'] = os.path.join(maps_dir, quest_id + '.mob')
    for p in targets.values():
        if os.path.exists(p):
            raise ZoneError('уже существует: %s' % p)
    if textures_res and not os.path.isfile(textures_res):
        raise ZoneError('нет файла текстур: %s' % textures_res)

    written = []
    try:
        tpl = mpr_parser.parse(tpl_mpr)
        mpr = terrain_edit.new_blank(tpl, n_x, n_y, level)
        mpr.zone_name = new_name
        mpr_writer.write(mpr, targets['mpr'])
        written.append(targets['mpr'])

        data = _empty_mob_bytes(tpl_mob)
        for k in ('mob', 'lmp'):
            safesave.atomic_write(targets[k], data)
            written.append(targets[k])

        if quest_template:
            q = mq_file.MqFile.open(os.path.join(maps_dir, quest_template + '.mq'))
            old = q.get_text(4)
            lines = old.split('\n')
            biome = lines[1].split()[2] if len(lines) > 1 and len(lines[1].split()) > 2 else 'gipat'
            pics = lines[lines.index('#maps') + 2] if '#maps' in lines else ''
            q.set_text(4, zone_script(title or new_name, quest_id, biome, new_name, n_x, n_y, pics,
                                      'Выход', exit_zone))
            safesave.atomic_write(targets['mq'], q.to_bytes())
            written.append(targets['mq'])
            qmob_tpl = os.path.join(maps_dir, quest_template + '.mob')
            if os.path.isfile(qmob_tpl):
                safesave.atomic_write(targets['qmob'], _empty_mob_bytes(qmob_tpl))
                written.append(targets['qmob'])

        game = os.path.dirname(os.path.abspath(maps_dir))
        if all(os.path.isfile(os.path.join(game, 'Res', n)) for n in ('figures.res', 'aiinfo.res')):
            import ai_graph_export          # numpy нужен только здесь
            ai_graph_export.install_new_graph(game, new_name, tpl_mob, [targets['mob'], targets['lmp']], n_x, n_y)
        if textures_res:
            add_textures(textures_res, template, new_name, tpl.n_texture)
    except Exception:
        for p in written:
            try:
                os.remove(p)
            except OSError:
                pass
        raise
    return written


def add_textures(textures_res, template, new_name, n_texture):
    """Appends <new>000.mmp .. copies of <template>000.mmp .. to textures.res.
    Keeps textures.res.bak (first time only)."""
    safesave.backup_once(textures_res)
    with ResFile(textures_res, 'a') as res:
        have = {n.lower() for n in res.get_filename_list()}
        for i in range(n_texture):
            dst = '%s%03d.mmp' % (new_name, i)
            if dst.lower() in have:
                continue
            with res.open('%s%03d.mmp' % (template, i)) as f:
                data = f.read()
            with res.open(dst, 'w') as f:
                f.write(data)
