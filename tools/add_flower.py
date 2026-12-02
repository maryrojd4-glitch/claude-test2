"""Puts the Flowers001 flower next to the ruins on the first map (zone1) of a COPY of the game.
usage: add_flower.py GAME_DIR OUT_DIR FLOWER_DIR [x y]   (writes figures.res, textures.res, zone1.mob into OUT_DIR)"""
import os, sys, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import new_object as N

game, out, flower = sys.argv[1:4]
X, Y = (float(sys.argv[4]), float(sys.argv[5])) if len(sys.argv) > 5 else (57.0, 135.0)
HEIGHT = float(os.environ.get('FLOWER_HEIGHT', '0.7'))
os.makedirs(os.path.join(out, 'Res'), exist_ok=True)
os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
for rel in ('Res/figures.res', 'Res/textures.res', 'Maps/zone1.mob'):
    shutil.copy(os.path.join(game, rel), os.path.join(out, rel))
info = N.add_new_object(os.path.join(out, 'Res', 'figures.res'), os.path.join(out, 'Res', 'textures.res'),
                        os.path.join(flower, 'obj', 'Flor001.obj'), 'flor001', height=HEIGHT,
                        png_path=os.path.join(flower, 'Texture', 'Flor001.png'))
print('model: %(vertices)d vertices, %(triangles)d triangles, size %(size)s, texture %(tex_size)s' % info)
nid = N.place_in_mob(os.path.join(out, 'Maps', 'zone1.mob'), 'flor001', info['texture'], X, Y, 0.0, 0.0)
print('placed object id %d at (%.1f, %.1f)' % (nid, X, Y))
for b in __import__('glob').glob(os.path.join(out, '*', '*.bak')):
    os.remove(b)
