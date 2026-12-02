import sys, time
sys.path.insert(0,'/tmp/claude-0/-home-claude/454b9eee-59a2-5a02-99d0-404de011ff5e/scratchpad/rule')
import numpy as np, rule_obj as R, mob_parser as M, ai_graph as A
D='/home/claude/work/game_data/extracted/Maps/'
name=sys.argv[1]
d=M.parse_chunks(open(D+name+'.mob','rb').read()); ai=[f for f in d if f.name=='ID_AIGRAPH'][0]
g=A.decode(ai.payload); T=R.TerrainObj(D+name+'.mpr',D+name+'.mob')
print(name,'w,h',g.w,g.h,'water',T.has_water if hasattr(T,'has_water') else '?')
for cls in range(8):
    t=time.time(); L=R.LayerObj(T,cls); same=tot=0; wrong_open=wrong_closed=0
    for by in range(2,g.h-2):
        for bx in range(2,g.w-2):
            node=g.nodes[cls*g.h+by][bx]
            for k in range(1,9):
                st=-1 if node[k-1]==65535 else node[k-1]; mine=L.edge(bx,by,k,g.w,g.h)
                tot+=1; same+=(mine==st)
                if mine!=st:
                    if mine==-1: wrong_closed+=1
                    elif st==-1: wrong_open+=1
    print('class',cls,'%.1f%%'%(100*same/tot),'mine closed/theirs open',wrong_closed,'mine open/theirs closed',wrong_open,'%.0fs'%(time.time()-t),flush=True)
