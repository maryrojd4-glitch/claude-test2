"""Тест трёх видов «луча» между обломками колонн zone1 через ТЕКСТОВЫЙ чанк (его исполняет игра, подтверждено 2026-12-20).
usage: add_beam_text.py GAME_DIR OUT_DIR
 A (P3->P4): цепочка коротких молний (CreateLightning, звенья ~1.5; последний параметр - ИНТЕНСИВНОСТЬ, не ширина) - почти прямая нить;
 B (P0->P1 и P1->P2): ряд источников частиц + точечные огни каждые ~1 ед. - ровный пунктирный луч (два вида эффекта);
 C (P2->P3): один источник частиц с огнём бегает туда-обратно (MoveParticleSource/MovePointLight, 20 циклов, потом заканчивается).
В игре ничего из этого НЕ проверено."""
import math, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import mob_script_text as T
import mpr_parser
import terrain_edit

POINTS = [(51.6, 132.7), (57.6, 135.0), (60.6, 136.2), (62.2, 141.0), (70.5, 143.9)]
LIFT = 1.1
SEG = 1.5
INTENSITY = 6
CYCLES = 20
LEG = 25          # такт = 1/15 c


def _pts(game):
    mpr = mpr_parser.parse(os.path.join(game, 'Maps', 'zone1.mpr'))
    return [(x, y, round(terrain_edit.get_height(mpr, int(round(x)), int(round(y))) + LIFT, 2)) for x, y in POINTS]


def _line(a, b, step):
    n = max(1, int(round(math.dist(a[:2], b[:2]) / step)))
    return [tuple(round(a[k] + (b[k] - a[k]) * i / n, 2) for k in range(3)) for i in range(n + 1)]


def scripts(game):
    P = _pts(game)
    S = []
    # A
    acts = []
    pts = _line(P[3], P[4], SEG)
    for i in range(len(pts) - 1):
        (x1, y1, z1), (x2, y2, z2) = pts[i], pts[i + 1]
        acts.append('CreateLightning( %d, %g, %g, %g, %g, %g, %g, %d ) ' % (9400 + i, x1, y1, z1, x2, y2, z2, INTENSITY))
    S.append(('BeamA', T.one_shot('BeamA', acts)))
    # B
    acts = []
    n = 0
    for (a, b, name) in ((P[0], P[1], 'PortalStar'), (P[1], P[2], 'Fireblast')):
        for k, (x, y, z) in enumerate(_line(a, b, 1.0)):
            acts.append('CreateParticleSource( %d, %g, %g, %g, 0.3, "%s" ) ' % (9500 + n, x, y, z, name))
            if k % 2 == 0:
                acts.append('CreatePointLight( %d, %g, %g, %g, 4, 120, 160, 255 ) ' % (9600 + n, x, y, z))
            n += 1
    S.append(('BeamB', T.one_shot('BeamB', acts)))
    # C
    a, b = P[2], P[3]
    acts = ['CreateParticleSource( 9700, %g, %g, %g, 0.5, "PortalStar" ) ' % a,
            'CreatePointLight( 9701, %g, %g, %g, 6, 140, 180, 255 ) ' % a]
    for c in range(CYCLES):
        for (x, y, z) in (b, a):
            acts.append('MoveParticleSource( 9700, %g, %g, %g, %d, 0 ) ' % (x, y, z, LEG))
            acts.append('MovePointLight( 9701, %g, %g, %g, %d, 0 ) ' % (x, y, z, LEG))
            acts.append('Sleep( %d ) ' % LEG)
    S.append(('BeamC', T.one_shot('BeamC', acts)))
    return S


def apply(raw, game):
    new, _ = T.read_text(raw)
    for name, body in scripts(game):
        new = T.add_script(new, name, body, call=True)
    return T.write_text(raw, new), new


if __name__ == '__main__':
    game, out = sys.argv[1:3]
    os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
    mob = os.path.join(out, 'Maps', 'zone1.mob')
    if not os.path.exists(mob):
        shutil.copy(os.path.join(game, 'Maps', 'zone1.mob'), mob)
    data, new = apply(open(mob, 'rb').read(), game)
    open(mob + '.tmp', 'wb').write(data)
    os.replace(mob + '.tmp', mob)
    assert T.read_text(open(mob, 'rb').read())[0] == new
    print('OK', [n for n, _ in scripts(game)])
