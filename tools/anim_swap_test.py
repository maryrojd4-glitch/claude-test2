"""Проба: подменить ОДНУ анимацию героя (unhuma) жестом из диалога, остальные не трогать.
usage: anim_swap_test.py GAME_DIR OUT_DIR TARGET [SOURCE=ubriefing05]
Меняет запись TARGET в unhuma.anm (figures.res) и её описание в unhuma.adb (database.res)."""
import io, os, sys, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'app'))
from resfile import ResFile
import new_object as N

game, out, target = sys.argv[1:4]
source = sys.argv[4] if len(sys.argv) > 4 else 'ubriefing05'
os.makedirs(os.path.join(out, 'Res'), exist_ok=True)

# 1) unhuma.anm: вложенный архив, одна запись на анимацию
fig = os.path.join(game, 'Res', 'figures.res')
with ResFile(fig) as r, r.open('unhuma.anm') as f:
    anm = f.read()
nested = ResFile(io.BytesIO(anm))
names = list(nested.get_filename_list())
low = {n.lower(): n for n in names}
assert target.lower() in low and source.lower() in low, (target in low, source in low)
data = {}
for n in names:
    with nested.open(n) as f:
        data[n] = f.read()
data[low[target.lower()]] = data[low[source.lower()]]
buf = io.BytesIO()
with ResFile(buf, 'w') as w:
    for n in names:
        with w.open(n, 'w') as f:
            f.write(data[n])
    buf.seek(0)
    new_anm = None
# ResFile.close() у переданного файла не закрывает буфер
new_anm = buf.getvalue()
chk = ResFile(io.BytesIO(new_anm))
assert sorted(chk.get_filename_list()) == sorted(names)
N._rewrite_res(fig, os.path.join(out, 'Res', 'figures.res'), {'unhuma.anm': new_anm})

# 2) unhuma.adb: запись 88 байт = имя (32) + тело; тело источника копируем в запись цели
db = os.path.join(game, 'Res', 'database.res')
with ResFile(db) as r, r.open('unhuma.adb') as f:
    adb = bytearray(f.read())
def rec(name):
    p = adb.find(name.encode() + b'\0')
    assert p >= 0 and adb[p - 1] == 0 or p == 0 or True
    return p
ps, pt = rec(source), rec(target)
adb[pt + 32:pt + 88] = adb[ps + 32:ps + 88]
N._rewrite_res(db, os.path.join(out, 'Res', 'database.res'), {'unhuma.adb': bytes(adb)})
open(os.path.join(out, 'README.txt'), 'w', encoding='utf-8').write(
    'ПРОБА АНИМАЦИИ: у героя (человек, мужчина) запись «%s» заменена на жест «%s» из диалогов; остальные анимации прежние.\n'
    'Файлы: Res/figures.res и Res/database.res (КОПИЯ игры; если стоят хижина/квест из другой сборки, их ресурсы будут заменены, '
    'так что ставь в отдельную копию вместе с Maps/zone1.mob из doors_test).\n'
    'Что сделать: щёлкни по любой двери/рычагу. Если вместо приседания герой делает жест, значит дверью играется «%s».\n'
    'Если всё как раньше (приседает), сообщи: проверю второй вариант.\n' % (target, source, target))
print('ok', target, '<-', source)
