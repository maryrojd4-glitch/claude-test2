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

# which Blender objects become which game part (the grass, ground, rock, big blanket and the tree outside are left out)
GROUPS = {
    'base': ['Floor_Cube.008', '2Floor_Cube.044', 'Stair_Cube.057'],
    'wall00': ['Wall_Cube.014', 'Log_Cylinder.003', 'Log1_Cylinder.001', 'Stove_Cube.006'],
    'wall01': ['Bed_Cube.049', 'Table_Cube.052', 'Cupboard_Cube.028', 'Chair_Cube.030', 'Stool_Cube.041', 'Box_Cube.050',
               'Shelves_Cube.029', 'Lock_Cube.038', 'Cover_Cube.053', 'Pillow_Plane.008', 'Box2_Cube.064',
               'Lantern_Cube.065', 'Skin_Plane.010', 'Skin2_Plane.007'],
    'roof': ['Roof_Cube.026'],
    'door': ['door_Cube.023'],          # becomes its own openable model (template hunthdoor, a LEVER)
}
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
parts = {n: HT.retexture(p, t, metas[n], n, pal_uv) for n, (p, _u, t) in parts.items()}
for n in list(parts):
    pieces = HT.split_part(*parts[n])
    if len(pieces) > 1:
        del parts[n]
        k = 0
        for i, pc in enumerate(pieces):
            nm = n
            if i:
                while True:
                    nm = 'wall%02d' % (2 + k) if n.startswith('wall') else '%s%d' % (n, i)
                    k += 1
                    if nm not in parts and nm not in GROUPS:
                        break
            parts[nm] = pc
print('scale %.3f, size %.1f x %.1f x %.1f m' % (scale, *size))
for n, (p, u, t) in parts.items():
    print('  part %-7s %6d vertices %6d triangles' % (n, len(p), len(t)))

door_part = parts.pop('door')
dpos = door_part[0]
open_pos, info = N.swing_door(dpos, hut_centre=(0.0, 0.0), angle_deg=float(os.environ.get('DOOR_ANGLE', '90')))
print('door: width %.2f m, thickness %.2f m, z %.2f..%.2f, hinge (%.2f, %.2f), outward normal %s, opens %.0f deg'
      % (info['width'], info['thickness'], info['z'][0], info['z'][1], info['hinge'][0], info['hinge'][1],
         info['normal_out'], info['angle_deg']))
nx, ny = info['normal_out']
cx, cy = info['centre']
place1 = (cx + nx * 1.5, cy + ny * 1.5)      # where the character stands outside
place2 = (cx - nx * 1.2, cy - ny * 1.2)      # ... and inside

for rel in ('Res/figures.res', 'Res/textures.res', 'Res/database.res', 'Maps/zone1.mob'):
    os.makedirs(os.path.dirname(os.path.join(out, rel)), exist_ok=True)
    shutil.copy(os.path.join(game, rel), os.path.join(out, rel))
N.add_model(os.path.join(out, 'Res', 'figures.res'), 'hunthut', N.make_model_entries_multi('hunthut', parts, 'base'))
N.add_model(os.path.join(out, 'Res', 'figures.res'), 'hunthdoor',
            N.make_model_entries_multi('hunthdoor', {'door': door_part}, 'door', open_parts={'door': open_pos}))
N.add_texture(os.path.join(out, 'Res', 'textures.res'), 'hunthut', mmp_writer.write_mmp(img))
row = N.add_lever_row(os.path.join(out, 'Res', 'database.res'), os.path.join(out, 'Res', 'database.res'), 'hunthdoor',
                      clone_from='stst57', place1=place1, place2=place2)
print('levers.ldb row', row)
mob = os.path.join(out, 'Maps', 'zone1.mob')
nid = N.place_in_mob(mob, 'hunthut', 'hunthut', X, Y, 0.0, YAW, base_template='stst15')
lid = N.place_lever_in_mob(mob, 'hunthdoor', 'hunthut', os.path.join(game, 'Maps', 'bz11k.mob'), 'stst57', X, Y, 0.0, YAW)
print('placed hut id %d and door lever id %d at (%.1f, %.1f)' % (nid, lid, X, Y))
for b in glob.glob(os.path.join(out, '*', '*.bak')):
    os.remove(b)
