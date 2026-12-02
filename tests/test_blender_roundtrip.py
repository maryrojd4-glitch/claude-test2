"""game model -> .obj -> Blender (import, move one part, export) -> import_obj into a COPY of figures.res -> .obj again."""
import os, shutil, subprocess, json, pytest
import model_io
from conftest import GAME

BLENDER = shutil.which('blender')
TEMPLATES = ['naflbu6', 'nafltr56', 'stst002', 'unanwiwo']
ROOT = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get('WORK_DIR', '/tmp/blender_work')


def _close(a, b, tol=1e-3):
    return abs(a[0]-b[0]) < tol and abs(a[1]-b[1]) < tol and abs(a[2]-b[2]) < tol


def _uniq_tris(g):
    pos, uv, faces = g
    return len({tuple(sorted((pos[v], uv[u]) for v, u in f)) for f in faces})


def _pos_set(g):
    return {tuple(round(c, 3) for c in p) for p in g[0]}


@pytest.mark.skipif(BLENDER is None, reason='blender not installed')
def test_blender_roundtrip(game_dir):
    figs = os.path.join(GAME, 'Res', 'figures.res')
    texs = os.path.join(GAME, 'Res', 'textures.res')
    names = set(model_io.list_models(figs))
    todo = [t for t in TEMPLATES if t in names]
    assert todo, 'none of %s in figures.res' % TEMPLATES
    shutil.rmtree(WORK, ignore_errors=True)
    d_a, d_b = os.path.join(WORK, 'a'), os.path.join(WORK, 'b')
    for t in todo:
        model_io.export_obj(figs, t, os.path.join(d_a, t + '.obj'), texs)
    r = subprocess.run([BLENDER, '-b', '-P', os.path.join(ROOT, 'blender_script.py'), '--', d_a, d_b],
                       capture_output=True, text=True, timeout=600)
    print(r.stdout[-3000:], r.stderr[-1500:])
    assert os.path.isfile(os.path.join(d_b, 'report.json')), 'blender did not finish'
    rep = json.load(open(os.path.join(d_b, 'report.json')))
    work_figs = os.path.join(WORK, 'figures_copy.res')
    shutil.copy(figs, work_figs)
    problems = []
    for t in todo:
        orig = model_io.read_obj_groups(os.path.join(d_a, t + '.obj'))
        info = rep[t]
        print(t, 'parts', len(orig), 'blender objects', info['objects'], 'with uv', info['with_uv'], 'moved', info['moved'])
        if info['objects'] != len(orig) or info['with_uv'] != info['objects']:
            problems.append('%s: parts %d vs blender objects %d (uv %d)' % (t, len(orig), info['objects'], info['with_uv']))
        res = model_io.import_obj(os.path.join(d_b, t + '.obj'), work_figs, t, out_path=work_figs)
        print('  import:', res['replaced'][:6], 'unknown:', res['unknown_groups'])
        bgroups = model_io.read_obj_groups(os.path.join(d_b, t + '.obj'))
        print('  triangles original/blender:', {k: (len(orig[k][2]), len(bgroups[k][2]) if k in bgroups else None) for k in orig})
        for k in orig:
            pos, uv, faces = orig[k]
            keyf = [tuple(sorted(pos[v] for v, _ in f)) for f in faces]
            keyf_uv = [tuple(sorted((pos[v], uv[u]) for v, u in f)) for f in faces]
            ordered = [tuple(pos[v] for v, _ in f) for f in faces]
            rev = {tuple(reversed(o)) for o in ordered}
            print('  %s: tris %d, unique by position %d, unique with uv %d, reversed twins %d' % (
                k, len(faces), len(set(keyf)), len(set(keyf_uv)), sum(1 for o in ordered if o in rev)))
        again = os.path.join(WORK, 'c', t + '.obj')
        model_io.export_obj(work_figs, t, again)
        new = model_io.read_obj_groups(again)
        low_orig = {k.lower(): v for k, v in orig.items()}
        moved = (info['moved'] or '').split('.')[0].lower()
        for k, g in new.items():
            o = low_orig.get(k.lower())
            if o is None:
                problems.append('%s: part %s appeared' % (t, k)); continue
            # the game's crowns contain every triangle twice (identical); Blender merges such duplicates
            if _uniq_tris(g) != _uniq_tris(o):
                problems.append('%s/%s: unique triangles %d -> %d' % (t, k, _uniq_tris(o), _uniq_tris(g)))
            dz = 0.1 if k.lower() == moved else 0.0
            shifted = {(round(p[0], 3), round(p[1], 3), round(p[2] + dz, 3)) for p in o[0]}
            newset = _pos_set(g)
            miss = [p for p in newset if not any(_close(p, q) for q in shifted)]
            if miss:
                problems.append('%s/%s: %d of %d vertices differ from the expected (shift %.1f)' % (t, k, len(miss), len(newset), dz))
    print('PROBLEMS:', problems)
    assert not problems, problems
