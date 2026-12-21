"""Скрипты простого квеста «дойти до места» - в ТЕКСТОВЫЙ чанк скриптов .mob (ID_SS_TEXT 0xACCEECCB).

Именно этот чанк исполняет игра; графовая секция VSS (0x1E00) - данные редактора, игра их не выполняет
(проверено в игре 2026-12-20: скрипты из текстового чанка работают, из VSS - нет).
Схема повторяет подтверждённую в игре цепочку q99g: выдача квеста при старте (одноразовая, пока переменная <1),
затем для каждого героя проверка «подошёл к месту» -> завершение. Названия скриптов строятся из имени квеста.
Что в игре проверено: запуск скрипта из текстового чанка и выдача квеста (журнал). Остальные шаги цепочки собраны по тому же
шаблону и прошли статическую проверку; полностью в игре цепочка «выдача -> подошла -> завершён» проверяется тестом."""
import re

import mob_script_text as T


def _cap(qid):
    return qid[:1].upper() + qid[1:]


def script_names(qid):
    c = 'Qs' + _cap(qid)
    return {'give': c + 'Give', 'launch': c + 'Launch', 'reach': c + 'Reach', 'done': c + 'Done'}


def build(qid, zone, spot, radius=2.5):
    """-> список (имя, текст Script, вызывать_из_WorldScript)."""
    n = script_names(qid)
    var = 'q.%s.%s' % (zone, qid)
    x, y = spot
    return [
        (n['give'], T.one_shot(n['give'], ['GSSetVarMax( 0, "%s", 1 ) ' % var, 'GSSetVarMax( 0, "%s.1", 1 ) ' % var,
                                           '%s( this ) ' % n['launch']],
                               condition='IsLess( GSGetVar( 0, "%s" ) , 1 ) ' % var), True),
        (n['launch'], T.one_shot(n['launch'], ['For( VSS#i#val, Heroes ) ', '(', '  %s( VSS#i#val ) ' % n['reach'], ')'],
                                 condition='Not( IsEqual( GroupSize( Heroes ) , 0 )  ) '), False),
        (n['reach'], T.one_shot(n['reach'], ['GSSetVarMax( 0, "%s.1", 2 ) ' % var, 'GSSetVarMax( 0, "%s", 2 ) ' % var,
                                             '%s( this ) ' % n['done']],
                                condition='    IsLess( DistanceUnitPoint( this, %g, %g ) , %g ) ' % (x, y, radius)), False),
        (n['done'], T.one_shot(n['done'], ['QuestComplete( 0, "%s" ) ' % qid],
                               condition='    IsEqual( GSGetVar( 0, "%s" ) , 2 ) ' % var), False),
    ]


def has_quest(text, qid):
    return re.search(r'^Script %s\n' % re.escape(script_names(qid)['give']), text, re.M) is not None


def add_to_text(text, qid, zone, spot, radius=2.5):
    if has_quest(text, qid):
        raise ValueError('в скрипте уже есть квест «%s»' % qid)
    for name, body, call in build(qid, zone, spot, radius):
        text = T.add_script(text, name, body, call=call)
    return text


def add_to_mob(mob_path, out_path, qid, zone, spot, radius=2.5):
    """Читает .mob, добавляет скрипты квеста в текстовый чанк, перепроверяет чтением; пишет в out_path."""
    raw = open(mob_path, 'rb').read()
    text, _ = T.read_text(raw)
    new = add_to_text(text, qid, zone, spot, radius)
    data = T.write_text(raw, new)           # write_text сам перечитывает и сверяет
    assert T.read_text(data)[0] == new
    with open(out_path + '.tmp', 'wb') as f:
        f.write(data)
    import os
    os.replace(out_path + '.tmp', out_path)
    return [n for n, _b, _c in build(qid, zone, spot, radius)]
