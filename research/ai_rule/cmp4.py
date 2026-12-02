import sys, collections, time
sys.path.insert(0,'/tmp/claude-0/-home-claude/454b9eee-59a2-5a02-99d0-404de011ff5e/scratchpad/rule')
import rule_obj as R, mob_parser as M, ai_graph as A
D='/home/claude/work/game_data/extracted/Maps/'
name=sys.argv[1]; cls=int(sys.argv[2]); qo=sys.argv[3] if len(sys.argv)>3 else 'wxyz'
d=M.parse_chunks(open(D+name+'.mob','rb').read()); ai=[f for f in d if f.name=='ID_AIGRAPH'][0]
g=A.decode(ai.payload); t0=time.time()
T=R.TerrainObj(D+name+'.mpr',D+name+'.mob',qo); L=R.LayerObj(T,cls)
print(name,'cls',cls,qo,'spans',len(T.spans),'floors',len(T.floors),'%.0fs'%(time.time()-t0))
same=diff=0; conf=collections.Counter(); blocks_ok=0
for by in range(g.h):
    for bx in range(g.w):
        node=g.nodes[cls*g.h+by][bx]; bad=0
        for k in range(1,9):
            mine=L.edge(bx,by,k,g.w,g.h); st=node[k-1]; st=-1 if st==65535 else st
            if mine==st: same+=1
            else: diff+=1; bad+=1; conf[(('B' if mine<0 else 'o'),('B' if st<0 else 'o'))]+=1
        blocks_ok+=(bad==0)
print('edges same %.2f%%'%(100*same/(same+diff)),conf,'blocks fully ok',blocks_ok,'/',g.w*g.h)
