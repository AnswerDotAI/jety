"Help and documentation adapted from Jedi's test_documentation, test_classes and test_docstring. Copyright David Halter and contributors, MIT (jedi/LICENSE.txt)."

import pytest
from jety import Completer

def help_at(src):
    before,_,after = src.partition('|')
    return Completer({}).inspect(before+after, len(before)).text

@pytest.mark.parametrize('src, fragment', [
    ('o|r','or'), ('from','import'), ('|import x','import'),
    ('import x\n|import y','import'), ('|lambda x: x','lambda'), ('assert','assert'), ('def','def'),
    ('str','Create a new string object'), ('str.strip','Return a copy of the string'), ('open','Open file'),
    ('import sys\nsys.version_info','named tuple'),
    ('def f(): "Function documentation."\nf','Function documentation.'),
    ('class C: "Class documentation."\nC','Class documentation.'),
    ('class C:\n    "Class documentation."\n    def __init__(self, foo, bar=3): pass\nC','Class documentation.'),
    ('def f(): "Original."\nx=f\n"Documentation of x."\nx','Documentation of x.'),
    ('from functools import partial\ndef foo(): "x y z"\nx=partial(foo)\nx(', 'x y z')])
def test_help(src,fragment): assert fragment.lower() in help_at(src).lower()

@pytest.mark.parametrize('src',['?', '""', '"', '', '|\n', '| ', 'f()', '(bar or baz)', 'f[3]'])
def test_no_help(src): assert not help_at(src)

@pytest.mark.parametrize('src',['()', '(1,)', '[]', '[1]'])
def test_literal_help(src): assert help_at(src)

@pytest.mark.parametrize('expr, expected', [('X.x','Yeah'), ('X().x','Yeah'), ('X.y','f g')])
def test_attribute_docs(expr,expected):
    source = """class X:
    "ha"
    x = 3
    "Yeah"
    y = 5
    "f g"
"""
    assert expected in help_at(source+expr)

@pytest.mark.parametrize('deco, typ', [('property','int'), ('property','Optional[int]'), ('property','None'), ('cached_property','None')])
def test_property_docs(deco,typ):
    source = f"""
from functools import cached_property
from typing import Optional
class Test:
    @{deco}
    def prop(self) -> {typ}:
        "Property documentation."
Test().prop"""
    assert 'Property documentation.' in help_at(source)

@pytest.mark.parametrize('expr', ['f','C().f'])
def test_docstring_decorator(expr):
    source = """from functools import wraps
def decorator(f):
    @wraps(f)
    def wrapper(*args, **kwargs): return f(*args, **kwargs)
    return wrapper
@decorator
def f(a): "Function documentation."
class C:
    @decorator
    def f(self,a): "Function documentation."
"""
    assert 'Function documentation.' in help_at(source+expr)

def test_partial_help():
    from functools import partial
    def f(x,y):
        "Decorated function."
    c = Completer(dict(bound=partial(f, 1)))
    for expr in ('bound', 'bound('): assert 'Decorated function.' in c.inspect(expr).text

@pytest.mark.parametrize('src', [
    "def f(x,y=1,z='a'): pass\nf", "def f(x,y=1,z='a'): pass\nf(", "class F:\n    def __init__(self,x,y=1,z='a'): pass\nF("])
def test_help_with_defaults(src): assert "(x,y=1,z='a')" in ''.join(help_at(src).split()).replace('"',"'")

def test_live_class_help():
    class F:
        "Class documentation."
        def __init__(self,x,y=1,z='a'): pass
    c = Completer(dict(F=F, obj=F(1)))
    assert "(x,y=1,z='a')" in ''.join(c.inspect('F').text.split())
    assert 'Class documentation.' in c.inspect('obj').text
