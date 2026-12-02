"""Evil Islands .anm (per-bone animation) parser + pose maths.

Format (open-evil-islands anmfile.cpp, EIrepack anm.py; verified here on every
animation in figures.res):
    u32 R; R * (w, x, y, z) float32      rotation per frame
    u32 T; T * (x, y, z)   float32      translation per frame (not used by the engine)
    u32 M; u32 V; M*V*(x, y, z) float32 morph frames (vertex positions)
`<proto>.anm` in figures.res is a nested .res archive: one entry per animation
(e.g. 'crest', 'crun01', 'udeath03'); each entry is again a .res archive with
one .anm per model PART (named like the part).  The engine requires R == T.
Playback (anmstate.cpp): frame advances by animation_fps*dt and wraps to 0.
Bone pose (figbone.cpp):
    orientation(part) = slerp(rot[prev], rot[next], frac)       (identity if no anim)
    bone_orientation  = orientation * parent.bone_orientation   (Hamilton product, lhs=own)
    bone_position     = parent.bone_position + rotate(parent.bone_orientation, own_bon_offset)
"""
import io
import math
import struct

from resfile import ResFile


class AnmError(ValueError):
    pass


class Anm:
    __slots__ = ('rotations', 'translations', 'morph_frames', 'morph_vertices', 'morphs')

    @property
    def frame_count(self):
        return len(self.rotations)


def parse_anm(data):
    n = len(data)
    if n < 16:
        raise AnmError('too short')
    pos = 0
    (r,) = struct.unpack_from('<I', data, pos); pos += 4
    if pos + 16 * r + 4 > n:
        raise AnmError('bad rotation count')
    rots = [struct.unpack_from('<4f', data, pos + 16 * i) for i in range(r)]
    pos += 16 * r
    (t,) = struct.unpack_from('<I', data, pos); pos += 4
    if pos + 12 * t + 8 > n:
        raise AnmError('bad translation count')
    trans = [struct.unpack_from('<3f', data, pos + 12 * i) for i in range(t)]
    pos += 12 * t
    m, v = struct.unpack_from('<II', data, pos); pos += 8
    morph_bytes = 12 * m * v
    if pos + morph_bytes != n:
        raise AnmError('size mismatch: %d trailing/missing bytes' % (n - pos - morph_bytes))
    a = Anm()
    a.rotations, a.translations = rots, trans
    a.morph_frames, a.morph_vertices = m, v
    a.morphs = None
    if morph_bytes:
        a.morphs = struct.unpack_from('<%df' % (3 * m * v), data, pos)
    return a


def load_animation_set(figures_res, template):
    """{animation_name: {part_name: Anm}} for `template`, or {} when the
    model has no animations. Reads lazily-parsed raw bytes first, parses each
    part on demand through AnimationSet."""
    return AnimationSet(figures_res, template)


class AnimationSet:
    def __init__(self, figures_res, template):
        self.names = []
        self._raw = {}      # anim -> {part_lower: bytes}
        self._cache = {}
        low = {n.lower(): n for n in figures_res.get_filename_list()}
        real = low.get(template.lower() + '.anm')
        if real is None:
            return
        with figures_res.open(real) as f:
            outer = ResFile(io.BytesIO(f.read()))
        for anim in outer.get_filename_list():
            with outer.open(anim) as f:
                inner = ResFile(io.BytesIO(f.read()))
            parts = {}
            for p in inner.get_filename_list():
                with inner.open(p) as f:
                    parts[p.lower()] = f.read()
            self._raw[anim.lower()] = parts
            self.names.append(anim)

    def has(self, anim):
        return anim.lower() in self._raw

    def part(self, anim, part_name):
        key = (anim.lower(), part_name.lower())
        if key in self._cache:
            return self._cache[key]
        raw = self._raw.get(anim.lower(), {}).get(part_name.lower())
        a = parse_anm(raw) if raw is not None else None
        self._cache[key] = a
        return a

    def frame_count(self, anim):
        """Frames of the animation = max over its parts."""
        parts = self._raw.get(anim.lower(), {})
        best = 0
        for p in parts:
            a = self.part(anim, p)
            if a is not None:
                best = max(best, a.frame_count)
        return best


# ---- quaternion / vector maths (same conventions as the engine) -----------

IDENTITY = (1.0, 0.0, 0.0, 0.0)


def quat_mul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw)


def quat_norm(q):
    l = math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / l for c in q)


def quat_slerp(u, a, b):
    cosom = sum(x * y for x, y in zip(a, b))
    if cosom < 0.0:
        cosom = -cosom
        b = tuple(-c for c in b)
    if cosom < 1.0 - 1e-3:
        ang = math.acos(cosom)
        inv = 1.0 / math.sin(ang)
        ka, kb = math.sin((1.0 - u) * ang) * inv, math.sin(u * ang) * inv
        return tuple(ka * x + kb * y for x, y in zip(a, b))
    return quat_norm(tuple((1.0 - u) * x + u * y for x, y in zip(a, b)))


def vec_rot(v, q):
    w, x, y, z = q
    qv = (x, y, z)
    uv = (qv[1] * v[2] - qv[2] * v[1], qv[2] * v[0] - qv[0] * v[2], qv[0] * v[1] - qv[1] * v[0])
    uuv = (qv[1] * uv[2] - qv[2] * uv[1], qv[2] * uv[0] - qv[0] * uv[2], qv[0] * uv[1] - qv[1] * uv[0])
    return tuple(v[i] + 2.0 * w * uv[i] + 2.0 * uuv[i] for i in range(3))


def part_orientation(anm, frame):
    """Interpolated own orientation of a part at (float) frame; wraps like
    the engine (frame >= count -> 0, next frame wraps to 0)."""
    if anm is None or not anm.rotations:
        return IDENTITY
    n = len(anm.rotations)
    f = frame % n if n else 0.0
    prev = int(f)
    nxt = prev + 1
    if nxt >= n:
        nxt = 0
    return quat_slerp(f - prev, anm.rotations[prev], anm.rotations[nxt])


def compute_pose(parts, parent_of, own_offset, animset, anim, frame):
    """parts: iterable of part names; parent_of: {part: parent or ''};
    own_offset: {part: (x,y,z)} bon offsets relative to the parent.
    Returns {part: (bone_position, bone_orientation)} in model space
    (Z-up, as stored in .fig). anim=None -> binding pose."""
    pose = {}

    def get(name, seen=()):
        if name in pose:
            return pose[name]
        if name in seen:
            return ((0.0, 0.0, 0.0), IDENTITY)
        own = own_offset.get(name, (0.0, 0.0, 0.0))
        ori = IDENTITY
        if anim is not None and animset is not None:
            ori = part_orientation(animset.part(anim, name), frame)
        parent = parent_of.get(name, '')
        if parent:
            ppos, pori = get(parent, seen + (name,))
            r = vec_rot(own, pori)
            pos = (ppos[0] + r[0], ppos[1] + r[1], ppos[2] + r[2])
            ori = quat_mul(ori, pori)
        else:
            pos = tuple(own)
        pose[name] = (pos, ori)
        return pose[name]

    for p in parts:
        get(p)
    return pose


def pose_to_view_matrix(pos, quat):
    """Column-major 4x4 (16 floats, for glMultMatrixf) of a model-space pose
    expressed in the viewport's axes. Models are Z-up (x, y, z); the viewport
    is Y-up and swaps y<->z, which is a reflection: a rotation (w, x, y, z)
    becomes (w, -x, -z, -y) and a point (x, y, z) becomes (x, z, y)."""
    w, x, y, z = quat
    w, x, y, z = w, -x, -z, -y
    px, py, pz = pos[0], pos[2], pos[1]
    r00 = 1 - 2 * (y * y + z * z); r01 = 2 * (x * y - z * w); r02 = 2 * (x * z + y * w)
    r10 = 2 * (x * y + z * w);     r11 = 1 - 2 * (x * x + z * z); r12 = 2 * (y * z - x * w)
    r20 = 2 * (x * z - y * w);     r21 = 2 * (y * z + x * w);     r22 = 1 - 2 * (x * x + y * y)
    return [r00, r10, r20, 0.0, r01, r11, r21, 0.0, r02, r12, r22, 0.0, px, py, pz, 1.0]
