"""Puts the Flowers001 flower next to the ruins on the first map (zone1) of a COPY of the game.
usage: add_flower.py GAME_DIR OUT_DIR FLOWER_DIR [x y]   (writes figures.res, textures.res, zone1.mob into OUT_DIR)"""
import os, sys, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
from PIL import Image
import new_object as N
import mmp_writer

game, out, flower = sys.argv[1:4]
X, Y = (float(sys.argv[4]), float(sys.argv[5])) if len(sys.argv) > 5 else (57.0, 135.0)
HEIGHT = float(os.environ.get('FLOWER_HEIGHT', '0.7'))
os.makedirs(os.path.join(out, 'Res'), exist_ok=True)
os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)

pos, vts, tris = N.read_obj_mesh(os.path.join(flower, 'obj', 'Flor001.obj'))
box = N.uv_box(vts, tris)
img = Image.open(os.path.join(flower, 'Texture', 'Flor001.png')).convert('RGBA')
W, H = img.size
crop_px = (int(box[0] * W), int(box[1] * H), int(box[2] * W) + 1, int(box[3] * H) + 1)
tex = img.crop(crop_px).resize((1024, 256), Image.LANCZOS)
# the exact fractions of the pixel box that was cut (so the UVs match the cropped texture)
crop = (crop_px[0] / W, crop_px[1] / H, crop_px[2] / W, crop_px[3] / H)
pos, uv, tris = N.prepare_mesh(pos, vts, tris, height=HEIGHT, crop=crop)
print('model: %d vertices, %d triangles, size %.2f x %.2f x %.2f m' % (
    len(pos), len(tris), *(max(p[i] for p in pos) - min(p[i] for p in pos) for i in range(3))))
print('texture crop (px):', crop_px, '-> 1024x256 DXT1')

shutil.copy(os.path.join(game, 'Res', 'figures.res'), os.path.join(out, 'Res', 'figures.res'))
shutil.copy(os.path.join(game, 'Res', 'textures.res'), os.path.join(out, 'Res', 'textures.res'))
shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), os.path.join(out, 'Maps', 'zone1.mob'))
N.add_model(os.path.join(out, 'Res', 'figures.res'), 'flor001', N.make_model_entries('flor001', pos, uv, tris))
N.add_texture(os.path.join(out, 'Res', 'textures.res'), 'flor001', mmp_writer.write_mmp(tex))
nid = N.place_in_mob(os.path.join(out, 'Maps', 'zone1.mob'), 'flor001', 'flor001', X, Y, 0.0, 0.0)
print('placed object id %d at (%.1f, %.1f)' % (nid, X, Y))
