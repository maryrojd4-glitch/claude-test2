"""Runs INSIDE Blender (blender -b -P blender_script.py -- in_dir out_dir).
Imports every .obj (axes: forward Y, up Z = no conversion), moves the FIRST object up by 0.1 and exports again."""
import sys, os, glob, json, bpy

in_dir, out_dir = sys.argv[sys.argv.index('--') + 1:][:2]
os.makedirs(out_dir, exist_ok=True)
report = {}
for p in sorted(glob.glob(os.path.join(in_dir, '*.obj'))):
    name = os.path.basename(p)[:-4]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.wm.obj_import(filepath=p, forward_axis='Y', up_axis='Z')
    objs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    info = {'objects': len(objs), 'names': [o.name for o in objs],
            'verts': sum(len(o.data.vertices) for o in objs),
            'with_uv': sum(1 for o in objs if o.data.uv_layers), 'moved': None}
    if objs:
        first = sorted(objs, key=lambda o: o.name)[0]
        for v in first.data.vertices:
            v.co.z += 0.1
        info['moved'] = first.name
    bpy.ops.wm.obj_export(filepath=os.path.join(out_dir, name + '.obj'), forward_axis='Y', up_axis='Z',
                          export_materials=False, export_uv=True, export_normals=False)
    report[name] = info
json.dump(report, open(os.path.join(out_dir, 'report.json'), 'w'), indent=1)
print('BLENDER_REPORT', json.dumps(report))
