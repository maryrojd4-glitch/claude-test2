"""Скрипты квеста q99g и свечения колонны - в ТЕКСТОВЫЙ чанк zone1.mob (его исполняет игра; подтверждено в игре 2026-12-20).
usage: add_text_scripts.py OUT_DIR   (zone1.mob уже собран остальными инструментами; этот запускать ПОСЛЕДНИМ)"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import mob_script_text as T

QID, ZONE = 'q99g', 'gz1g'
VAR = 'q.%s.%s' % (ZONE, QID)
COLUMN = (60.6, 136.2)
GROUND = 11.92          # высота земли у колонны (terrain_edit.get_height по zone1.mpr); z света/частиц - абсолютный
PT2 = (75.0, 139.0)


def step(name, cond, acts, nxt=None):
    """Проверка, которая ждёт условия (без KillScript, пока оно ложно), как оригинальные VCheck."""
    body = list(acts) + (['%s( this ) ' % nxt] if nxt else [])
    return T.one_shot(name, body, condition=cond)


def scripts():
    S = []
    # старт: выдать квест и запустить проверки для каждого героя (как оригинальный VTriger#0#13)
    S.append(('Q99Quest', T.one_shot('Q99Quest', [
        'GSSetVarMax( 0, "%s", 1 ) ' % VAR, 'GSSetVarMax( 0, "%s.1", 1 ) ' % VAR, 'Q99Launch( this ) '],
        condition='IsLess( GSGetVar( 0, "%s" ) , 1 ) ' % VAR)))
    # Heroes может быть пуст в первые мгновения - ждём, пока в группе появится герой
    S.append(('Q99Launch', T.one_shot('Q99Launch', [
        'For( VSS#i#val, Heroes ) ', '(', '  Q99Step1( VSS#i#val ) ', ')'],
        condition='Not( IsEqual( GroupSize( Heroes ) , 0 )  ) ')))
    S.append(('Q99Step1', step('Q99Step1', '    IsLess( DistanceUnitPoint( this, %g, %g ) , 6 ) ' % COLUMN,
                               ['GSSetVarMax( 0, "%s.1", 2 ) ' % VAR, 'GSSetVarMax( 0, "%s.2", 1 ) ' % VAR], 'Q99Step2')))
    S.append(('Q99Step2', step('Q99Step2', '    IsLess( DistanceUnitPoint( this, %g, %g ) , 4 ) ' % PT2,
                               ['GSSetVarMax( 0, "%s.2", 2 ) ' % VAR, 'GSSetVarMax( 0, "%s", 2 ) ' % VAR], 'Q99Done')))
    S.append(('Q99Done', step('Q99Done', '    IsEqual( GSGetVar( 0, "%s" ) , 2 ) ' % VAR,
                              ['QuestComplete( 0, "%s" ) ' % QID])))
    # свечение колонны: свет и частицы создаются один раз при старте карты (z абсолютный: земля + высота)
    x, y = COLUMN
    acts = ['CreatePointLight( 9500, %g, %g, %g, 15, 70, 140, 255 ) ' % (x, y, GROUND + 2.0),
            'CreatePointLight( 9501, %g, %g, %g, 8, 150, 200, 255 ) ' % (x, y, GROUND + 0.8)]
    for pid, dz, nm, r in ((9510, 0.3, 'portal', 1), (9511, 1.2, 'portalstar', 1), (9512, 2.2, 'teleport', 1), (9513, 3.2, 'transform', 1)):
        acts.append('CreateParticleSource( %d, %g, %g, %g, %g, "%s" ) ' % (pid, x, y, GROUND + dz, r, nm))
    S.append(('Q99Glow', T.one_shot('Q99Glow', acts)))
    return S


def apply(raw):
    text, _ = T.read_text(raw)
    new = text
    for name, body in scripts():
        prev = new
        new = T.add_script(new, name, body, call=name in ('Q99Quest', 'Q99Glow'))
        # (Step1/2/Done запускаются цепочкой; их вызова из WorldScript нет, но объявление и тело нужны)
    return T.write_text(raw, new), new


if __name__ == '__main__':
    mob = os.path.join(sys.argv[1], 'Maps', 'zone1.mob')
    raw = open(mob, 'rb').read()
    data, new = apply(raw)
    open(mob + '.tmp', 'wb').write(data)
    os.replace(mob + '.tmp', mob)
    assert T.read_text(open(mob, 'rb').read())[0] == new
    print('OK скрипты добавлены:', [n for n, _ in scripts()])
