"""Правка AI-графа (ID_AIGRAPH) кистью: «здесь идти нельзя» / «здесь можно».

Клетка графа = 4 мировые единицы, 8 исходящих рёбер (S, SW, W, NW, N, NE, E, SE; ai_graph.DELTA), 65535 = закрыто.
Закрыть клетку = закрыть её исходящие рёбра И входящие рёбра соседей к ней (иначе путь «в» клетку останется).
Открыть = открыть рёбра между клетками кисти и от них к соседям, у которых ещё есть проходы; цена ребра берётся из
образца (сгенерированный граф) или медианой открытых рёбер того же направления в слое; диагонали открываются, только
если обе соседние по сторонам клетки открыты.
Массив `val` (номера связных областей) пересчитывается (ai_graph.component_labels — совпадает с оригиналами на 99–100 %).
Позиции представителей клеток (`nib`) не трогаются: как игра отнесётся к клеткам с изменёнными рёбрами, в игре НЕ проверено."""
import ai_graph as A

DELTA = A.DELTA
OPP = tuple(DELTA.index((-dx, -dy)) for dx, dy in DELTA)       # обратное направление


def cells_in_circle(x, y, radius, w, h, cell=4.0):
    """Клетки, центр которых лежит в круге (x, y, radius) в мировых единицах -> [(cx, cy)]."""
    out = []
    x0, x1 = int((x - radius) // cell) - 1, int((x + radius) // cell) + 1
    y0, y1 = int((y - radius) // cell) - 1, int((y + radius) // cell) + 1
    for cy in range(max(0, y0), min(h - 1, y1) + 1):
        for cx in range(max(0, x0), min(w - 1, x1) + 1):
            ccx, ccy = (cx + 0.5) * cell, (cy + 0.5) * cell
            if (ccx - x) ** 2 + (ccy - y) ** 2 <= radius * radius:
                out.append((cx, cy))
    return out


def _set(g, layer, cx, cy, d, value):
    row = g.nodes[layer * g.h + cy]
    n = list(row[cx])
    n[d] = value
    row[cx] = tuple(n)


def close_cells(g, layers, cells):
    for L in layers:
        for cx, cy in cells:
            for d in range(8):
                _set(g, L, cx, cy, d, A.BLOCKED)
            for d, (dx, dy) in enumerate(DELTA):
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < g.w and 0 <= ny < g.h:
                    _set(g, L, nx, ny, OPP[d], A.BLOCKED)


def default_costs(g, layer):
    """Медианные цены открытых рёбер слоя по направлениям (если открытых нет — 64 для сторон, 90 для диагоналей)."""
    out = []
    for d in range(8):
        vals = sorted(v[d] for r in range(layer * g.h, layer * g.h + g.h) for v in g.nodes[r] if v[d] != A.BLOCKED)
        out.append(vals[len(vals) // 2] if vals else (64 if d % 2 == 0 else 90))
    return out


def open_cells(g, layers, cells, sample=None):
    """sample: необязательный массив (8, h, w, 8) (ai_overlay.from_built) с ценами образца, -1 = в образце закрыто."""
    cellset = set(cells)
    for L in layers:
        base = default_costs(g, L)

        def alive(cx, cy):
            if (cx, cy) in cellset:
                return True
            return any(v != A.BLOCKED for v in g.nodes[L * g.h + cy][cx])

        def cost(cx, cy, d):
            if sample is not None:
                v = int(sample[L, cy, cx, d])
                if v >= 0:
                    return v
            return base[d]

        for cx, cy in cells:
            for d, (dx, dy) in enumerate(DELTA):
                nx, ny = cx + dx, cy + dy
                if not (0 <= nx < g.w and 0 <= ny < g.h) or not alive(nx, ny):
                    continue
                if dx and dy and not (alive(cx + dx, cy) and alive(cx, cy + dy)):
                    continue
                _set(g, L, cx, cy, d, cost(cx, cy, d))
                _set(g, L, nx, ny, OPP[d], cost(nx, ny, OPP[d]))


def refresh_labels(g, layers):
    for L in layers:
        labels = A.component_labels(g, L)
        for y in range(g.h):
            g.val[L * g.h + y] = labels[y]
