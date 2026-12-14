"""Этап C: скрипты кладутся в ТЕКСТОВЫЙ чанк MOB (то, что исполняет игра), а не в графовую секцию 0x1E00.
usage: probe_text.py GAME_DIR OUT_DIR
 Q99Diag  - строка в консоль + строковое событие (диагностика исполнения);
 Q99Quest - выдача ОРИГИНАЛЬНОГО квеста q1g так же, как оригинал выдаёт q0g (GSSetVarMax(0,"q.gz1g.q0g",1) и ".1")."""
import os, sys, shutil, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
import mob_script_text as T

game, out = sys.argv[1:3]
src = os.path.join(game, 'Maps', 'zone1.mob')
raw = open(src, 'rb').read()
text, _ = T.read_text(raw)
SCRIPTS = [
    ('Q99Diag', ['ConsoleString( "Q99DIAG: script from text chunk ran" ) ',
                 'SendStringEvent( 0, "Q99DIAG_event" ) ']),
    ('Q99Quest', ['GSSetVarMax( 0, "q.gz1g.q1g", 1 ) ',
                  'GSSetVarMax( 0, "q.gz1g.q1g.1", 1 ) ']),
]
new = text
for name, acts in SCRIPTS:
    prev = new
    new = T.add_script(new, name, T.one_shot(name, acts))
    T.check_added(prev, new, name)
data = T.write_text(raw, new)
# повторный разбор результата и сравнение всех остальных чанков с исходником
import mob_parser as M
a = M.parse_mob_file(src)[0][0]
os.makedirs(os.path.join(out, 'Maps'), exist_ok=True)
dst = os.path.join(out, 'Maps', 'zone1.mob')
open(dst, 'wb').write(data)
b = M.parse_mob_file(dst)[0][0]
for ca, cb in zip(a.children, b.children):
    if ca.type_id != 0xACCEECCB:
        assert (ca.name, ca.payload, len(ca.children or [])) == (cb.name, cb.payload, len(cb.children or [])), ca.name
t2, _ = T.read_text(open(dst, 'rb').read())
assert t2 == new
print('OK: добавлено %d байт, скрипты: %s' % (len(data) - len(raw), [n for n, _ in SCRIPTS]))
open(os.path.join(out, 'README.txt'), 'w', encoding='utf-8').write(
    'ЭТАП C. zone1.mob с двумя добавленными скриптами в ТЕКСТОВОМ чанке (WorldScript вызывает их при старте).\n'
    'Только Maps/zone1.mob, без database.res и texts.res. Ставить в КОПИЮ игры, начать НОВУЮ игру.\n'
    '1) Q99Diag: в консоли (тильда) строка "Q99DIAG: script from text chunk ran" и ещё одна "Unknown command" (событие Q99DIAG_event).\n'
    '2) Q99Quest: в журнале появляется оригинальный квест q1g (его текст уже есть в игре).\n'
    'Напиши, что из двух видно.\n')
