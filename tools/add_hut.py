"""Hunter's hut next to the ruins on zone1 of a COPY of the game.
usage: add_hut.py GAME_DIR OUT_DIR HUT_DIR [x y yaw]    (HUT_DIR holds Hunters_hut_all.obj/.mtl)"""
import os, sys, shutil, glob
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import new_object as N
import mmp_writer
import hut_textures as HT

game, out, hut = sys.argv[1:4]
X, Y, YAW = (float(sys.argv[i]) if len(sys.argv) > i else d for i, d in ((4, 70.0), (5, 140.0), (6, 0.0)))
HEIGHT = float(os.environ.get('HUT_HEIGHT', '6.5'))
obj = os.path.join(hut, 'Hunters_hut_all.obj')
mtl = os.path.join(hut, 'Hunters_hut_all.mtl')

# Collision in this game works on the BOUNDING BOX of every model part and depends on the part NAME
# (see app/ai_graph_build._part_kind): base* = walkable slab (bridge), crown*/empty* = does not block, every other
# name = a solid box.  So: the floor is 'base', the wall ring is cut into thin solid pieces (wallN, wallS1, wallS2,
# wallW, wallE) with a free gap at the door, and everything else (roof, loft, ladder, furniture, door frame) is crown*.
GROUPS = {
    'base': ['Floor_Cube.008'],
    'wall00': ['Wall_Cube.014'],        # cut into wall pieces below
    'crown': ['2Floor_Cube.044', 'Log_Cylinder.003', 'Log1_Cylinder.001', 'Stove_Cube.006',
              'Bed_Cube.049', 'Table_Cube.052', 'Cupboard_Cube.028', 'Chair_Cube.030', 'Stool_Cube.041',
              'Box_Cube.050', 'Shelves_Cube.029', 'Lock_Cube.038', 'Cover_Cube.053', 'Pillow_Plane.008',
              'Box2_Cube.064', 'Lantern_Cube.065', 'Skin_Plane.010', 'Skin2_Plane.007'],
    'crownroof': ['Roof_Cube.026'],      # name starts with crown = the roof does not block
    'door': ['door_Cube.023'],          # becomes its own openable model (template hunthdoor, a LEVER)
}
if os.environ.get('HUT_STAIR') == '1':      # the ladder to the loft is NOT built by default: it is non-blocking, the hero walked through it
    GROUPS['crown'].append('Stair_Cube.057')
FLOOR_TOP = float(os.environ.get('HUT_FLOOR', '0.2'))   # floor level above the ground (the model has 0.67)
colors = N.read_mtl_colors(mtl)
atlas, pal_uv = HT.build_atlas(colors)
img = atlas
need = {o for v in GROUPS.values() for o in v}
raw = N.read_obj_parts_meta(obj, need)
missing = need - set(raw)
assert not missing, missing
merged, metas = {}, {}
for part, objs in GROUPS.items():
    pos, tris, meta = [], [], []
    for o in objs:
        p, t, m = raw[o]
        po = len(pos)
        pos += p
        tris += [[(a + po, 0), (b + po, 0), (c + po, 0)] for a, b, c in t]
        meta += m
    merged[part] = (pos, [(0.0, 0.0)], tris)
    metas[part] = meta
parts, scale, size = N.transform_parts(merged, HEIGHT)
DZ = FLOOR_TOP - 0.67          # the original floor top is at z = 0.67 (checked on the model)
parts = {n: ([(x, y, z + DZ) for x, y, z in p], u, t) for n, (p, u, t) in parts.items()}
parts = {n: HT.retexture(p, t, metas[n], n, pal_uv) for n, (p, _u, t) in parts.items()}


def merge_two(a, b):
    pa, ua, ta = a
    pb, ub, tb = b
    return (pa + pb, ua + ub, ta + [[(i + len(pa), j + len(ua)) for i, j in t] for t in tb])


def cut_walls(part, door_x=(0.5, 2.8), door_y=-2.5):
    """Wall ring -> thin solid pieces; triangles far from the wall rectangle or at the door go to non-blocking 'crown'."""
    pos, uv, tris = part
    # wall slabs of the model (checked on its vertices): south y -2.6..-2.2 (door at x 1.1..2.2), north y 2.8..3.2,
    # west x -5.0..-4.6, east x 4.4..4.8; the partition at x -2.2 and everything else stays non-blocking
    SLABS = {'wallS': (1, -2.7, -2.1), 'wallN': (1, 2.7, 3.3), 'wallW': (0, -5.1, -4.5), 'wallE': (0, 4.3, 4.9)}
    buckets = {}
    for t in tris:
        pts = [pos[i] for i, _u in t]
        cx = sum(p[0] for p in pts) / len(pts)
        side = 'crown'
        for name, (ax, lo, hi) in SLABS.items():
            if all(lo <= p[ax] <= hi for p in pts):
                side = name
                break
        if side == 'wallS':
            xs = [p[0] for p in pts]
            # a triangle that touches the door opening stays non-blocking (it is still drawn)
            side = 'wallS1' if max(xs) <= door_x[0] + 0.05 else 'wallS2' if min(xs) >= door_x[1] - 0.05 else 'crown'
        buckets.setdefault(side, []).append(t)
    out = {}
    for k, ts in buckets.items():
        pm, um, p2, u2, t2 = {}, {}, [], [], []
        for t in ts:
            row = []
            for pi, ui in t:
                a = pm.get(pi)
                if a is None:
                    a = pm[pi] = len(p2); p2.append(pos[pi])
                b = um.get(ui)
                if b is None:
                    b = um[ui] = len(u2); u2.append(uv[ui])
                row.append((a, b))
            t2.append(row)
        out[k] = (p2, u2, t2)
    return out


cut = cut_walls(parts.pop('wall00'))
for k, v in cut.items():
    if k == 'crown':
        parts['crown'] = merge_two(parts['crown'], v) if 'crown' in parts else v
    else:
        parts[k] = v
for n in list(parts):
    pieces = HT.split_part(*parts[n])
    if len(pieces) > 1:
        del parts[n]
        for i, pc in enumerate(pieces):
            nm = n if i == 0 else '%s%d' % (n, i)
            assert nm not in parts, nm
            parts[nm] = pc
print('scale %.3f, size %.1f x %.1f x %.1f m' % (scale, *size))
for n, (p, u, t) in parts.items():
    xs = [q[0] for q in p]; ys = [q[1] for q in p]; zs = [q[2] for q in p]
    print('  part %-7s %6d vertices %6d triangles  box x %.2f..%.2f y %.2f..%.2f z %.2f..%.2f'
          % (n, len(p), len(t), min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)))

STOCK_DOOR = os.environ.get('HUT_DOOR', 'custom') == 'stock'   # stock: the ORIGINAL stst57 gate instead of our own door model
door_part = parts.pop('door')
dpos = door_part[0]
open_pos, info = N.swing_door(dpos, hut_centre=(0.0, 0.0), angle_deg=float(os.environ.get('DOOR_ANGLE', '90')))
print('door: width %.2f m, thickness %.2f m, z %.2f..%.2f, hinge (%.2f, %.2f), outward normal %s, opens %.0f deg'
      % (info['width'], info['thickness'], info['z'][0], info['z'][1], info['hinge'][0], info['hinge'][1],
         info['normal_out'], info['angle_deg']))
nx, ny = info['normal_out']
cx, cy = info['centre']
place1 = (cx + nx * 1.3, cy + ny * 1.3)      # where the character stands outside (original door: +2 / -1 along the normal)
place2 = (cx - nx * 0.8, cy - ny * 0.8)      # ... and inside

for rel in ('Res/figures.res', 'Res/textures.res', 'Res/database.res', 'Maps/zone1.mob'):
    os.makedirs(os.path.dirname(os.path.join(out, rel)), exist_ok=True)
    shutil.copy(os.path.join(game, rel), os.path.join(out, rel))
N.add_model(os.path.join(out, 'Res', 'figures.res'), 'hunthut', N.make_model_entries_multi('hunthut', parts, 'base'))
if not STOCK_DOOR:
    N.add_model(os.path.join(out, 'Res', 'figures.res'), 'hunthdoor',
                N.make_model_entries_multi('hunthdoor', {'door': door_part}, 'door', open_parts={'door': open_pos}))
N.add_texture(os.path.join(out, 'Res', 'textures.res'), 'hunthut', mmp_writer.write_mmp(img))
if not STOCK_DOOR:
    row = N.add_lever_row(os.path.join(out, 'Res', 'database.res'), os.path.join(out, 'Res', 'database.res'), 'hunthdoor',
                          clone_from='stst57', place1=place1, place2=place2,
                          no_places=os.environ.get('HUT_DOOR') == 'nospot')
    print('levers.ldb row', row)
mob = os.path.join(out, 'Maps', 'zone1.mob')
nid = N.place_in_mob(mob, 'hunthut', 'hunthut', X, Y, 0.0, YAW, base_template='stst15')
if STOCK_DOOR:
    # the original gate (model, database row, parent id untouched), centred in the wall gap; the gate's own frame is
    # centred on the object origin and its spots are (0, +2) / (0, -1) exactly as in the original
    lid = N.place_lever_in_mob(mob, 'stst57', None, os.path.join(game, 'Maps', 'bz11k.mob'), 'stst57',
                               X + cx, Y + cy, -0.2, YAW, keep_original=True, complection=(0.0, 0.0, 0.0))
else:
    lid = N.place_lever_in_mob(mob, 'hunthdoor', 'hunthut', os.path.join(game, 'Maps', 'bz11k.mob'), 'stst57', X, Y, 0.0, YAW)
print('placed hut id %d and door lever id %d at (%.1f, %.1f)' % (nid, lid, X, Y))
for b in glob.glob(os.path.join(out, '*', '*.bak')):
    os.remove(b)
