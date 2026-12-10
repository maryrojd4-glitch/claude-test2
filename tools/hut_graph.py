"""Пересчитать AI-граф zone1 с домиком охотника: python hut_graph.py GAME_DIR HUT_OUT
(в HUT_OUT уже лежат Maps/zone1.mob с домиком и Res/figures.res с моделями домика)."""
import os, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import ai_graph_export as E

game, out = sys.argv[1:3]
HX, HY = (float(sys.argv[i]) if len(sys.argv) > i else d for i, d in ((3, 70.0), (4, 140.0)))
# only the cells around the hut (plus a margin of one cell) are replaced; the rest of the zone keeps the original graph
WINDOW = (int((HX - 6.5) // 4) - 1, int((HY - 4.7) // 4) - 1, int((HX + 6.5) // 4) + 1, int((HY + 4.7) // 4) + 1)
tmp = tempfile.mkdtemp()
for rel in ('Maps/zone1.mpr', 'Res/aiinfo.res'):
    os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
    shutil.copy(os.path.join(game, rel), os.path.join(tmp, rel))
for rel in ('Maps/zone1.mob', 'Res/figures.res'):
    os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
    shutil.copy(os.path.join(out, rel), os.path.join(tmp, rel))
res = E.export(tmp, 'zone1', os.path.join(tmp, 'zone1_graph.mob'), window=WINDOW)
shutil.copy(res, os.path.join(out, 'Maps', 'zone1.mob'))
print('граф zone1 пересчитан ТОЛЬКО в клетках', WINDOW, 'вокруг домика ->', os.path.join(out, 'Maps', 'zone1.mob'))
