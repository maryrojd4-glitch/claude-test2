"""usage: clone_bz.py GAME_DIR OUT_DIR SRC NEW [title [OUTER_ZONE EXIT_NO DEPLOY REMOVE]]
DEPLOY / REMOVE are 'x1,y1,x2,y2'. If OUT_DIR already holds changed Res files, they are built upon."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import briefing_zone
a = sys.argv
connect = None
if len(a) >= 9:
    connect = dict(outer=a[6], outer_exit=int(a[7]), deploy=a[8].split(','), remove=a[9].split(','))
for line in briefing_zone.clone_briefing_zone(a[1], a[2], a[3], a[4], a[5] if len(a) > 5 else None, connect):
    print(line)
