"Parameter and overload cases adapted from Jedi's API and inference signature suites. Copyright David Halter and contributors, MIT (jedi/LICENSE.txt)."

import pytest
from jety import Completer

def signatures(src): return Completer({}).inspect(src).signatures

def param_names(sig): return [p.label.partition(':')[0].partition('=')[0].strip() for p in sig.parameters]

@pytest.mark.parametrize('src, wanted', [
    ('int(', [('x',), ('x','base')]), ('pow(', [('base','exp'),('base','exp','mod')]),
    ('str.endswith(', [('self','suffix','start','end')]), ('str().endswith(', [('suffix','start','end')]),
    ('import string; string.capwords(', [('s','sep')]), ('import math; math.cos(', [('x',)]),
    ('str(', [('object',),('object','encoding','errors')]), ('bytes.partition(', [('self','sep')]),
    ('bytes().partition(', [('sep',)]), ('def foo(bar): pass\nfoo(', [('bar',)]),
    ('def foo(bar): pass\nalias=foo\nalias(', [('bar',)]), ('fn = lambda x: x+1\nfn(', [('x',)]),
    ('from typing import NewType\nNewType(', [('name','tp')]), ('from typing import cast\ncast(', [('typ','val')]),
    ('import contextlib\n@contextlib.contextmanager\ndef f(x): pass\nf(', [('x',)]),
    ('from collections import namedtuple\nFoo = namedtuple("Foo","id timestamp gps_timestamp attributes")\nFoo(',
        [('id','timestamp','gps_timestamp','attributes')])])
def test_signature_parameters(src, wanted):
    sigs = signatures(src)
    assert sigs
    assert {tuple(param_names(s)) for s in sigs} <= set(wanted)

def test_int_overloads(): assert {tuple(param_names(s)) for s in signatures('int(')} == {('x',), ('x','base')}

def test_open_overloads():
    sigs = signatures('open(something,')
    assert sigs
    for sig in sigs:
        file,mode,buffering = param_names(sig)[:3]
        assert file in ('file','name') and mode=='mode' and buffering=='buffering'

@pytest.mark.parametrize('expr', ['List','Tuple','Optional','Optional[int]','Any'])
def test_not_callable_typing(expr): assert not signatures('from typing import List, Tuple, Optional, Any\n'+expr+'(')

@pytest.mark.parametrize('params, expected', [
    ('a, * args, x', 'a,*args,x'), ('a, *, x','a,*,x'), ('*,x=3,**kwargs', '*,x=3,**kwargs'),
    ('x,/,y,* ,z', 'x,/,y,*,z'), ('a, /, *, x=3, **kwargs', 'a,/,*,x=3,**kwargs'),
    ('a, b=5, c=""','a,b=5,c=""'), ('*args:int', '*args:int'), ('**kwargs: list[int]', '**kwargs:list[int]'),
    ('*,x:int=5','*,x:int=5'), ('*args,x','*args,x'), ('a: int, b: str', 'a:int,b:str')])
def test_parameter_kinds(params,expected):
    sig, = signatures(f'def f({params}): pass\nf(')
    actual = sig.label.partition('(')[2].partition(')')[0]
    assert actual.replace(' ','').replace("'",'"') == expected

_methods = """class X:
    def __init__(self, foo, bar): pass
    def __call__(self, baz): pass
    @classmethod
    def x(cls, a, b): pass
    @staticmethod
    def static(a, b): pass
"""

@pytest.mark.parametrize('call, expected', [
    ('X(', 'foo bar'), ('X.__init__(', 'self foo bar'), ('X().__init__(', 'foo bar'),
    ('X()(', 'baz'), ('X.__call__(', 'self baz'), ('X().__call__(', 'baz'),
    ('X.x(', 'a b'), ('X().x(', 'a b'), ('X.static(', 'a b'), ('X().static(', 'a b')])
def test_call_binding(call,expected):
    sig, = signatures(_methods+call)
    assert param_names(sig)==expected.split()

@pytest.mark.parametrize('call', ['foo(', 'instance.foo('])
def test_defaults(call):
    def foo(arg='bla',arg1=1): pass
    class Klass:
        def foo(self,arg='bla',arg1=1): pass
    ns = dict(foo=foo, instance=Klass())
    src = """def foo(arg='bla',arg1=1): pass
class Klass:
    def foo(self,arg='bla',arg1=1): pass
instance=Klass()
"""
    for sigs in (signatures(src+call), Completer(ns).inspect(call).signatures):
        sig, = sigs
        assert [p.label.replace(' ','').replace('"',"'") for p in sig.parameters] == ["arg='bla'",'arg1=1']

def test_partial_binding():
    from functools import partial, partialmethod
    def f(a,b,c): pass
    class X:
        def run(self,a,b,c): pass
        part = partialmethod(run,1,c=2)
    ns = dict(a=partial(f), b=partial(f,1), c=partial(f,1,c=2), x=X(), X=X)
    c = Completer(ns)
    for name,expected in [('a','a b c'), ('b','b c'), ('c','b c'), ('x.part','b c'), ('X.part','self b c')]:
        sig, = c.inspect(name+'(').signatures
        assert param_names(sig)==expected.split()
    assert '*, c=2' in c.inspect('c(').signatures[0].label

def test_public_signature():
    from functools import wraps
    def f(x:int, y:float): pass
    @wraps(f)
    def wrapper(*args, **kwargs): return f(*args, **kwargs)
    def opaque(*args, **kwargs): return f(*args, **kwargs)
    c = Completer(dict(wrapper=wrapper, opaque=opaque))
    sig, = c.inspect('wrapper(').signatures
    assert [p.label.replace(' ','') for p in sig.parameters]==['x:int','y:float']
    assert param_names(c.inspect('opaque(').signatures[0])==['*args','**kwargs']

_fields = """    name: str
    foo = 3
    blob: ClassVar[str]
    price: Final[float]
    quantity: int = 0.0
X("""
_generated = 'name price quantity'

@pytest.mark.parametrize('start, expected', [
    ('@dataclass\nclass X:',_generated), ('@dataclass(eq=True)\nclass X:',_generated),
    ('class Y:\n    y:int\n@dataclass\nclass X(Y):',_generated),
    ('@dataclass\nclass Y:\n    y:int\n    z=5\n@dataclass\nclass X(Y):','y '+_generated),
    ('@dataclass\nclass Y:\n    y:int\nclass Z(Y): z=5\n@dataclass\nclass X(Z):','y '+_generated),
    ('@dataclass(init=False)\nclass X:',''), ('@dataclass(eq=True, init=False)\nclass X:',''),
    ('@dataclass()\nclass X:\n    def __init__(self, toto:str): pass','toto')])
def test_dataclass(start,expected):
    sig, = signatures(f'from dataclasses import dataclass\nfrom typing import ClassVar, Final\n{start}\n{_fields}')
    assert param_names(sig)==expected.split()

_transform = """from typing import dataclass_transform, ClassVar, Final
@dataclass_transform()
def model(cls=None, *, init=True): pass
@dataclass_transform()
class Model:
    y:int
    z=5
@dataclass_transform()
class Meta(type):
    y:int
    z=5
"""

@pytest.mark.parametrize('start, expected', [
    ('@dataclass_transform()\nclass X:', ''), ('@dataclass_transform(eq_default=True)\nclass X:',''),
    ('class Y: y:int\n@dataclass_transform()\nclass X(Y):',''),
    ('class X(Model):',_generated), ('class X(Model, eq=True):',_generated),
    ('class X(Model, init=True):',_generated), ('class X(Model, init=False):',''),
    ('class X(Model):\n    def __init__(self, toto:str): pass','toto'),
    ('@model\nclass X:',_generated), ('@model(init=True)\nclass X:',_generated), ('@model(init=False)\nclass X:',''),
    ('@model()\nclass X:', _generated), ('class Y: y:int\n@model\nclass X(Y):',_generated),
    ('@model\nclass Y: y:int\n@model\nclass X(Y):','y '+_generated),
    ('@model\nclass Y: y:int\nclass Z(Y): z:int\n@model\nclass X(Z):', 'y '+_generated),
    ('class Y(metaclass=Meta): t:int\nclass X(Y):','t '+_generated), ('class X(metaclass=Meta, eq=True):', _generated),
    ('class X(metaclass=Meta, init=True):',_generated), ('class X(metaclass=Meta, init=False):','')])
def test_dataclass_transform(start,expected):
    sig, = signatures(_transform+start+'\n'+_fields)
    assert param_names(sig)==expected.split()

def test_transformed_field():
    src = _transform+'class X(Model): name:str\ndef f(x:X):\n    x.na'
    field, = Completer({}).complete(src)
    assert field.text=='name' and 'str' in field.signature

def test_overloads():
    result = signatures("""from typing import overload
@overload
def with_overload(x:int, y:int) -> float: ...
@overload
def with_overload(x:str, y:list[int]) -> float: ...
def with_overload(x,y): ...
with_overload(""")
    assert {tuple(p.label.replace(' ','') for p in s.parameters) for s in result} == {('x:int','y:int'),('x:str','y:list[int]')}
    assert all(s.label.endswith(' -> float') for s in result)

def test_enum_member():
    src = "from enum import Enum\nclass Planet(Enum):\n    MERCURY=(3,4)\n    def __init__(self,mass,radius): pass\nPlanet.MERCURY"
    assert not signatures(src)
