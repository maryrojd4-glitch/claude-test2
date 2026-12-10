"""Защита от тихих падений: (1) аппаратный OpenGL выключен — рисуем программно; (2) диалоги выбора файла — свои
(не системные: именно системный диалог Windows часто роняет программу без единой строки в логе);
(3) faulthandler пишет в файл даже падение на уровне C; (4) след действий (modmaker_trace.log) показывает,
на каком шаге всё оборвалось."""
import datetime
import faulthandler
import os
import sys

_trace_file = None
_fault_file = None


def log_dir():
    for d in (os.path.dirname(os.path.abspath(sys.argv[0])), os.path.expanduser('~'), os.getcwd()):
        try:
            t = os.path.join(d, '.w')
            open(t, 'w').close()
            os.remove(t)
            return d
        except OSError:
            continue
    return os.getcwd()


def trace(msg):
    """Одна строка в modmaker_trace.log с немедленной записью на диск."""
    global _trace_file
    try:
        if _trace_file is None:
            _trace_file = open(os.path.join(log_dir(), 'modmaker_trace.log'), 'a', encoding='utf-8', buffering=1)
            _trace_file.write('\n=== запуск %s ===\n' % datetime.datetime.now().isoformat(timespec='seconds'))
        _trace_file.write('%s %s\n' % (datetime.datetime.now().strftime('%H:%M:%S'), msg))
        _trace_file.flush()
        os.fsync(_trace_file.fileno())
    except Exception:
        pass


def early_setup():
    """До создания QApplication: программный OpenGL и faulthandler."""
    global _fault_file
    if not os.environ.get('MODMAKER_HW_GL'):
        os.environ.setdefault('QT_OPENGL', 'software')
    try:
        _fault_file = open(os.path.join(log_dir(), 'modmaker_crash.log'), 'a', buffering=1)
        _fault_file.write('\n=== запуск %s ===\n' % datetime.datetime.now().isoformat(timespec='seconds'))
        faulthandler.enable(file=_fault_file, all_threads=True)
    except Exception:
        pass
    trace('старт, QT_OPENGL=%s' % os.environ.get('QT_OPENGL'))


def late_setup():
    """После создания QApplication: свои диалоги выбора файла вместо системных."""
    from PySide6.QtCore import Qt, QCoreApplication
    from PySide6.QtWidgets import QFileDialog
    if not os.environ.get('MODMAKER_HW_GL'):
        QCoreApplication.setAttribute(Qt.AA_UseSoftwareOpenGL, True)

    def wrap(name, kind):
        orig = getattr(QFileDialog, name)

        def f(*args, **kw):
            trace('диалог %s: открываю' % kind)
            opts = kw.pop('options', QFileDialog.Options())
            kw['options'] = opts | QFileDialog.DontUseNativeDialog
            try:
                res = orig(*args, **kw)
            except TypeError:
                kw.pop('options', None)
                res = orig(*args, **kw)
            trace('диалог %s: выбрано %r' % (kind, res if not isinstance(res, tuple) else res[0]))
            return res
        setattr(QFileDialog, name, staticmethod(f))

    for n, k in (('getOpenFileName', 'открыть файл'), ('getSaveFileName', 'сохранить файл'),
                 ('getExistingDirectory', 'папка'), ('getOpenFileNames', 'открыть файлы')):
        if hasattr(QFileDialog, n):
            wrap(n, k)
