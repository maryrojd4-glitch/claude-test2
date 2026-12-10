"""Пересобрать ID_AIGRAPH карты из её рельефа и объектов (КОПИЯ .mob, оригинал не трогается).

Записываются веса рёбер всех 8 слоёв, позиции представителей клеток и массив `val` (номера связных областей,
см. ai_graph.component_labels).
Использование: python ai_graph_export.py <game_dir> <zone> <out.mob>
"""
import os
import struct
import sys

import mob_parser as M
import mpr_parser
import ai_graph as A
import ai_graph_build as B


def build_graph(game, zone, w, h, layers=range(8)):
    mpr = mpr_parser.parse(os.path.join(game, 'Maps', zone + '.mpr'))
    prox = B.object_proxies(os.path.join(game, 'Maps', zone + '.mob'),
                            os.path.join(game, 'Res', 'figures.res'))
    tc = B.traversal_costs_from_game(os.path.join(game, 'Res', 'aiinfo.res'))
    q, qh = B.build_quality(mpr, tc, proxies=prox)
    out = {}
    for L in layers:
        costs = B.edge_costs(q[L], qh, mpr.max_z, L)
        out[L] = B.build_layer(q[L], costs, w, h)
    return out


def export(game, zone, out_path, window=None):
    """window=(x0, y0, x1, y1) — клетки графа (включительно): заменить только их, остальной граф оставить как в игре."""
    src = os.path.join(game, 'Maps', zone + '.mob')
    data = open(src, 'rb').read()
    fields = M.parse_chunks(data)
    if M.write_chunks(fields) != data:
        raise RuntimeError('исходный .mob не проходит round-trip')
    ai = [f for f in fields if f.name == 'ID_AIGRAPH'][0]
    g = A.decode(ai.payload)
    built = build_graph(game, zone, g.w, g.h)
    for L, (weights, packed) in built.items():
        for y in range(g.h):
            if window and not (window[1] <= y <= window[3]):
                continue
            r = L * g.h + y
            for x in range(g.w):
                if window and not (window[0] <= x <= window[2]):
                    continue
                g.nodes[r][x] = tuple(A.BLOCKED if int(v) < 0 else int(v) for v in weights[y, x])
            row = bytearray(struct.pack('<%dH' % (g.w // 2), *g.nib[r]))
            for x in range(g.w):
                if window and not (window[0] <= x <= window[2]):
                    continue
                row[x] = packed[(x, y)]
            g.nib[r] = struct.unpack('<%dH' % (g.w // 2), bytes(row))
    for L in built:
        labels = A.component_labels(g, L)
        for y in range(g.h):
            g.val[L * g.h + y] = labels[y]
    ai.payload = A.encode(g)
    open(out_path, 'wb').write(M.write_chunks(fields))
    ai.payload = None
    return out_path


if __name__ == '__main__':
    print(export(sys.argv[1], sys.argv[2], sys.argv[3]))
