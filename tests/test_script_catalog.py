import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'app'))
import script_catalog as S
import validator


def test_calls_counts_args_with_nesting_and_strings():
    assert S.calls('GSSetVar(0,"a,b",1)') == [('GSSetVar', 3)]
    got = dict(S.calls('Not(IsEqual(GSGetVar(0,"x"),1))'))
    assert got == {'Not': 1, 'IsEqual': 2, 'GSGetVar': 2}
    assert S.calls('DaughterBrief()') == [('DaughterBrief', 0)]


def _cat():
    cat = S.load()
    assert cat is not None, 'встроенный каталог malachite_data не найден'
    return cat


def test_quest_commands_exist_with_right_arity():
    cat = _cat()
    if cat is None:
        return
    import new_quest
    for ch in new_quest.simple_chains('q99g', 'gz1g', (10, 10)):
        for t in list(ch['check'][1]) + list(ch['action'][1]):
            for name, n in S.calls(t):
                c = cat.native.get(name.lower())
                assert c is not None, name
                assert len(c['parameters']) == n, (name, n)


def test_originals_nearly_clean():
    cat = _cat()
    g = os.environ.get('GAME_DIR')
    if cat is None or not g or not os.path.isdir(os.path.join(g, 'Maps')):
        return
    import glob
    n = 0
    for p in sorted(glob.glob(os.path.join(g, 'Maps', '*.mob'))):
        n += len(validator.validate_scripts(p, catalog=cat))
    assert n <= 3


def test_help_dialog_and_about():
    import os as _os
    _os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from script_help_dialog import ScriptHelpDialog
    from about_dialog import AboutDialog
    d = ScriptHelpDialog()
    assert d.list.count() > 250
    d.search.setText('ловуш')
    assert 0 < d.list.count() < 20
    d.search.setText('')
    items = [d.list.item(i).text() for i in range(d.list.count())]
    d.list.setCurrentRow(items.index('ActivateTrap'))
    assert 'ловушк' in d.view.toPlainText() and 'ActivateTrap(' in d.view.toPlainText()
    assert 'Samolleg' in AboutDialog().findChild(__import__('PySide6.QtWidgets', fromlist=['QTextBrowser']).QTextBrowser).toPlainText()
