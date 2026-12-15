import asyncio
from functools import partial
from pathlib import Path

from jety import Completer


def _apply(c, code, text):
    "Complete at | and return the edited cell."
    pos = code.index('|')
    src = code.replace('|', '')
    matches = {m.text:m for m in c.complete(src, pos)}
    item = matches[text]
    return src[:item.start] + item.text + src[item.end:]


def test_live():
    class Table:
        @property
        def total(self): raise AssertionError('completion evaluated a property')
        def __dir__(self): return [*super().__dir__(), 'virtual']
        def _ipython_key_completions_(self): return ['amount']

    ns = dict(range_ex=1, opts={'color':'red'})
    c = Completer(ns)
    assert c.complete('rang')[0].text == 'range_ex'
    ns['row'] = Table()
    assert _apply(c, 'print(row.tot|)', 'total') == 'print(row.total)'
    assert _apply(c, 'row.vi|', 'virtual') == 'row.virtual'
    assert _apply(c, "row['am|']", 'amount') == "row['amount']"
    assert _apply(c, 'opts[|', "'color'") == "opts['color'"
    assert _apply(c, "opts['co|']", 'color') == "opts['color']"


def test_call():
    def plot(data, x, y, *, label=None, color=None):
        "Draw a plot."
    c = Completer(dict(draw=partial(plot, [1, 2]), color='red'))
    params = [m.text for m in c.complete('draw(1, color="blue", ') if m.type=='param']
    assert set(params) == {'y=', 'label='}
    code = 'draw((1, 2), max(1, 3), color=color)'
    info = c.inspect(code, len(code)-1)
    assert info.active_parameter == 3
    assert info.signatures[0].parameters[3].startswith('color')
    assert info.text.startswith('draw(')
    assert 'Draw a plot.' in info.text
    c = Completer(dict(plot=plot))
    assert 'Draw a plot.' in c.inspect('plot', 2).text
    assert 'def plot(' in c.inspect('plot', detail_level=1).text


def test_signature_display():
    class Default:
        def __repr__(self):
            seen.append(True)
            return 'original'
    seen = []
    def fit(epochs:int, /, lr=Default(), *, callbacks=None) -> Default: pass
    c = Completer(dict(fit=fit))
    assert c.complete('fit')[0].signature == '(epochs, /, lr=…, *, callbacks=…)'
    assert not seen
    info = c.inspect('fit(')
    assert 'epochs: int' in info.text and 'lr=original' in info.text
    assert len(seen) == 1


def test_static_fallback():
    def root() -> Path: raise AssertionError('completion ran user code')
    c = Completer(dict(root=root, p=Path('not-read')))
    assert _apply(c, 'from sys imp|', 'import ') == 'from sys import '
    assert _apply(c, 'from datetime import timedel|', 'timedelta') == 'from datetime import timedelta'
    assert _apply(c, 'p.read_text().up|', 'upper') == 'p.read_text().upper'
    assert _apply(c, "f('🍎', root().read_text().up|)", 'upper') == "f('🍎', root().read_text().upper)"
    definition = "def draw(label: str, n: int) -> int: 'Draw a plot.'; return n\n"
    assert c.complete(definition+'draw(la')[0].text == 'label='
    info = c.inspect(definition+"draw('a', ")
    assert info.active_parameter == 1 and info.signatures[0].label.endswith(' -> int')
    assert 'Draw a plot.' in info.text
    assert 'draw' in c.inspect(definition+'draw').text
    assert not c.inspect('no_such_name_xyz').text


def test_merged_names():
    c = Completer(dict(my_value=1, range_ex=1))
    def names(src): return [m.text for m in c.complete(src)]
    matches = names("def range_local(): ...\nrang")
    assert matches.count('range') == 1 and matches[0] == 'range_ex' and 'range_local' in matches
    assert 'max_items' in names("def draw(max_items: int):\n    ma")
    assert 'math' in names("import math\nma")
    assert 'my_value' in names("dict(my_")
    assert 'my_value' in names("def foo(x): pass\nfoo(my_")
    assert 'UnicodeTranslateError' not in names("col")
    for src in ['"my_', '# my_', '"""my_', "print('my_", 'see ./']: assert not names(src)


def test_annotations():
    def paths() -> list[Path]: ...
    def path() -> 'Path': ...
    def maybe() -> Path | None: ...
    c = Completer(dict(paths=paths, path=path, maybe=maybe, Path=Path))
    for expr in ('paths()[0]', 'path()', "p = maybe()\nif p is not None:\n    p"):
        assert _apply(c, expr+'.read_te|', 'read_text') == expr+'.read_text'
    assert c.inspect("Path('.').read_text(").signatures[0].label.startswith('read_text(')


def test_concurrent_queries():
    async def run():
        c = Completer({'math_data':[]})
        code = 'def draw(x: int, y: str): ...\ndraw(1, '
        calls = [c.acomplete('import math\nma'), c.ainspect(code), c.acomplete('math_data.app')]
        names,info,attrs = await asyncio.gather(*calls)
        assert {'math_data', 'math'} <= {m.text for m in names}
        assert info.active_parameter == 1 and info.signatures[0].label.startswith('draw(')
        assert attrs[0].text == 'append'
        def edits(ms): return [(m.text,m.start,m.end) for m in ms]
        assert info.text == c.inspect(code).text
        assert edits(names) == edits(c.complete('import math\nma'))
    asyncio.run(run())
