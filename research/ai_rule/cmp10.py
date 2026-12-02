import sys, collections
sys.path.insert(0,'/tmp/claude-0/-home-claude/454b9eee-59a2-5a02-99d0-404de011ff5e/scratchpad/rule')
import numpy as np, rule_obj as R, mob_parser as M, ai_graph as A
D='/home/claude/work/game_data/extracted/Maps/'
name=sys.argv[1]; cls=int(sys.argv[2])
d=M.parse_chunks(open(D+name+'.mob','rb').read()); ai=[f for f in d if f.name=='ID_AIGRAPH'][0]
g=A.decode(ai.payload); T=R.TerrainObj(D+name+'.mpr',D+name+'.mob'); L=R.LayerObj(T,cls)
sp=np.zeros((T.H,T.W),bool)
for i in T.spans: sp[divmod(i,T.W)]=True
cnt=collections.defaultdict(lambda:[0,0])
for by in range(2,g.h-2):
    for bx in range(2,g.w-2):
        x0,y0,x1,y1=bx*8-8,by*8-8,bx*8+17,by*8+17
        if sp[y0:y1,x0:x1].any() or (T.cost[y0:y1,x0:x1]!=2).any(): continue
        rng=int(T.hq[y0:y1,x0:x1].max()-T.hq[y0:y1,x0:x1].min())
        node=g.nodes[cls*g.h+by][bx]
        for k in range(1,9):
            st=-1 if node[k-1]==65535 else node[k-1]
            b=min(rng//4,10); cnt[b][0]+=(L.edge(bx,by,k,g.w,g.h)==st); cnt[b][1]+=1
for b in sorted(cnt): print('hq range %d-%d: %d/%d = %.0f%%'%(b*4,b*4+3,cnt[b][0],cnt[b][1],100*cnt[b][0]/cnt[b][1]))
