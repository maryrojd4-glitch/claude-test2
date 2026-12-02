"""Hunter's hut next to the ruins on zone1 of a COPY of the game.
usage: add_hut.py GAME_DIR OUT_DIR HUT_DIR [x y yaw]    (HUT_DIR holds Hunters_hut_all.obj/.mtl)"""
import os, sys, shutil, glob
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import new_object as N
import mmp_writer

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
    'door': ['door_Cube.023'],
}
colors = N.read_mtl_colors(mtl)
img, centres = N.palette_texture(colors)
need = {o for v in GROUPS.values() for o in v}
raw = N.read_obj_parts(obj, need, centres)
missing = need - set(raw)
assert not missing, missing
merged = {}
for part, objs in GROUPS.items():
    pos, uvs, tris = [], [], []
    for o in objs:
        p, u, t = raw[o]
        po, uo = len(pos), len(uvs)
        pos += p
        uvs += u
        tris += [[(a + po, b + uo) for a, b in tri] for tri in t]
    merged[part] = (pos, uvs, tris)
parts, scale, size = N.transform_parts(merged, HEIGHT)
print('scale %.3f, size %.1f x %.1f x %.1f m' % (scale, *size))
for n, (p, u, t) in parts.items():
    print('  part %-7s %6d vertices %6d triangles' % (n, len(p), len(t)))

for rel in ('Res/figures.res', 'Res/textures.res', 'Maps/zone1.mob'):
    os.makedirs(os.path.dirname(os.path.join(out, rel)), exist_ok=True)
    shutil.copy(os.path.join(game, rel), os.path.join(out, rel))
N.add_model(os.path.join(out, 'Res', 'figures.res'), 'hunthut', N.make_model_entries_multi('hunthut', parts, 'base'))
N.add_texture(os.path.join(out, 'Res', 'textures.res'), 'hunthut', mmp_writer.write_mmp(img))
nid = N.place_in_mob(os.path.join(out, 'Maps', 'zone1.mob'), 'hunthut', 'hunthut', X, Y, 0.0, YAW, base_template='stst15')
print('placed object id %d at (%.1f, %.1f)' % (nid, X, Y))
for b in glob.glob(os.path.join(out, '*', '*.bak')):
    os.remove(b)
