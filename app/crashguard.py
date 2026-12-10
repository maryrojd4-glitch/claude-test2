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

    # Раньше здесь подменялись статические методы QFileDialog на обёртки с options=...
    # Это и есть главный подозреваемый в падении "access violation в Garbage-collecting":
    # у PySide6 временный Qt-диалог и его Python-обёртка уничтожались сборщиком мусора
    # посреди разбора файла. Теперь подмена идёт через безопасные функции без Options()
    # и без сохранения ссылок на диалог; а сборка мусора на время загрузки отключается
    # (см. gc_paused).
    def wrap(name, kind):
        orig = getattr(QFileDialog, name)

        def f(*args, **kw):
            trace('диалог %s: открываю' % kind)
            try:
                kw['options'] = kw.get('options', QFileDialog.Option(0)) | QFileDialog.Option.DontUseNativeDialog
            except Exception:
                kw.pop('options', None)
            try:
                res = orig(*args, **kw)
            except TypeError:
                kw.pop('options', None)
                res = orig(*args, **kw)
            trace('диалог %s: выбрано %r' % (kind, res if not isinstance(res, tuple) else res[0]))
            # дать Qt полностью удалить диалог до того, как Python начнёт тяжёлую работу
            try:
                from PySide6.QtWidgets import QApplication
                from PySide6.QtCore import QEvent
                QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                QApplication.processEvents()
            except Exception:
                pass
            return res
        setattr(QFileDialog, name, staticmethod(f))

    for n, k in (('getOpenFileName', 'открыть файл'), ('getSaveFileName', 'сохранить файл'),
                 ('getExistingDirectory', 'папка'), ('getOpenFileNames', 'открыть файлы')):
        if hasattr(QFileDialog, n):
            wrap(n, k)


class gc_paused:
    """with crashguard.gc_paused(): ... — автоматическая сборка мусора выключена на время
    разбора больших файлов (тысячи мелких объектов запускают GC каждые несколько мс).
    После блока сборка включается и вызывается один раз."""
    def __enter__(self):
        import gc
        self._was = gc.isenabled()
        gc.disable()
        return self

    def __exit__(self, *a):
        import gc
        if self._was:
            gc.enable()
        return False


def setup_gc():
    """Сборку мусора ведём из основного потока Qt по таймеру, а не посреди произвольного кода."""
    import gc
    from PySide6.QtCore import QTimer, QCoreApplication
    gc.disable()
    gc.set_threshold(100000, 50, 50)

    def collect():
        try:
            gc.collect()
        except Exception:
            pass
    t = QTimer(QCoreApplication.instance())
    t.setInterval(5000)
    t.timeout.connect(collect)
    t.start()
    return t
