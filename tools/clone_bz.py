"""usage: clone_bz.py GAME_DIR OUT_DIR SRC NEW [title]"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import briefing_zone
for line in briefing_zone.clone_briefing_zone(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], *(sys.argv[5:6])):
    print(line)
