import asyncio, pytest, sys
from functools import partial
from pathlib import Path

from jety import Completer, analysis_source, live, shutdown, ty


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
    ns.update(paths=[Path('.')], rows={'first':ns['row']})
    ns['row'].sub = ns['paths'][0]
    assert _apply(c, 'print(row.tot|)', 'total') == 'print(row.total)'
    assert _apply(c, 'row.vi|', 'virtual') == 'row.virtual'
    assert _apply(c, 'print(row); row.vi|', 'virtual') == 'print(row); row.virtual'
    assert _apply(c, 'rows[row] = 1; row.vi|', 'virtual') == 'rows[row] = 1; row.virtual'
    assert _apply(c, 'return (row).vi|', 'virtual') == 'return (row).virtual'
    assert not live.complete(dict(aorb=ns['row']), '(a or b).vi')
    assert live.target("f(\n    (a or b).plot(") == ('(a or b).plot', [None])
    assert live.target('result = "abc".replace(') == ('"abc".replace', [None])
    assert live.target('f(f"{a};", f"{b})", f"{c},", ') == ('f', [None]*4)
    assert 'read_text' in [m.text for m in live.complete(ns, 'print(row\n    .sub.read_t')]
    assert _apply(c, '# row = 0\nrow.vi|', 'virtual') == '# row = 0\nrow.virtual'
    assert _apply(c, 'y = paths[0].read_t|', 'read_text') == 'y = paths[0].read_text'
    assert _apply(c, "f(rows['first'].sub.read_t|)", 'read_text') == "f(rows['first'].sub.read_text)"
    assert c.inspect("f(rows['first'].sub.read_text(").text.startswith("rows['first'].sub.read_text(")
    assert not c.complete('unknown(paths[0]).read_t')
    assert _apply(c, "row['am|']", 'amount') == "row['amount']"
    assert _apply(c, 'opts[|', "'color'") == "opts['color'"
    assert _apply(c, "opts['co|']", 'color') == "opts['color']"
    ns['opts'] = {1.5:0, 'red wine':1, r'C:\work':2}
    assert _apply(c, 'opts[1|.2]', '1.5') == 'opts[1.5]'
    assert _apply(c, "opts['re|d wine']", "red wine") == "opts['red wine']"
    assert _apply(c, r"opts[r'C:|']", r'C:\work') == r"opts[r'C:\work']"

    class Slotted:
        __slots__ = ('path', 'unset')
        def __getattr__(self, key): raise AssertionError('slot lookup ran __getattr__')
    s = Slotted()
    s.path = Path('.')
    ns['slotted'] = s
    assert _apply(c, 'slotted.path.read_t|', 'read_text') == 'slotted.path.read_text'
    assert c.inspect('slotted.path').text.startswith(f'slotted.path: {type(s.path).__name__}')
    assert not c.inspect('slotted.unset').text


def test_call():
    def plot(
        data, # Points to draw
        x, y, *, label=None,
        color=None, # Line colour
    ):
        "Draw a plot."
    c = Completer(dict(draw=partial(plot, [1, 2]), color='red'))
    params = [m.text for m in c.complete('draw(1, color="blue", ')]
    assert set(params) == {'y=', 'label='}
    code = 'draw((1, 2), max(1, 3), color=color)'
    info = c.inspect(code, len(code)-1)
    assert info.active_parameter == 3
    p = info.signatures[0].parameters[3]
    assert p.label=='color=None' and p.documentation=='Line colour'
    assert 'Line colour' in info.text and 'Points to draw' not in info.text
    assert info.text.startswith('draw(')
    assert 'Draw a plot.' in info.text
    c = Completer(dict(plot=plot))
    assert 'Draw a plot.' in c.inspect('plot', 2).text
    assert 'def plot(' in c.inspect('plot', detail_level=1).text
    assert {m.text for m in c.complete('plot(')} == {'data=', 'x=', 'y=', 'label=', 'color='}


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

    if sys.version_info >= (3,14):
        def load(item:Later) -> Path: ...
        c = Completer(dict(load=load))
        assert c.complete('loa')[0].signature == '(item)'
        assert 'Later' in c.inspect('load(').text
        assert _apply(c, 'load(0).read_te|', 'read_text') == 'load(0).read_text'


def test_static_fallback():
    def root() -> Path: raise AssertionError('completion ran user code')
    c = Completer(dict(root=root, p=Path('not-read')))
    assert _apply(c, 'from sys imp|', 'import ') == 'from sys import '
    assert _apply(c, 'from datetime import timedel|', 'timedelta') == 'from datetime import timedelta'
    assert _apply(c, 'p.read_text().up|', 'upper') == 'p.read_text().upper'
    assert _apply(c, "f('🍎', root().read_text().up|)", 'upper') == "f('🍎', root().read_text().upper)"
    schema = r'''from typing import TypedDict
Options = TypedDict('Options', {'color=': str})
opts: Options = ...
opts['co|']'''
    assert _apply(c, schema, 'color=') == schema.replace('co|', 'color=')
    definition = r'''def draw(label: str, n: int) -> int:
    """Draw a plot.

    Args:
        n: Number of rows.
    """
    return n'''
    definition += '\n'
    assert c.complete(definition+'draw(la')[0].text == 'label='
    assert {m.text for m in c.complete(definition+'draw(')} == {'label=', 'n='}
    info = c.inspect(definition+"draw('a', ")
    assert info.active_parameter == 1 and info.signatures[0].label.endswith(' -> int')
    assert 'Draw a plot.' in info.text
    assert info.signatures[0].parameters[1].documentation=='Number of rows.'
    assert 'draw' in c.inspect(definition+'draw').text
    assert not c.inspect('no_such_name_xyz').text


@pytest.mark.parametrize('src', [
    'def f(p: Path):\n    p.', "p = Path('.')\np.", "a, (b, p) = 1, (2, Path('.'))\np.",
    "for p in [Path('.')]:\n    p.", 'from pathlib import Path as p\np.',
    "p = Path('.')\n( # local receiver\n p ).",
    "from __future__ import annotations\np = Path('.')\np."])
def test_rebinding(src):
    c = Completer(dict(Path=Path, p='old'))
    names = {m.text for m in c.complete(src)}
    assert 'read_text' in names and 'upper' not in names
    assert 'target' in c.inspect(src+'replace(').signatures[0].label


def test_redefined_callable():
    def draw(old): "Live definition."
    c = Completer(dict(draw=draw))
    cell = 'def draw(new: int): "Local definition."\n'
    for code, arg, desc in [('', 'old', 'Live'), (cell, 'new', 'Local'), ('', 'old', 'Live')]:
        src = code+'draw('
        assert [m.text for m in c.complete(src)] == [arg+'=']
        info = c.inspect(src)
        assert info.signatures[0].parameters[0].label.startswith(arg)
        assert desc+' definition.' in info.text


def test_cell_bindings():
    c = Completer(dict(Path=Path, p='old', cast=Path('.'), path='old'))
    code = "path = Path('.')\npath"
    assert 'Path' in c.inspect(code,len(code)-2).text == c.inspect(code).text
    assert 'Path' in c.inspect("path = Path('.')", 2).text
    assert c.complete('def f(p: Path): pass\np.upp')[0].text=='upper'
    assert c.complete('a = p\ncast.read_text().upp')[0].text=='upper'
    src = "[p.read_t| for p in [Path('.')]]"
    assert _apply(c, src, 'read_text') == src.replace('read_t|', 'read_text')
    assert not c.complete(src.replace('read_t|', 'upp'), src.index('read_t|')+3)
    comp = "[p.replace( for p in [Path('.')]]"
    assert 'target' in c.inspect(comp, comp.index('(')+1).signatures[0].label
    assert _apply(c, "if [1, 2][0:1]: p = Path('.'); p.read_t|", 'read_text') == "if [1, 2][0:1]: p = Path('.'); p.read_text"

    cd = Completer(dict(d={'alpha': 1}))
    assert _apply(cd, "if d:\n    d['al|", "alpha'") == "if d:\n    d['alpha'"
    for src in ("if p:\n    p", "f(p=1)", "{p: 1}", "a = x[p:]", "if (p, 1) in items: x = 1",
        "for i in p:\n    p", "for i in items:\n    p[i] = 1"):
        assert not live.shadowed(src, 'p')


def test_analysis_source():
    header = '"a\u2028b"\nfrom __future__ import annotations\n'
    code = header + '# torch\n"pd"\np.read_t'
    source,pos = analysis_source(dict(p=Path('.'), torch=3, pd=4), code, len(code))
    assert source.startswith(header)
    assert 'torch =' not in source and 'pd =' not in source
    assert source[:pos].endswith('p.read_t')
    semi = 'from __future__ import annotations; p.read_t'
    source,pos = analysis_source(dict(p=Path('.')), semi, len(semi))
    assert source.startswith('from __future__ import annotations;') and source[pos-len('p.read_t'):pos]=='p.read_t'
    assert '\np.read_t' in source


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

    ns = dict(paths=[], by_name={}, __annotations__=dict(paths=list[Path], by_name=dict[str, Path]))
    c = Completer(ns)
    assert c.complete('for p in paths:\n    p.read_t')[0].text=='read_text'
    assert c.complete("by_name['a'].read_t")[0].text=='read_text'
    ns['paths'] = 'oops'
    assert c.complete('p = paths\np.upp')[0].text=='upper'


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


def test_ty_fallback():
    with pytest.raises(TimeoutError): ty.query('hover', 'x', 1, timeout=0)
    c = Completer(dict(range_ex=1), timeout=0)
    assert c.complete('rang')[0].text == 'range_ex'
    assert asyncio.run(c.acomplete('rang'))[0].text == 'range_ex'
    assert 'dict' in c.inspect('dict(').text
    assert not c.inspect('no_such_name_xyz').text


def test_without_ty(monkeypatch):
    shutdown()
    monkeypatch.setitem(sys.modules, 'ty', None)
    assert not ty.available()
    ns = dict(p=Path('not-read'))
    c = Completer(ns)
    assert _apply(c, "p = Path('sub')\np.read_t|", 'read_text') == "p = Path('sub')\np.read_text"
    assert 'read_text' in [m.text for m in live.complete(ns, "p = Path('sub')\np.read_t")]
    assert c.complete('from pathlib import Pa') == []
    assert asyncio.run(c.acomplete('p.read_text().upp')) == []
    assert not c.inspect('def f(): pass\nf(').text
    shutdown()
