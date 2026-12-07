"""Данные для наложения AI-графа на карту: чистые функции (без OpenGL), чтобы их можно было проверить тестами.

Клетка графа = 4 игровые единицы; слой 0..7 (разные профили проходимости); у клетки 8 рёбер-стоимостей,
65535 = путь закрыт. Здесь граф превращается в массив (8, h, w, 8) со значением -1 для закрытых рёбер."""
import numpy as np

import ai_graph as A

CELL = 4.0


def to_array(g):
    """AiGraph -> int32 (8, h, w, 8), закрытое ребро = -1."""
    out = np.empty((A.LAYERS, g.h, g.w, 8), np.int32)
    for L in range(A.LAYERS):
        for y in range(g.h):
            row = g.nodes[L * g.h + y]
            out[L, y] = np.asarray(row, np.int32)
    out[out == A.BLOCKED] = -1
    return out


def from_built(built, h, w):
    """Результат ai_graph_export.build_graph -> тот же массив (нужны все 8 слоёв)."""
    out = np.full((A.LAYERS, h, w, 8), -1, np.int32)
    for L, (weights, _packed) in built.items():
        out[L] = np.asarray(weights, np.int32)
    return out


def colors_single(layer):
    """layer: (h, w, 8) -> RGBA (h, w, 4) float. Красный = клетка закрыта целиком, жёлтый = закрыта частично,
    зелёный = открыта (чем дороже путь, тем темнее)."""
    blocked = (layer < 0).sum(axis=2)
    h, w = blocked.shape
    rgba = np.zeros((h, w, 4), np.float32)
    open_cost = np.where(layer >= 0, layer, 0).sum(axis=2) / np.maximum(8 - blocked, 1)
    shade = 1.0 - np.clip(open_cost / 4000.0, 0, 0.7)
    full, part = blocked == 8, (blocked > 0) & (blocked < 8)
    rgba[..., 3] = 1.0
    rgba[..., 1] = shade
    rgba[full] = (0.9, 0.1, 0.1, 1.0)
    rgba[part] = (0.95, 0.8, 0.1, 1.0)
    return rgba


def colors_diff(a, b):
    """Различия двух слоёв (h, w, 8): прозрачно = одинаково; синий = закрыто только в первом (оригинал),
    красный = закрыто только во втором (сгенерированный), фиолетовый = закрыто по-разному в разных сторонах,
    серо-белый = закрыто одинаково, но цена открытых рёбер другая (>25%)."""
    h, w = a.shape[:2]
    rgba = np.zeros((h, w, 4), np.float32)
    only_a = ((a < 0) & (b >= 0)).any(axis=2)
    only_b = ((b < 0) & (a >= 0)).any(axis=2)
    both = (a >= 0) & (b >= 0)
    big = (both & (np.abs(a - b) > 0.25 * np.maximum(np.maximum(a, b), 1))).any(axis=2)
    rgba[big] = (0.8, 0.8, 0.8, 0.8)
    rgba[only_a] = (0.2, 0.4, 1.0, 0.9)
    rgba[only_b] = (1.0, 0.2, 0.2, 0.9)
    rgba[only_a & only_b] = (0.8, 0.2, 0.9, 0.9)
    return rgba


def stats(a, b):
    """Сводка сравнения (по слою): доли закрытых рёбер и совпадение."""
    ba, bb = a < 0, b < 0
    both_open = ~ba & ~bb
    return {
        'blocked_a': float(ba.mean()), 'blocked_b': float(bb.mean()),
        'same_blocked_state': float((ba == bb).mean()),
        'cost_close': float((np.abs(a - b)[both_open] <= 0.1 * np.maximum(np.maximum(a, b)[both_open], 1)).mean())
        if both_open.any() else 0.0,
    }
