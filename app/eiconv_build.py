"""build_figure() from obj_to_fig.py (rebuilds a CFigure from OBJ-style data)."""
from eiconv.figure import CFigure


def build_figure(positions, uvs, faces, header7, header8, name, open_positions=None, open_slots=(1, 2, 3, 5, 6, 7)):
    """
    Rebuilds a CFigure's geometry from parsed OBJ data, mirroring
    scene_utils.collect_mesh()'s algorithm for a morph_component_count==1
    item, adapted for OBJ input instead of a live Blender mesh.
    """
    fig = CFigure()
    fig.name = name
    fig.header[7] = header7
    fig.header[8] = header8

    # --- Vertex dedup (same purpose as collect_mesh()'s duplicate_ind) ---
    # Maps each ORIGINAL obj vertex index -> its position in the deduped
    # figure.verts[0] list. Using a dict keyed on rounded coordinates
    # instead of collect_mesh()'s O(n^2) scan, same end result, much faster.
    dedup_v_map = {}
    pos_key_to_dedup_index = {}
    first_orig = []        # deduped index -> first original index (to pick the matching 'open' position)
    for orig_idx, pos in enumerate(positions):
        key = (round(pos[0], 6), round(pos[1], 6), round(pos[2], 6))
        if key in pos_key_to_dedup_index:
            dedup_v_map[orig_idx] = pos_key_to_dedup_index[key]
        else:
            dedup_index = len(fig.verts[0])
            fig.verts[0].append(pos)
            first_orig.append(orig_idx)
            pos_key_to_dedup_index[key] = dedup_index
            dedup_v_map[orig_idx] = dedup_index

    count_vert = len(fig.verts[0])
    if count_vert == 0:
        raise ValueError('OBJ has no vertices')

    # --- min/max/center/radius (pre-padding, matches collect_mesh order) ---
    min_m = list(fig.verts[0][0])
    max_m = list(fig.verts[0][0])
    for v in fig.verts[0]:
        for xyz in range(3):
            if v[xyz] > max_m[xyz]: max_m[xyz] = v[xyz]
            if v[xyz] < min_m[xyz]: min_m[xyz] = v[xyz]
    fig.fmin.append(tuple(min_m))
    fig.fmax.append(tuple(max_m))
    fig.radius.append((sum((max_m[i] - min_m[i]) ** 2 for i in range(3)) ** 0.5) / 2)
    fig.center.append(tuple((min_m[i] + max_m[i]) * 0.5 for i in range(3)))

    # --- per-(deduped)-vertex normals: average of adjacent face normals ---
    normal_acc = [[0.0, 0.0, 0.0] for _ in range(count_vert)]

    def face_normal(p0, p1, p2):
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        return nx, ny, nz

    for face in faces:
        v_ids = [dedup_v_map[c[0]] for c in face]
        p = [fig.verts[0][i] for i in v_ids]
        nx, ny, nz = face_normal(p[0], p[1], p[2])
        for vid in v_ids:
            normal_acc[vid][0] += nx
            normal_acc[vid][1] += ny
            normal_acc[vid][2] += nz

    for acc in normal_acc:
        length = (acc[0] ** 2 + acc[1] ** 2 + acc[2] ** 2) ** 0.5
        if length > 1e-12:
            fig.normals.append((acc[0] / length, acc[1] / length, acc[2] / length, 1.0))
        else:
            fig.normals.append((0.0, 0.0, 1.0, 1.0))

    # header[5]/m_c must be set from the PRE-PADDING vertex count, matching
    # collect_mesh()'s "if count_vert != 0 and i == 0: figure.header[5] = ...; generate_m_c()"
    fig.header[5] = count_vert
    fig.generate_m_c()

    # --- pad vertices to a multiple of 4 (block size), matching collect_mesh ---
    while len(fig.verts[0]) % 4 != 0:
        fig.verts[0].append((0.0, 0.0, 0.0))
    fig.header[0] = len(fig.verts[0]) // 4

    # --- pad normals to a multiple of 4, duplicating the last one ---
    if fig.normals:
        while len(fig.normals) % 4 != 0:
            fig.normals.append(fig.normals[-1])
    fig.header[1] = len(fig.normals) // 4

    # --- UV dedup: OBJ vt list -> deduped t_coords, with an index remap ---
    dedup_vt_map = {}
    uv_key_to_dedup_index = {}
    for orig_idx, uv in enumerate(uvs):
        key = (round(uv[0], 6), round(uv[1], 6))
        if key in uv_key_to_dedup_index:
            dedup_vt_map[orig_idx] = uv_key_to_dedup_index[key]
        else:
            dedup_index = len(fig.t_coords)
            fig.t_coords.append(list(uv))
            uv_key_to_dedup_index[key] = dedup_index
            dedup_vt_map[orig_idx] = dedup_index
    fig.header[2] = len(fig.t_coords)

    # --- build unique (vertex, uv) pairs -> v_c, then indices referencing it ---
    vc_index = {}
    for face in faces:
        for v_idx, vt_idx in face:
            key = (dedup_v_map[v_idx], dedup_vt_map[vt_idx])
            if key not in vc_index:
                vc_index[key] = None  # placeholder, position assigned after sort

    # Real game files store v_c sorted by (vertex_index, uv_index) -- verified
    # against an actual extracted game .fig. Replicate that ordering (the
    # engine likely relies on it), using a plain sort instead of the addon's
    # slow bubble sort for the same end result.
    sorted_keys = sorted(vc_index.keys())
    for i, key in enumerate(sorted_keys):
        vc_index[key] = i
    fig.v_c = [list(k) for k in sorted_keys]
    fig.header[4] = len(fig.v_c)

    for face in faces:
        for v_idx, vt_idx in face:
            key = (dedup_v_map[v_idx], dedup_vt_map[vt_idx])
            fig.indicies.append(vc_index[key])
    fig.header[3] = len(fig.indicies)

    # --- single-part item: duplicate base geometry into all 8 morph slots ---
    fig.fillVertices()
    fig.fillAux()

    if open_positions is not None:
        # Morph slots: 0 and 4 stay 'closed' (= the base geometry); the slots in `open_slots` get the 'open' geometry.
        # Which complexion axis the game uses for a lever's state is not settled, so every slot that differs from 0
        # in either of the first two axes is 'open' (hedge: the door moves whichever of x / y the engine drives).
        if len(open_positions) != len(positions):
            raise ValueError('open geometry must have the same vertices as the closed one')
        op = [tuple(open_positions[first_orig[i]]) for i in range(count_vert)]
        while len(op) % 4 != 0:
            op.append((0.0, 0.0, 0.0))
        mn = [min(v[i] for v in op[:count_vert]) for i in range(3)]
        mx = [max(v[i] for v in op[:count_vert]) for i in range(3)]
        ctr = tuple((mn[i] + mx[i]) * 0.5 for i in range(3))
        rad = (sum((mx[i] - mn[i]) ** 2 for i in range(3)) ** 0.5) / 2
        fig.verts = list(fig.verts)
        for k in open_slots:
            fig.verts[k] = op
            fig.fmin[k], fig.fmax[k], fig.center[k], fig.radius[k] = tuple(mn), tuple(mx), ctr, rad

    return fig
