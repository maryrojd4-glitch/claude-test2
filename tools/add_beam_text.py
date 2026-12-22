"""Тест «лучей» между колоннами через ТЕКСТОВЫЙ чанк zone1.mob (его исполняет игра; подтверждено 2026-12-20).
usage: add_beam_text.py GAME_DIR OUT_DIR
Часть 1 (BeamSteady, один раз при старте): 4 звена-молнии CreateLightning между обломками колонн разной ширины + голубой свет.
Часть 2 (BeamTick, пока герой рядом): луч пересоздаётся каждый такт (DeleteLightning+CreateLightning) - на случай,
если молния в игре живёт недолго. Что из этого видно в игре - НЕ проверено."""
import os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import mob_script_text as T
import mpr_parser
import terrain_edit

POINTS = [(51.6, 132.7), (57.6, 135.0), (60.6, 136.2), (62.2, 141.0), (70.5, 143.9)]
WIDTHS = [1, 2, 4, 8]
LIFT = 1.1
REF = (66.4, 142.4)     # центр второго звена для проверки расстояния героя


def scripts(game):
    mpr = mpr_parser.parse(os.path.join(game, 'Maps', 'zone1.mpr'))
    P = [(x, y, round(terrain_edit.get_height(mpr, int(round(x)), int(round(y))) + LIFT, 2)) for x, y in POINTS]
    acts = []
    for i in range(4):
        (x1, y1, z1), (x2, y2, z2) = P[i], P[i + 1]
        acts.append('CreateLightning( %d, %g, %g, %g, %g, %g, %g, %d ) ' % (9200 + i, x1, y1, z1, x2, y2, z2, WIDTHS[i]))
    for i, (x, y, z) in enumerate(P):
        acts.append('CreatePointLight( %d, %g, %g, %g, 12, 120, 160, 255 ) ' % (9300 + i, x, y, z))
    S = [('BeamSteady', T.one_shot('BeamSteady', acts), True)]
    # обновляемый луч между точками 3 и 5 (другой id), пока герой ближе 40 к центру
    (x1, y1, z1), (x2, y2, z2) = P[2], P[4]
    S.append(('BeamLaunch', T.one_shot('BeamLaunch', ['For( VSS#i#val, Heroes ) ', '(', '  BeamTick( VSS#i#val ) ', ')'],
              condition='Not( IsEqual( GroupSize( Heroes ) , 0 )  ) '), True))
    tick = ('Script BeamTick\n(\n  if\n  (\n    IsLess( DistanceUnitPoint( this, %g, %g ) , 40 ) \n  )\n  then\n  (\n'
            '    DeleteLightning( 9250 ) \n    CreateLightning( 9250, %g, %g, %g, %g, %g, %g, 3 ) \n  )\n)\n'
            % (REF[0], REF[1], x1, y1, z1 + 1.5, x2, y2, z2 + 1.5))
    S.append(('BeamTick', tick, False))
    return S


def apply(raw, game):
    text, _ = T.read_text(raw)
    new = text
    for name, body, call in scripts(game):
        new = T.add_script(new, name, body, call=name != 'BeamTick')
    # BeamLaunch вызывается из WorldScript тоже (запускает цепочку тиков для героев)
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
    print('OK', [n for n, _, _ in scripts(game)])
