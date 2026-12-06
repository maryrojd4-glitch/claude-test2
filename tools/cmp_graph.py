import sys,time,numpy as np
sys.path.insert(0,''+__import__('os').path.join(__import__('os').path.dirname(__file__),'..','app')+'')
import mpr_parser, mob_parser as M, ai_graph as A, ai_graph_build as B
G='/home/claude/work/dl/game/'
name=sys.argv[1]; layers=[int(x) for x in sys.argv[2].split(',')]
mpr=mpr_parser.parse(G+'Maps/%s.mpr'%name)
fs=M.parse_chunks(open(G+'Maps/%s.mob'%name,'rb').read())
g=A.decode([f for f in fs if f.name=='ID_AIGRAPH'][0].payload)
print(name,'graph',g.w,g.h,'mpr',mpr.n_x_sector,mpr.n_y_sector,'water' ,any(s.has_water for s in mpr.sectors.values()))
tc=B.traversal_costs_from_game(G+'Res/aiinfo.res')
t=time.time(); q,qh=B.build_quality(mpr,tc); print('quality',time.time()-t)
for L in layers:
    costs=B.edge_costs(q[L],qh,mpr.max_z,L)
    w,_=B.build_layer(q[L],costs,g.w,g.h)
    ref=np.array([[g.nodes[L*g.h+y][x] for x in range(g.w)] for y in range(g.h)],dtype=np.int64)
    ref=np.where(ref==65535,-1,ref)
    eq=(w==ref); 
    print('layer',L,'match %.4f'%eq.mean(),'blocked-ref',(ref<0).mean().round(3),'blocked-me',(w<0).mean().round(3),'both-open exact %.4f'%((w==ref)[(w>=0)&(ref>=0)].mean()))
    bad=np.argwhere(~eq)
    for y,x,d in bad[:5]: print('  ',(x,y,d),'me',w[y,x,d],'ref',ref[y,x,d])
