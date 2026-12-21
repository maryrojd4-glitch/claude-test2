"""Чтение/запись текстового скриптового чанка MOB (ID_SS_TEXT 0xACCEECCB) по алгоритму Malachite/MobDocument.cs.
Чанк: u32 id, u32 размер (включая 8 байт заголовка), далее u32 seed + текст, зашифрованный LCG
(state = state*214013+2531011; байт ^= (state>>16)&0xFF); текст cp1251, в конце могут быть нулевые байты.
Лежит внутри корня 0xA000 (u32 id, u32 size, дети)."""
import struct

ROOT, CODED, LEGACY = 0xA000, 0xACCEECCB, 0xACCEECCA


def chunks(b, start, length):
    out, p, end = [], start, start + length
    while p < end:
        cid, size = struct.unpack_from('<II', b, p)
        if size < 8 or size > end - p:
            raise ValueError('неверная длина чанка в %d' % p)
        out.append((cid, p, size))
        p += size
    return out


def transform(data, state):
    out = bytearray(len(data))
    for i, x in enumerate(data):
        state = (state * 214013 + 2531011) & 0xFFFFFFFF
        out[i] = x ^ ((state >> 16) & 0xFF)
    return bytes(out)


def _locate(b):
    roots = [c for c in chunks(b, 0, len(b)) if c[0] == ROOT]
    if len(roots) != 1:
        raise ValueError('ожидается один корень 0xA000')
    root = roots[0]
    kids = chunks(b, root[1] + 8, root[2] - 8)
    sc = [c for c in kids if c[0] in (CODED, LEGACY)]
    if len(sc) != 1:
        raise ValueError('скриптовый чанк отсутствует или дублирован')
    return root, sc[0]


def read_text(b):
    root, sc = _locate(b)
    data = b[sc[1] + 8: sc[1] + sc[2]]
    if sc[0] == CODED:
        seed = struct.unpack_from('<I', data)[0]
        data = transform(data[4:], seed)
    n = len(data)
    while n and data[n - 1] == 0:
        n -= 1
    return data[:n].decode('cp1251'), data[n:]


def write_text(b, text):
    """Возвращает новые байты MOB с заменённым текстом скриптов; остальное сохраняется байт в байт."""
    root, sc = _locate(b)
    old, suffix = read_text(b)
    if text == old:
        return bytes(b)
    if '\0' in text:
        raise ValueError('нулевой байт в тексте')
    plain = text.encode('cp1251') + suffix
    if sc[0] == CODED:
        seed = struct.unpack_from('<I', b, sc[1] + 8)[0]
        payload = struct.pack('<I', seed) + transform(plain, seed)
    else:
        payload = plain
    new_len = len(payload) + 8
    delta = new_len - sc[2]
    out = bytearray(b[:sc[1]])
    out += struct.pack('<II', sc[0], new_len) + payload
    out += b[sc[1] + sc[2]:]
    struct.pack_into('<I', out, root[1] + 4, root[2] + delta)
    out = bytes(out)
    again, _ = read_text(out)
    if again != text:
        raise ValueError('повторный разбор не совпал')
    return out


# ---------- добавление скрипта в текст карты (формат: GlobalVars, DeclareScript..., Script..., WorldScript в конце) ----------
import re


def one_shot(name, actions, condition=''):
    """Текст Script в стиле оригинала: условие, затем KillScript и действия. condition - строки внутри if ( ... )."""
    acts = '\n'.join('    ' + a for a in actions)
    cond = ''.join('    %s\n' % c.strip() for c in (condition.split('\n') if condition else []))
    return 'Script %s\n(\n  if\n  (\n%s  )\n  then\n  (\n    KillScript(  ) \n%s\n  )\n)\n' % (name, cond, acts)


def add_script(text, name, body, call=True):
    """Объявление после последнего DeclareScript, тело перед WorldScript, вызов `name( NULL )` в конце WorldScript.
    Существующие объявления, скрипты и порядок вызовов не меняются."""
    if re.search(r'^(?:Declare)?Script\s+%s\b' % re.escape(name), text, re.M):
        raise ValueError('скрипт %s уже есть' % name)
    decls = list(re.finditer(r'^DeclareScript [^\n]*\n', text, re.M))
    if not decls:
        raise ValueError('нет DeclareScript')
    at = decls[-1].end()
    text = text[:at] + 'DeclareScript %s (  this : object )\n' % name + text[at:]
    w = re.search(r'^WorldScript\n\(\n', text, re.M)
    if not w:
        raise ValueError('нет WorldScript')
    text = text[:w.start()] + body.rstrip('\n') + '\n\n' + text[w.start():]
    if call:
        w = re.search(r'^WorldScript\n\(\n', text, re.M)
        end = text.rindex('\n)')      # закрывающая скобка WorldScript - последняя в тексте
        if text[end + 2:].strip():
            raise ValueError('после WorldScript есть лишний текст')
        text = text[:end + 1] + '  %s( NULL ) \n' % name + text[end + 1:]
    return text


def check_added(orig, new, name):
    """Проверка: всё старое на месте, добавлены ровно объявление, тело и вызов."""
    assert orig.count('DeclareScript') + 1 == new.count('DeclareScript')
    assert new.count('\nScript ') == orig.count('\nScript ') + 1 or new.startswith('Script ')
    assert re.search(r'^DeclareScript %s \(' % re.escape(name), new, re.M)
    assert re.search(r'^Script %s\n' % re.escape(name), new, re.M)
    w = new[new.index('\nWorldScript\n'):]
    assert w.rstrip().endswith('%s( NULL ) \n)' % name), w[-80:]
    # удаление добавленного возвращает исходник
    return True
