"""Objects' footprints (spans/floors) and the class layers with them (after Cursed Lands nav_grid.gd)."""
import sys, math, io, struct
import numpy as np
sys.path.insert(0, '/home/claude/work/moddev/app')
import rule, fig_parser, mob_scene as S, mob_parser as MP, resfile
from rule import *

FIG = None
_models = {}
SPAN_MAX = 1020
BOX_CORNERS = [(1,0,0),(0,0,0),(0,1,0),(0,1,1),(1,1,1),(1,0,1),(1,0,0),(0,0,0)]
FACE_NORMAL = [(0,0,-1),(-1,0,0),(0,1,0),(0,0,1),(1,0,0),(0,-1,0)]
LEGACY_CORNERS = [0, 1, 2, 2, 3, 4, 5, 5]

def open_figures():
    global FIG
    if FIG is None:
        FIG = resfile.ResFile('/home/claude/work/game_data/extracted/Res/figures.res')
        FIG._lookup = {n.lower(): n for n in FIG.get_filename_list()}
    return FIG

def read_fig_entry(name):
    R = open_figures(); n = R._lookup.get(name.lower())
    if n is None: return None
    with R.open(n) as f: return f.read()

def parse_lnk(d):
    out = []
    if len(d) < 4: return out
    cnt = struct.unpack_from('<I', d, 0)[0]; p = 4
    for _ in range(cnt):
        n = struct.unpack_from('<I', d, p)[0]; name = d[p+4:p+4+n].split(b'\0')[0].decode('latin1').lower(); p += 4 + n
        pn = struct.unpack_from('<I', d, p)[0]; parent = d[p+4:p+4+pn].split(b'\0')[0].decode('latin1').lower() if pn else ''; p += 4 + pn
        out.append((name, parent))
    return out

def get_model(template):
    template = template.lower()
    if template in _models: return _models[template]
    model = {}
    d = read_fig_entry(template + '.mod')
    if d is not None:
        pkg = resfile.ResFile(io.BytesIO(d)); parts = {}; lnk = None
        for e in pkg.get_filename_list():
            with pkg.open(e) as f: b = f.read()
            if e.lower() == template.split('/')[-1]: lnk = b; continue
            try: parts[e.lower()] = fig_parser.parse(b, e)
            except Exception: pass
        links = parse_lnk(lnk) if lnk else []
        if not links: links = [(p, '') for p in parts]
        bones = {}
        bd = read_fig_entry(template + '.bon')
        if bd is not None:
            try:
                arc = resfile.ResFile(io.BytesIO(bd))
                for e in arc.get_filename_list():
                    with arc.open(e) as f: b = np.frombuffer(f.read(), dtype='<f4').astype(np.float64)
                    if len(b) == 18:
                        b = np.concatenate([b[k*3:k*3+3] for k in LEGACY_CORNERS])
                    bones[e.lower()] = b
            except Exception: pass
        model = {'parts': parts, 'links': links, 'bones': bones}
    else:
        d = read_fig_entry(template + '.fig')
        if d is not None:
            try: f = fig_parser.parse(d, template)
            except Exception: f = None
            if f is not None:
                bones = {}
                bd = read_fig_entry(template + '.bon')
                if bd is not None and len(bd) >= 96: bones[template] = np.frombuffer(bd, dtype='<f4').astype(np.float64)
                model = {'parts': {template: f}, 'links': [(template, '')], 'bones': bones}
    _models[template] = model
    return model

def lerp(a, b, t): return a + (b - a) * t
def blend1(a, base, stride, c):
    v1 = lerp(lerp(a[base], a[base+stride], c[1]), lerp(a[base+2*stride], a[base+3*stride], c[1]), c[0])
    v2 = lerp(lerp(a[base+4*stride], a[base+5*stride], c[1]), lerp(a[base+6*stride], a[base+7*stride], c[1]), c[0])
    return lerp(v1, v2, c[2])
def bone_pos(b, c): return np.array([blend1(b, 0, 3, c), blend1(b, 1, 3, c), blend1(b, 2, 3, c)])

def blendv(vs, c):
    """vs: 8 vec3 (the figure's variants); the same blend as EIFigureGeometry._blend."""
    v = [np.array(x, dtype=np.float64) for x in vs]
    lo = (v[1] - v[0]) * c[1] + v[0]; hi = (v[3] - v[2]) * c[1] + v[2]; low = (hi - lo) * c[0] + lo
    lo = (v[5] - v[4]) * c[1] + v[4]; hi = (v[7] - v[6]) * c[1] + v[6]; high = (hi - lo) * c[0] + lo
    return (high - low) * c[2] + low

def quat_rot(q, v):
    """q = (x,y,z,w) Godot-space unit quaternion; rotate v."""
    x, y, z, w = q
    u = np.array([x, y, z]); v = np.array(v, dtype=np.float64)
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)

def ei_rot(q_godot, v):
    g = quat_rot(q_godot, (v[0], v[2], -v[1]))
    return np.array([g[0], -g[2], g[1]])

def ei_quat(w, x, y, z):
    q = np.array([x, z, -y, w], dtype=np.float64); n = np.linalg.norm(q)
    return q / n if n * n > 1e-6 else np.array([0, 0, 0, 1.0])

def roundi(x): return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)
def round_even(x): return int(round(x))   # python round = ties to even

def raster_box(T, lo, hi, rot, base, kind, lst):
    P = []
    for k in BOX_CORNERS:
        P.append(rot @ np.array([hi[0] if k[0] else lo[0], hi[1] if k[1] else lo[1], hi[2] if k[2] else lo[2]]) + base)
    alt = T.alt
    for k in range(6):
        top = (rot @ np.array(FACE_NORMAL[k], dtype=float))[2] > 0.0
        o = P[k + 1]; a = P[k] - o; b = P[k + 2] - o
        na = roundi(math.hypot(a[0], a[1]) * 3.0) + 2; nb = roundi(math.hypot(b[0], b[1]) * 3.0) + 2
        da = a / na; db = b / nb; last = -1; s = None
        for ia in range(na):
            pa = o + da * (ia + 0.5) + db * 0.5
            for ib in range(nb):
                px = pa[0] + db[0] * ib; py = pa[1] + db[1] * ib
                cx = math.floor(px / 0.5); cy = math.floor(py / 0.5)
                if cx < 0 or cy < 0 or cx >= T.W or cy >= T.H: continue
                h = min(max(round_even(float(np.float32((pa[2] + db[2] * ib) * alt))), 0), SPAN_MAX)
                i = cy * T.W + cx
                if i != last:
                    last = i; s = lst.get(i)
                    if s is None:
                        lst[i] = [0x7fffffff, h, kind] if top else [h, 0, kind]; s = lst[i]; continue
                if top:
                    if h > s[1]: s[1] = h
                    if kind < s[2]: s[2] = kind
                elif h < s[0]: s[0] = h

def footprint(T, obj, quat_order='wxyz'):
    out = {'spans': {}, 'floors': {}}
    template = obj['template']
    model = get_model(template)
    if not model: return out
    c = obj['complexion']
    offs = {}; allp = []
    for name, parent in model['links']:
        b = model['bones'].get(name)
        offs[name] = offs.get(parent, np.zeros(3)) + (bone_pos(b, c) if b is not None and len(b) >= 24 else np.zeros(3))
        allp.append(name)
    names = [n.lower() for n in obj['parts']] or allp
    qw = obj['rot']
    q = ei_quat(*qw) if quat_order == 'wxyz' else ei_quat(qw[3], qw[0], qw[1], qw[2])
    rot = np.stack([ei_rot(q, (1, 0, 0)), ei_rot(q, (0, 1, 0)), ei_rot(q, (0, 0, 1))], axis=1)
    px, py, pz = obj['pos']
    ocx, ocy = math.floor(px / 0.5), math.floor(py / 0.5)
    inside = 0 <= ocx < T.W and 0 <= ocy < T.H
    base = np.array([px, py, pz + (T.hq0[ocy, ocx] / T.alt if inside else 0.0)])
    lists = [{}, {}]
    for part in names:
        f = model['parts'].get(part)
        if part not in offs or f is None: continue
        flags = 5
        if part.startswith('base'): flags |= 0x400
        if part.startswith('crown'): flags |= 0x90
        if part.startswith('empty'): flags |= 0x890
        ctr = blendv(f.center, c); mn = blendv(f.fmin, c); mx = blendv(f.fmax, c)
        if flags & 0x800: continue
        if mn[0] > mx[0] or mn[1] > mx[1] or mn[2] > mx[2]: continue
        o0 = offs[part] + ctr
        raster_box(T, o0 + mn, o0 + mx, rot, base, (flags >> 3) & 7, lists[1 if flags & 0x400 else 0])
    for i, s in lists[0].items():
        if s[0] < s[1]: out['spans'][i] = s
    for i, s in lists[1].items():
        if s[0] < s[1]: out['floors'][i] = s[1]
    return out

def load_objects(mob_path):
    d = MP.parse_chunks(open(mob_path, 'rb').read())
    sec = S._find_objsection(d)
    res = []
    for chunk in ('ID_OBJECT', 'ID_LEVER', 'ID_TORCH'):
        for o in MP.find_all(sec.children, chunk):
            g = lambda n: MP.find_first(o.children, n)
            t, p = g('ID_OBJTEMPLATE'), g('ID_OBJPOSITION')
            if t is None or p is None or not t.value or not p.value: continue
            rot = g('ID_OBJROTATION'); cx = g('ID_OBJCOMPLECTION'); bp = g('ID_OBJBODYPARTS')
            res.append({'template': t.value.lower(), 'pos': tuple(p.value), 'rot': tuple(rot.value) if rot and rot.value else (1, 0, 0, 0),
                        'complexion': tuple(cx.value) if cx and cx.value else (0.0, 0.0, 0.0),
                        'parts': S._clean_body_parts(bp.value if bp else None), 'kind': chunk, 'nid': (g('ID_NID').value if g('ID_NID') else 0)})
    return res

class TerrainObj(rule.Terrain):
    def __init__(self, mpr_path, mob_path, quat_order='wxyz'):
        super().__init__(mpr_path)
        self.hq0 = self.hq.copy()
        self.spans = {}; self.floors = {}
        self.cost0 = self.cost.copy()
        co = rule.cost_of(); floor_cost = co[7]
        for o in load_objects(mob_path):
            fp = footprint(self, o, quat_order)
            for i, s in fp['spans'].items(): self.spans.setdefault(i, []).append([s[0], s[1], s[2]])
            for i, top in fp['floors'].items(): self.floors.setdefault(i, []).append(top)
        # floors: raise heights, cost = road
        self.hq = self.hq0.copy(); self.cost = self.cost0.copy()
        for i, tops in self.floors.items():
            y, x = divmod(i, self.W)
            top = max(tops); h = max(self.gz[y, x], top / self.alt)
            self.hq[y, x] = int(np.rint(h * self.alt)); self.cost[y, x] = floor_cost

class LayerObj(rule.Layer):
    def __init__(self, T, cls):
        super().__init__(T, cls)      # terrain-only first
        W, H = T.W, T.H
        alt = T.alt
        body = roundi(CLASS_H[cls] * alt)
        # redo dry/steep consistently with floors (rule.Layer already used T.hq / T.cost = floors applied)
        special = sorted(T.spans.keys())
        spec_blocked = []
        for i in special:
            y, x = divmod(i, W)
            cost = 1 if cls == 0 else int(T.cost[y, x]); speed = 1024
            if cost < 0: self.vals[y, x] = 0; spec_blocked.append((x, y)); continue
            bb = int(T.hq[y, x]); bt = bb + body
            for lo, hi, kind in T.spans[i]:
                if kind >= 2 or lo > bt or hi < bb: continue
                if not body: continue
                frac = (min(hi, bt) - max(lo, bb)) / body
                cost += roundi((290 if kind == 0 else 20) * frac)
                speed = roundi(speed * math.pow(0.6, (7 if kind == 0 else 2) * frac))
            v = rule.value(cost, speed)
            if v: self.weight[y, x] = rule.STEP_COST[v]
            else: spec_blocked.append((x, y))
        # special cells were excluded from dry painting in the original; undo what rule.Layer painted from them,
        # then paint only the blocked specials.
        self._rebuild_land(T, cls, set(special), spec_blocked)

    def _rebuild_land(self, T, cls, special, spec_blocked):
        W, H = T.W, T.H
        offs = rule.shape(cls)
        dry = (self.vals == 0)
        for i in special:
            y, x = divmod(i, W); dry[y, x] = False
        fixed = np.zeros((H, W), dtype=bool)
        near = rule.shape(5) if cls == 7 else ([(1, 0), (-1, 0), (0, 1), (0, -1)] if cls in (5, 6) else [])
        def paint(arr, ys, xs, offsets):
            for dx, dy in offsets:
                yy, xx = ys + dy, xs + dx
                ok = (yy >= 0) & (yy < H) & (xx >= 0) & (xx < W)
                arr[yy[ok], xx[ok]] = True
        ys, xs = np.nonzero(dry); paint(fixed, ys, xs, offs)
        hq = T.hq
        st = np.zeros((H, W), dtype=np.int8)
        s60, s40 = rule.slope_tab(True, T.alt), rule.slope_tab(False, T.alt)
        c = hq[1:-1, 1:-1]
        dh = np.maximum.reduce([np.abs(hq[1:-1, :-2] - c), np.abs(hq[1:-1, 2:] - c), np.abs(hq[:-2, 1:-1] - c), np.abs(hq[2:, 1:-1] - c)])
        bad60 = (dh > 1023) | (s60[np.minimum(dh, 1023) + 1023] < 0)
        bad40 = s40[np.minimum(dh, 1023) + 1023] < 0
        st[1:-1, 1:-1] = np.where(bad60, 2, np.where(bad40, 1, 0))
        ys, xs = np.nonzero(st > 0)
        if len(ys):
            sel2 = st[ys, xs] == 2
            if cls != 0: fixed[ys, xs] = True
            else: fixed[ys[sel2], xs[sel2]] = True
            paint(fixed, ys, xs, near)
        fixed[:3, :] = True; fixed[-3:, :] = True; fixed[:, :3] = True; fixed[:, -3:] = True
        land = fixed.copy()
        if spec_blocked:
            ys = np.array([p[1] for p in spec_blocked]); xs = np.array([p[0] for p in spec_blocked]); paint(land, ys, xs, offs)
        self.land = land
        self.cache = {}
