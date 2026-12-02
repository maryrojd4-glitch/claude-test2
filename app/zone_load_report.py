"""
Step 23: zone load report and object thinning.

The engine draws every part of every model separately, so a zone with ten
thousand grass/bush parts is slow on weak hardware no matter how small the
textures are. This module measures that cost per model template and can
remove an evenly spread share of chosen templates (e.g. grass) from the
loaded .mob document. Nothing is written here: the caller saves the .mob
with the normal save button (the .bak of the original is kept as usual).
"""
import mob_scene
import fig_parser
from resfile import ResFile

MARKER_COST_KINDS = ('light', 'sound', 'particle', 'trap')


def template_costs(templates_bodyparts, figures_res_path):
    """{(template, body_parts_tuple): (triangles, parts)} for the given keys."""
    out = {}
    res = ResFile(str(figures_res_path))
    try:
        for key in templates_bodyparts:
            template, bp = key
            n = parts = 0
            try:
                pr = mob_scene.resolve_model_parts(template, res, body_parts=list(bp))
            except Exception:
                pr = None
            for item in pr or []:
                fb, pn = item[0], item[1]
                try:
                    f = fig_parser.parse(fb, pn)
                    n += len(f.indices) // 3
                    parts += 1
                except Exception:
                    pass
            out[key] = (n, parts)
    finally:
        res.close()
    return out


def analyze(doc, figures_res_path):
    """Returns dict: rows (per template, heaviest first), totals, markers."""
    groups = {}
    markers = {}
    for o in doc.objects:
        if o.kind in mob_scene.MARKER_KINDS:
            markers[o.kind] = markers.get(o.kind, 0) + 1
            continue
        groups.setdefault(o.template, []).append(o)
    keys = {(o.template, tuple(o.body_parts)) for objs in groups.values() for o in objs}
    costs = template_costs(keys, figures_res_path) if figures_res_path else {}
    rows = []
    for t, objs in groups.items():
        tri = parts = 0
        for o in objs:
            c = costs.get((o.template, tuple(o.body_parts)), (0, 0))
            tri += c[0]
            parts += c[1]
        rows.append({'template': t, 'count': len(objs),
                     'tris': tri, 'parts': parts,
                     'parts_each': parts / len(objs), 'tris_each': tri / len(objs),
                     'kind': objs[0].kind})
    rows.sort(key=lambda r: (-r['parts'], -r['tris']))
    return {'rows': rows,
            'objects': sum(r['count'] for r in rows),
            'tris': sum(r['tris'] for r in rows),
            'parts': sum(r['parts'] for r in rows),
            'markers': markers}


def pick_to_remove(doc, templates, keep_percent):
    """Objects (kind 'object' only; units/levers/torches are never touched)
    to delete so that keep_percent % of each chosen template stays, evenly
    spread over the map. Deterministic."""
    keep = max(0.0, min(100.0, float(keep_percent))) / 100.0
    chosen = set(templates)
    remove = []
    for t in chosen:
        objs = sorted((o for o in doc.objects if o.kind == 'object' and o.template == t),
                      key=lambda o: (round(o.x / 8.0), o.y, o.x))
        for i, o in enumerate(objs):
            if int((i + 1) * keep) == int(i * keep):
                remove.append(o)
    return remove


def summarize(report):
    m = report['markers']
    return ('Объектов: %d, частей моделей (вызовов отрисовки): %d, треугольников: %d. '
            'Свет: %d, звуки: %d, частицы: %d.' % (
                report['objects'], report['parts'], report['tris'],
                m.get('light', 0), m.get('sound', 0), m.get('particle', 0)))
