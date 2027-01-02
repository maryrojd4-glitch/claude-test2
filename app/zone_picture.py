"""Зона по картинке «вид сверху»: текстуры земли собираются из самой картинки, рельеф и лес - по разметке.

Все точки в spec['picture'] и связанные с ним - в ПИКСЕЛЯХ картинки (x вправо, y вниз); convert() переводит
их в мировые координаты. Вокруг картинки добавляется кайма border единиц (скалы), чтобы у выходов не было
дымки края карты.

spec['picture']: {file, border, floor, water_level, water_depth, plateau: {from, to, h}}
spec['open']    [многоугольник, ...]                     - проходимые площадки
spec['corridors'] [{points, width}]                      - проходы, каньоны, тропы (ширина в пикселях)
spec['massifs']  [{at, r, h}]                            - где скалы выше (h - высота над полом)
spec['outcrops'] [{at, r, h}]                            - отдельные скалы посреди площадок
"""
import math
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import mmp_parser
import mmp_writer
import mpr_parser
from resfile import ResFile

N_ATLAS = 8
# Ячейка атласа 64x64 = зеркальная кайма 8 пикселей + видимая в игре середина 48x48 (проверено на zone1000/1001/4000)
BORDER, CORE = 8, 48
BED_COLOUR = np.array([38.0, 48, 44], np.float32)
DIRT_COLOUR = np.array([70.0, 57, 39], np.float32)
CLIFF_TILES = 16              # отдельные скальные плитки для крутых стен (последние номера атласа)
BED_TILES = 8                 # плитки дна под водой
# игра анимирует воду, перебирая плитки с этими номерами (anim_tiles зон игры: 8..15 и 16..47):
# там должны лежать кадры воды из атласа зоны-образца, а не земля - иначе река идёт квадратами
WATER_FRAMES = range(8, 48)
CLIFF_STEP = 1.1              # перепад на клетку, с которого это уже стена
CLASSES = {'grass': (0, (3, 4, 5, 6, 7)), 'ground': (1, (1,)), 'rock': (4, (48, 49)), 'water': (6, (0,))}


class Frame:
    def __init__(self, spec, base_dir):
        p = spec['picture']
        self.img = Image.open(os.path.join(base_dir, p['file'])).convert('RGB')
        nx, ny = spec['size']
        self.border = p.get('border', 32)
        self.w, self.h = nx * 32, ny * 32
        self.scale = (self.w - 2 * self.border) / self.img.width          # единиц на пиксель
        self.scale_y = (self.h - 2 * self.border) / self.img.height

    def pt(self, q):
        return [self.border + q[0] * self.scale, self.border + (self.img.height - q[1]) * self.scale_y]

    def rect(self, r):
        a, b = self.pt(r[:2]), self.pt(r[2:])
        return [round(min(a[0], b[0])), round(min(a[1], b[1])), round(max(a[0], b[0])), round(max(a[1], b[1]))]

    def padded(self, px_per_unit=4):
        """Картинка вместе с каймой (отражение краёв), строка 0 = север, px_per_unit пикселей на единицу."""
        W, H, b = self.w * px_per_unit, self.h * px_per_unit, self.border * px_per_unit
        core = np.asarray(self.img.resize((W - 2 * b, H - 2 * b), Image.LANCZOS))
        return np.pad(core, ((b, b), (b, b), (0, 0)), mode='reflect')


def convert(spec, frame):
    """Выходы, старт, лес и камни из пикселей в мировые координаты (для общих шагов zone_gen)."""
    s = dict(spec)
    s['deploy'] = frame.rect(spec['exits'][0]['deploy'])
    s['exits'] = [dict(e, remove=frame.rect(e['remove']) if e.get('remove') else None,
                    deploy=frame.rect(e['deploy'])) for e in spec['exits']]
    for key in ('forests', 'scatter'):
        s[key] = [dict(g, area=[frame.pt(q) for q in g['area']]) if 'area' in g else
                  dict(g, at=frame.pt(g['at']), r=g['r'] * frame.scale) if 'at' in g else g for g in spec.get(key, [])]
    s['objects'] = [dict(o, at=frame.pt(o['at'])) for o in spec.get('objects', [])]
    return s


def _distance(mask):
    """Расстояние (в клетках) до ближайшей True-клетки, двухпроходная «фаска»."""
    h, w = mask.shape
    d = [[0.0 if mask[y, x] else 1e9 for x in range(w)] for y in range(h)]
    for ys, xs, nb in ((range(h), range(w), ((-1, 0, 1.0), (0, -1, 1.0), (-1, -1, 1.414), (-1, 1, 1.414))),
                       (range(h - 1, -1, -1), range(w - 1, -1, -1), ((1, 0, 1.0), (0, 1, 1.0), (1, 1, 1.414), (1, -1, 1.414)))):
        for y in ys:
            row = d[y]
            for x in xs:
                v = row[x]
                for dy, dx, c in nb:
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < h and 0 <= xx < w and d[yy][xx] + c < v:
                        v = d[yy][xx] + c
                row[x] = v
    return np.array(d)


def _water_mask(img):
    """Вода - по синему цвету картинки (с очисткой одиночных точек)."""
    a = np.asarray(img, np.int16)
    m = (a[..., 2] > a[..., 0] + 22) & (a[..., 2] > a[..., 1] + 6) & (a[..., 2] > 40)
    im = Image.fromarray((m * 255).astype(np.uint8))
    im = im.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    return np.asarray(im) > 127


def _world_masks(spec, frame):
    """(проходимое, вода) - растры (h+1, w+1), строка 0 = юг."""
    W, H = frame.w + 1, frame.h + 1
    walk = Image.new('L', (W, H), 0)
    d = ImageDraw.Draw(walk)
    for poly in spec.get('open', []):
        d.polygon([tuple(frame.pt(q)) for q in poly], fill=255)
    for c in spec.get('corridors', []):
        pts = [tuple(frame.pt(q)) for q in c['points']]
        width = max(1, round(c['width'] * frame.scale))
        d.line(pts, fill=255, width=width)
        for x, y in pts:
            d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=255)
    water = Image.new('L', (W, H), 0)
    src = _water_mask(frame.img)
    core_w, core_h = frame.w - 2 * frame.border + 1, frame.h - 2 * frame.border + 1
    core = Image.fromarray((src * 255).astype(np.uint8)).resize((core_w, core_h), Image.BILINEAR)
    water.paste(core.transpose(Image.FLIP_TOP_BOTTOM), (frame.border, frame.border))
    wd = ImageDraw.Draw(water)
    for c in spec.get('water_lines', []):                      # продолжение реки за край картинки
        wd.line([tuple(frame.pt(q)) for q in c['points']], fill=255, width=max(1, round(c['width'] * frame.scale)))
    return np.array(walk) > 127, np.array(water) > 127


def landscape(spec, frame):
    """(высоты, уровень воды/NaN, маска свободных проходов) - строка 0 = юг."""
    from zone_gen import _noise, _smooth
    p = spec['picture']
    walk, water = _world_masks(spec, frame)
    h, w = walk.shape
    Y, X = np.mgrid[0:h, 0:w].astype(float)
    seed = spec.get('seed', 1)
    floor = p.get('floor', 9.0) + 0.35 * _noise((h, w), 12, seed)
    pl = p.get('plateau')
    if pl:                                                     # пол поднимается к северу
        y0, y1 = frame.pt((0, pl['from']))[1], frame.pt((0, pl['to']))[1]
        floor = floor + pl['h'] * np.clip((Y - y0) / (y1 - y0), 0, 1)

    cap = np.full((h, w), float(p.get('rock', 11.0)))
    for m in spec.get('massifs', []):
        c, r = frame.pt(m['at']), m['r'] * frame.scale
        k = _smooth(1.6 * (1 - np.hypot(X - c[0], Y - c[1]) / r))
        cap = cap * (1 - k) + m['h'] * k
    cap = cap * p.get('rock_scale', 1.0)
    d = _distance(walk)
    rough = 0.82 + 0.3 * _noise((h, w), 7, seed + 1) + 0.12 * _noise((h, w), 3, seed + 2)
    rise = np.minimum(np.maximum(d - 0.6, 0) * 2.1, cap * rough)
    # крупные складки скал - по светлоте самой картинки
    grey = Image.fromarray(np.asarray(frame.padded(1))).convert('L')
    lum = np.asarray(grey, float) - np.asarray(grey.filter(ImageFilter.GaussianBlur(7)), float)
    k = np.array([1, 4, 6, 4, 1], float) / 16  # PIL не размывает вещественные изображения
    for axis in (0, 1):
        lum = np.apply_along_axis(np.convolve, axis, lum, k, 'same')
    lum = np.asarray(Image.fromarray(lum.astype(np.float32)).resize((w, h)))[::-1]
    rise = rise + np.clip(lum / 25.0, -1, 1) * 1.6 * _smooth((d - 2) / 3.0)
    H = floor + rise
    if p.get('cliffs'):                                        # рёбра и промоины на стенах, как у скал игры
        jag = 0.9 * _noise((h, w), 4, seed + 5) + 0.6 * _noise((h, w), 2, seed + 6)
        H = H + jag * _smooth((d - 1.2) / 2.0)
    for o in spec.get('outcrops', []):
        c, r = frame.pt(o['at']), o['r'] * frame.scale
        H += o['h'] * _smooth(1.8 * (1 - np.hypot(X - c[0], Y - c[1]) / r))

    level, depth = p.get('water_level', 6.0), p.get('water_depth', 2.0)
    out = _distance(water)                                     # от воды наружу: берег - склон вниз к воде
    inner = _distance(~water)                                  # внутрь: дно
    bank = level + 0.15 + np.maximum(out - 1.0, 0) * 0.75
    H = np.where(~water, np.minimum(H, bank), H)
    H = np.where(~water, np.maximum(H, level + 0.25), H)
    H = np.where(water, level - 0.35 - (depth - 0.35) * _smooth((inner - 1) / 3.0), H)
    W = np.where(_distance(water) <= 1.5, level, np.nan)
    for o in spec.get('fords', []):                            # брод: мелко, пешком пройти можно
        c, r = frame.pt(o['at']), o['r'] * frame.scale
        H = np.where(water & (np.hypot(X - c[0], Y - c[1]) <= r), level - 0.3, H)
    H = np.clip(H, 0.3, p.get('max_z', 32.0) - 0.5)
    free = walk & ~water                                       # где не ставить деревья и камни
    if p.get('trees_on_open'):                                 # лес растёт и на площадках: свободны только тропы
        free = _world_masks(dict(spec, open=[]), frame)[0] & ~water
    return H, W, free


def _detail(res, template):
    """Мелкая фактура из плиток зоны-образца: {класс: [(64,64,3) без среднего цвета]}."""
    atlas = {}
    out = {}
    for name, (_type, indices) in CLASSES.items():
        out[name] = []
        for i in indices:
            tex = 0
            if tex not in atlas:
                with res.open('%s%03d.mmp' % (template, tex)) as f:
                    w, h, rgba = mmp_parser.parse(f.read()).rgba_mip0()
                atlas[tex] = Image.frombytes('RGBA', (w, h), rgba).convert('RGB')
            u, v = i % 8, 7 - i // 8
            patch = atlas[tex].crop((u * 64 + BORDER, v * 64 + BORDER, u * 64 + 64 - BORDER, v * 64 + 64 - BORDER))
            blur = patch.filter(ImageFilter.GaussianBlur(6))
            out[name].append(np.asarray(patch, float) - np.asarray(blur, float))
    return out


def _classify(c):
    r, g, b = c.reshape(-1, 3).mean(axis=0)
    if b > r + 16 and b > g + 4:
        return 'water'
    if g > r + 4 and g > b + 4:
        return 'grass'
    if r > b + 16:
        return 'ground'
    return 'rock'


def _soften(img, H):
    """На крутых склонах вид сверху растягивается по всей стене, и пиксельный шум снимка превращается в
    пятнистые квадраты. Там берём сглаженный цвет снимка."""
    gy, gx = np.gradient(np.asarray(H, float))
    steep = np.clip((np.hypot(gx, gy) - 0.5) / 1.0, 0, 1)[::-1]              # строка 0 = север
    th, tw = img.shape[:2]
    k = np.asarray(Image.fromarray(steep.astype(np.float32)).resize((tw, th), Image.BILINEAR))[..., None]
    soft = np.asarray(Image.fromarray(img.astype(np.uint8)).filter(ImageFilter.GaussianBlur(5)), np.float32)
    return img * (1 - 0.8 * k) + soft * 0.8 * k


def path_mask(spec, frame):
    """Только тропы (строка 0 = юг): их на земле оставляем чёткими, остальное сглаживаем."""
    return _world_masks(dict(spec, open=[]), frame)[0]


def _smooth_ground(img, paths, sigma):
    """Кроны и пятна снимка на земле не нужны (там стоят настоящие деревья), а плитками их не повторить -
    получаются квадраты. Всё, кроме троп, берём сильно сглаженным."""
    pic = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
    soft = np.asarray(pic.filter(ImageFilter.GaussianBlur(sigma)), np.float32)
    k = Image.fromarray((paths[::-1] * 255).astype(np.uint8)).resize(pic.size, Image.BILINEAR)
    k = np.asarray(k.filter(ImageFilter.GaussianBlur(9)), np.float32)[..., None] / 255.0
    k = np.clip((k - 0.5) * 2.4, 0, 1) * 0.8                  # тропа - ровная земляная полоса по середине коридора
    return soft + (DIRT_COLOUR - soft) * k


def quantize(frame, H=None, count=N_ATLAS * 64, iterations=18, seed=1, blur=0.0, cliff=None, rock=None, bed=None, paths=None, soft=0.0):
    """Клетки 2x2 единицы -> count образцов с учётом поворотов. -> (образцы (n,10,10,3), номер, поворот) по клеткам;
    ряд 0 = север. Игра показывает плитку повернутой по часовой на rot*90, поэтому клетка ищется как rot90(клетка, rot).
    Клетка берётся с полем в 1 пиксель (чтобы увеличенные плитки стыковались без швов), края клетки весят больше."""
    img = frame.padded(4).astype(np.float32)                  # 8 пикселей на клетку
    if H is not None:
        img = _soften(img, H)
    if paths is not None and soft:
        img = _smooth_ground(img, paths, soft)
    if bed is not None:                             # под водой и у кромки - один тёмный цвет дна
        k = Image.fromarray((bed[::-1] * 255).astype(np.uint8)).resize((img.shape[1], img.shape[0]), Image.BILINEAR)
        k = np.asarray(k.filter(ImageFilter.GaussianBlur(5)), np.float32)[..., None] / 255.0
        img = img + (BED_COLOUR - img) * np.clip(k * 1.6, 0, 1)
        skip = bed if cliff is None else cliff | bed
    else:
        skip = cliff
    if cliff is not None and rock is not None:      # у подножия стен пол плавно темнеет к цвету скалы - без «лесенки»
        k = Image.fromarray((cliff[::-1] * 255).astype(np.uint8)).resize((img.shape[1], img.shape[0]), Image.BILINEAR)
        k = np.asarray(k.filter(ImageFilter.GaussianBlur(6)), np.float32)[..., None] / 255.0
        img = img + (rock - img) * np.clip(k * 1.7, 0, 0.9)
    if paths is not None and soft:                  # переходы у воды и стен тоже без резких пятен
        img = np.asarray(Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
                         .filter(ImageFilter.GaussianBlur(3)), np.float32)
    if blur:                        # мелкий шум снимка не даёт повторно использовать плитки: сглаживаем
        img = np.asarray(Image.fromarray(img.astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur)), np.float32)
    th, tw = img.shape[0] // 8, img.shape[1] // 8
    big = np.pad(img, ((1, 1), (1, 1), (0, 0)), mode='edge')
    tiles = np.stack([big[y * 8:y * 8 + 10, x * 8:x * 8 + 10] for y in range(th) for x in range(tw)])
    weight = np.full((10, 10, 1), 0.3, np.float32)
    weight[1:9, 1:9] = 1.8
    weight[2:8, 2:8] = 1.0
    weight = np.broadcast_to(weight, (10, 10, 3))
    sw = np.sqrt(weight).reshape(-1)
    mean = tiles[:, 1:9, 1:9].mean(axis=(1, 2)) * 14.0         # ступенька яркости заметнее всего остального
    rots = np.stack([np.concatenate([np.rot90(tiles, k, axes=(1, 2)).reshape(len(tiles), -1) * sw, mean], axis=1)
                     for k in range(4)], axis=1).astype(np.float32)
    rng = np.random.RandomState(seed)
    if count >= 4000:
        steep = np.zeros((th, tw))
        if H is not None:
            gy, gx = np.gradient(np.asarray(H, float))
            g = Image.fromarray(np.hypot(gx, gy)[::-1].astype(np.float32))     # строка 0 = север
            steep = np.asarray(g.resize((tw, th), Image.BOX))
        return _representatives(rots, sw, count, th, tw, rng, steep.reshape(-1),
                                None if skip is None else skip[::-1].reshape(-1))
    centers = rots[rng.choice(len(tiles), count, replace=False), 0].copy()
    norm = (rots ** 2).sum(axis=2)
    for _ in range(iterations):
        which = np.zeros(len(tiles), int)
        rot = np.zeros(len(tiles), int)
        err = np.zeros(len(tiles))
        cn = (centers ** 2).sum(axis=1)
        for a in range(0, len(tiles), 2000):
            part = rots[a:a + 2000]
            d = norm[a:a + 2000, :, None] - 2 * (part.reshape(-1, part.shape[2]) @ centers.T).reshape(len(part), 4, -1) + cn
            flat = d.reshape(len(part), -1).argmin(axis=1)
            rot[a:a + 2000], which[a:a + 2000] = flat // count, flat % count
            err[a:a + 2000] = d.reshape(len(part), -1).min(axis=1)
        chosen = rots[np.arange(len(tiles)), rot]
        total = np.zeros_like(centers)
        np.add.at(total, which, chosen)
        n = np.bincount(which, minlength=count)
        centers = total / np.maximum(n, 1)[:, None]
        empty = np.flatnonzero(n == 0)
        if len(empty):                                         # пустые образцы - на самые непохожие клетки
            worst = np.argsort(err)[::-1][:len(empty)]
            centers[empty] = chosen[worst]
    return (centers[:, :300] / sw).reshape(count, 10, 10, 3), which.reshape(th, tw), rot.reshape(th, tw)


def _representatives(rots, sw, count, th, tw, rng, steep, cliff=None):
    """Когда образцов много, средние (как в k-means) только размывают снимок. Образцами берём настоящие клетки:
    сначала все пологие (по ним ходят и их видно прямо - там земля совпадает со снимком без квадратов), а остаток
    образцов отдаём самым плохо подобранным склонам."""
    n = len(rots)
    norm = (rots ** 2).sum(axis=2)

    def assign(reps):
        centers, cn = rots[reps, 0], norm[reps, 0]
        which, rot, err = np.zeros(n, int), np.zeros(n, int), np.zeros(n)
        for a in range(0, n, 512):
            part = rots[a:a + 512]
            d = norm[a:a + 512, :, None] - 2 * (part.reshape(-1, part.shape[2]) @ centers.T).reshape(len(part), 4, -1) + cn
            d = d.reshape(len(part), -1)
            flat = d.argmin(axis=1)
            rot[a:a + 512], which[a:a + 512] = flat // len(reps), flat % len(reps)
            err[a:a + 512] = d[np.arange(len(part)), flat]
        return centers, which, rot, err

    main = np.argsort(steep + rng.rand(n) * 1e-3)[:count * 4 // 5]
    _c, _w, _r, err = assign(main)
    if cliff is not None:                       # стены получат скальные плитки - образцы на них не тратим
        err = np.where(cliff, -1.0, err)
    taken = np.zeros(n, bool)
    taken[main] = True
    worst = [i for i in np.argsort(err)[::-1] if not taken[i]][:count - len(main)]
    centers, which, rot, _e = assign(np.concatenate([main, worst]).astype(int))
    return (centers[:, :300] / sw).reshape(count, 10, 10, 3), which.reshape(th, tw), rot.reshape(th, tw)


def _seamless(d, grain):
    """Фактура образца, плавно переходящая у краёв плитки в мелкое зерно: тогда соседние плитки при любом
    повороте стыкуются без видимой сетки."""
    edge = np.minimum(np.arange(CORE), np.arange(CORE)[::-1])
    w = np.clip(np.minimum.outer(edge, edge) / 14.0, 0, 1)[..., None]
    return d * w + grain * d.std() * np.sqrt(1 - w * w)


def bed_cells(H, level):
    """Клетки целиком под водой (строка 0 = юг)."""
    H = np.asarray(H, float)
    out = np.zeros((H.shape[0] // 2, H.shape[1] // 2), bool)
    for y in range(out.shape[0]):
        for x in range(out.shape[1]):
            out[y, x] = H[2 * y:2 * y + 3, 2 * x:2 * x + 3].max() < level - 0.05
    return out


def cliff_cells(H, shore=None):
    """Клетки 2x2 единицы (строка 0 = юг), которые являются стеной."""
    H = np.asarray(H, float)
    out = np.zeros((H.shape[0] // 2, H.shape[1] // 2), bool)
    slant = np.zeros_like(out)                      # пологий уступ выше берега - тоже камень
    for y in range(out.shape[0]):
        for x in range(out.shape[1]):
            c = H[2 * y:2 * y + 3, 2 * x:2 * x + 3]
            step = max(np.abs(np.diff(c, axis=0)).max(), np.abs(np.diff(c, axis=1)).max())
            out[y, x] = step >= CLIFF_STEP
            slant[y, x] = step >= 0.6 and shore is not None and c.min() > shore + 0.8
    out |= slant
    for _ in range(2):                              # маленькие островки внутри стены - тоже стена
        p = np.pad(out, 1)
        near = sum(np.roll(np.roll(p, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)
        out |= near[1:-1, 1:-1] >= 5
    return out


def cliff_cores(colour, detail, count=CLIFF_TILES, seed=11):
    """Скальные плитки одной яркости: крупные трещины и зерно, у краёв - общее зерно, поэтому любые две
    стыкуются при любом повороте без видимых квадратов."""
    rng = np.random.RandomState(seed)
    out = []
    for i in range(count):
        rock = detail[i % len(detail)] * 1.3
        bumps = _noise_tile(rng, 12) * 14 + _noise_tile(rng, 6) * 9
        grain = rng.standard_normal((CORE, CORE, 1))
        tex = _seamless(rock + bumps[..., None], grain * 0.8)
        out.append(np.clip(colour + tex, 0, 255).astype(np.uint8))
    return out


def bed_cores(count=BED_TILES, seed=17):
    """Ровное дно одного цвета с мелким зерном - сквозь воду стыки плиток не видны."""
    rng = np.random.RandomState(seed)
    return [np.clip(BED_COLOUR + rng.standard_normal((CORE, CORE, 1)) * 2.0, 0, 255).astype(np.uint8)
            for _ in range(count)]


def _noise_tile(rng, cell):
    g = rng.uniform(-1, 1, (CORE // cell + 2, CORE // cell + 2)).astype(np.float32)
    big = Image.fromarray(g).resize(((CORE // cell + 2) * cell,) * 2, Image.BICUBIC)
    return np.asarray(big)[:CORE, :CORE]


def textures(frame, textures_res, template, name, H=None, gain=1.12, n_atlas=N_ATLAS, strength=1.0, blur=0.0,
             cliffs=False, shore=None, paths=None, soft=0.0):
    """Пишет n_atlas атласов name000.. в textures.res. -> (сетка плиток [ry][tx] = (текстура, номер, поворот),
    ry = 0 - юг; типы плиток на 64*n_atlas номеров)."""
    cliff = cliff_cells(H, shore) if cliffs and H is not None else None
    bed = bed_cells(H, shore) if cliffs and H is not None and shore is not None else None
    if bed is not None:
        cliff &= ~bed
    free = [i for i in range(n_atlas * 64) if i not in WATER_FRAMES]
    count = len(free) - (CLIFF_TILES if cliff is not None else 0) - (BED_TILES if bed is not None else 0)
    stones = free[count:count + CLIFF_TILES]
    beds = free[len(free) - BED_TILES:] if bed is not None else []
    stone = None                                     # общий цвет скальных плиток (до gain)
    if cliff is not None:
        wall = np.asarray(Image.fromarray((cliff[::-1] * 255).astype(np.uint8))
                          .resize((frame.w * 2, frame.h * 2), Image.NEAREST)) > 127
        stone = (frame.padded(2)[wall].mean(axis=0) if wall.any() else np.array([80.0, 78, 70])).astype(np.float32) * 1.1
    centers, which, rot = quantize(frame, H, count=count, iterations=12, blur=blur, cliff=cliff, rock=stone, bed=bed,
                                paths=paths, soft=soft)
    types = [CLASSES['water'][0]] * (n_atlas * 64)
    with ResFile(textures_res) as res:
        detail = _detail(res, template)
        with res.open('%s000.mmp' % template) as fh:
            w, h, rgba = mmp_parser.parse(fh.read()).rgba_mip0()
    frames = Image.frombytes('RGBA', (w, h), rgba).convert('RGB').crop((0, 128, 512, 448))   # ряды номеров 8..47
    atlases = [Image.new('RGB', (512, 512)) for _ in range(n_atlas)]
    rng = np.random.RandomState(7)
    for i, c in enumerate(centers):
        cls = _classify(c[1:9, 1:9])
        if soft and cls != 'water':                  # одна фактура на всю землю, иначе соседи различаются
            cls = 'grass'
        types[free[i]] = CLASSES[cls][0]
        big = Image.fromarray(np.clip(c * gain, 0, 255).astype(np.uint8)).resize((CORE * 10 // 8, CORE * 10 // 8),
                                                                                  Image.BICUBIC)
        big = np.asarray(big.crop((CORE // 8, CORE // 8, CORE // 8 + CORE, CORE // 8 + CORE)), float)
        look, amount = {'water': ('water', 0.35), 'grass': ('grass', 0.9), 'ground': ('rock', 0.55),
                        'rock': ('rock', 0.9)}[cls]
        d = detail[look][rng.randint(len(detail[look]))]
        # на тёмных плитках фактура слабее, иначе они превращаются в рябь
        amount *= np.clip(big.mean() / 110.0, 0.45, 1.0) * strength * (1.4 if soft else 1.0)
        grain = rng.standard_normal((CORE, CORE, 1))
        core = np.clip(big + _seamless(d, grain) * amount, 0, 255).astype(np.uint8)
        tile = Image.fromarray(np.pad(core, ((BORDER, BORDER), (BORDER, BORDER), (0, 0)), mode='symmetric'))
        tex, idx = divmod(free[i], 64)
        atlases[tex].paste(tile, ((idx % 8) * 64, (7 - idx // 8) * 64))
    atlases[0].paste(frames, (0, 128))
    if cliff is not None:
        for slot, core in zip(stones, cliff_cores(stone * gain, detail['rock'])):
            tile = Image.fromarray(np.pad(core, ((BORDER, BORDER), (BORDER, BORDER), (0, 0)), mode='symmetric'))
            tex, idx = divmod(slot, 64)
            atlases[tex].paste(tile, ((idx % 8) * 64, (7 - idx // 8) * 64))
            types[slot] = CLASSES['rock'][0]
    for slot, core in zip(beds, bed_cores()):
        tile = Image.fromarray(np.pad(core, ((BORDER, BORDER), (BORDER, BORDER), (0, 0)), mode='symmetric'))
        tex, idx = divmod(slot, 64)
        atlases[tex].paste(tile, ((idx % 8) * 64, (7 - idx // 8) * 64))
        types[slot] = CLASSES['ground'][0]
    with ResFile(textures_res, 'a') as res:
        for t, atlas in enumerate(atlases):
            with res.open('%s%03d.mmp' % (name, t), 'w') as f:
                f.write(mmp_writer.write_mmp(atlas, 'dxt1'))
    th = which.shape[0]
    grid = []
    for ry in range(th):
        row = []
        for tx in range(which.shape[1]):
            slot = free[int(which[th - 1 - ry, tx])]
            row.append((slot // 64, slot % 64, int(rot[th - 1 - ry, tx])))
        grid.append(row)
    pick = np.random.RandomState(13)
    for mask, slots in ((cliff, stones), (bed, beds)):
        if mask is None:
            continue
        for ry, tx in zip(*np.nonzero(mask)):
            slot = slots[pick.randint(len(slots))]
            grid[ry][tx] = (slot // 64, slot % 64, int(pick.randint(4)))
    return grid, types


def minimap(frame):
    """Мини-карта 256x256 прямо из картинки (в мини-карте игры верх = юг)."""
    img = Image.fromarray(frame.padded(2)).transpose(Image.FLIP_TOP_BOTTOM)
    k = 256 / max(img.size)
    img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    out = Image.new('RGB', (256, 256))
    out.paste(img, (0, 0))
    return out
