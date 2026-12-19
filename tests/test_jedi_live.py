'REPL cases adapted from Jedi test_api/test_interpreter.py and test_inference/test_mixed.py. Copyright David Halter and contributors, MIT (jedi/LICENSE.txt).'

import collections, datetime, inspect, keyword, os, random, sys, time, typing, unittest.mock
from functools import partial, wraps
from multiprocessing import cpu_count

import pytest
from jety import Completer

def names(code, **ns): return {m.text for m in Completer(ns).complete(code)}

def test_live_names():
    class Empty: pass
    def func(): pass
    c = Completer(dict(Empty=Empty, variable=Empty(), func=func, keyword=keyword))
    for name,kind in [('Empty','class'), ('variable','instance'), ('func','function'), ('keyword','module')]:
        assert next(m for m in c.complete(name) if m.text==name).type == kind
    Empty.foo = 1
    assert {m.text for m in c.complete('Empty.fo')} == {'foo'}
    Empty.hidden = func
    func.__name__ = 'NOT_FINDABLE'
    Empty.NOT_FINDABLE = func
    assert c.complete('Empty.NOT_FINDA')[0].text == 'NOT_FINDABLE'

def test_interactive_class():
    Table = type('Table', (), dict(ta=1, ta1=2, __module__='__main__'))
    assert names('Table.ta', Table=Table) == {'ta','ta1'}
    assert names('row.ta', row=Table()) == {'ta','ta1'}
    assert names('class Table: ta=1; ta1=2\ndef f(x: Table):\n    x.ta') == {'ta','ta1'}

@pytest.mark.parametrize('module', [sys,time,unittest.mock])
def test_loaded_module(module): assert names('module.', module=module)

@pytest.mark.parametrize('code, expected', [
    ("join('').up", 'upper'), ("pjoin('').up", 'upper'), ("os.path.join('a').up", 'upper'),
    ('(dt - dt).tot', 'total_seconds'), ('cpu_count().bit_l', 'bit_length'), ('import multiprocessing\nmultiprocessing.cpu_count().bit_l', 'bit_length'),
    ('array[0].uppe','upper'), ('array[0].real',''), ('array[1].real','real'),
    ('array[2].upper',''), ('lst[9000].rea','real'),
    ('x[0].uppe','upper'), ('x[1337].uppe',''), ('x[""].uppe',''), ('x.appen','append'),
    ('y.add','add'), ('y[0].',''), ('z[0].uppe',''), ('z[2].append','append'),
    ('z[1].uppe','upper'), ('z[1].append',''), ('collections.deque().app','append appendleft'),
    ('deq.app','append appendleft'), ('deq.pop','pop popleft'), ('deq.pop().',''),
    ('collections.Counter("asdf").setdef','setdefault'), ('collections.Counter("asdf").pop("asdf").imag','imag'),
    ('list(collections.Counter("asdf").keys())[0].uppe','upper'), ('counter.setdefa','setdefault'),
    ('string.upper().uppe','upper'),
    ('"".upper().uppe','upper'), ('wraps.__code__.co_argc', 'co_argcount'),
    ('i = UNDEFINED; i.bit_l',''), ('i: int; i.bit_l','bit_length'), ('new = i\nnew.bit_l','bit_length'), ('new = -i\nnew.bit_l','bit_length')])
def test_live_inference(code, expected):
    ns = dict(cpu_count=cpu_count, join=os.path.join, pjoin=os.path.join, os=os, dt=datetime.datetime(2013,1,1),
        array=['haha',1], lst=[1]*10000, x=[str], y={1}, z={1:str,2:list}, collections=collections,
        deq=collections.deque([1]), counter=collections.Counter(['asdf']), string='', wraps=wraps, i=1)
    assert names(code, **ns) == set(expected.split())

def test_opaque_objects():
    class Array:
        def __bool__(self): raise ValueError('ambiguous truth value')
        def __eq__(self, other): return self
        def __repr__(self): raise ValueError('do not render')
        def something(self): pass
    a = Array()
    assert names('a.some', a=a) == {'something'}
    assert 'Array' in Completer(dict(a=a)).inspect('a').text
    assert names('d["a"].some', d={'a':a}) == {'something'}

def test_dynamic_attributes():
    class Virtual:
        def __dir__(self): return super().__dir__()+['foo','fbar']
        def __getattr__(self, key):
            if key=='foo': return self
            if key=='fbar': return ''
            raise AttributeError(key)
    c = Virtual()
    assert names('c.f', c=c) == {'foo','fbar'}
    assert {'__dir__','__class__'} <= names('c.__', c=c)
    assert not names('c.foo.uppe', c=c)

def test_descriptors_are_not_executed():
    events = []
    class Trap:
        @property
        def prop(self):
            events.append('property')
            raise ValueError
        def __getitem__(self,key):
            events.append('item')
            raise NotImplementedError
    x = Trap()
    assert names('x.pro', x=x)=={'prop'}
    assert not names('x.prop.baz', x=x)
    names('x[1].real', x=x)
    assert events==[]

class Hello: its_me = 1

class Descriptors:
    @property
    def text(self) -> str: raise AssertionError
    @property
    def string(self) -> 'str': raise AssertionError
    @property
    def item(self) -> Hello: raise AssertionError
    @property
    def forward(self) -> 'Hello': raise AssertionError
    @property
    def literal(self) -> typing.Literal['a']: raise AssertionError

@pytest.mark.parametrize('code, expected', [
    ('p.text.upp','upper'), ('p.string.upp','upper'), ('p.item.its','its_me'), ('p.forward.its','its_me'),
    ('p.literal.upp','upper')])
def test_infer_property(code,expected): assert names(code,p=Descriptors()) == {expected}

class Indexed:
    def __getitem__(self,key) -> int: raise AssertionError
    def __iter__(self) -> typing.Iterator[str]: raise AssertionError
    def __next__(self) -> float: raise AssertionError

@pytest.mark.parametrize('code, expected', [
    ('Indexed()[0].bit_le','bit_length'), ('d[0].bit_le','bit_length'), ('for x in Indexed(): x.upp','upper')])
def test_dunder_methods(code,expected): assert names(code, Indexed=Indexed, d=Indexed()) == {expected}

@pytest.mark.parametrize('expr', ['next(Indexed())', 'next(d)'])
def test_next_type(expr): assert Completer(dict(Indexed=Indexed, d=Indexed())).inspect(f'value = {expr}\nvalue').text == 'float'

class Something:
    def foo(self, other): return self

class Base:
    def wow(self) -> Something: return Something()

@pytest.mark.parametrize('code', ['Base().wow().foo', 'x.wow().foo'])
def test_method_result(code): assert names(code, Base=Base, x=Base()) == {'foo'}

def test_parameter_completion():
    def foo(bar): pass
    ns = dict(foo=foo, lambd=lambda xyz: 3)
    assert names('foo(bar', **ns) == {'bar='}
    assert names('lambd(xyz', **ns) == {'xyz='}
    def func(some_keyword_argument): pass
    func.__name__ = 'xSOMETHING'
    src = 'x(some_keyw'
    item, = Completer(dict(x=func)).complete(src)
    assert src[:item.start]+item.text+src[item.end:] == 'x(some_keyword_argument='

@pytest.mark.parametrize('code, expected', [
    ('','high= low= mode='), ('low=1, ', 'high= mode='), ('high=1, ', 'low= mode='),
    ('low=1, high=2, ', 'mode='), ('low=1, mode=2, ', 'high=')])
def test_keyword_arguments(code,expected):
    results = names('random.triangular('+code,random=random)
    assert results == set(expected.split())

def test_dynamic_signature():
    def func(foo): pass
    func.__signature__ = inspect.Signature([inspect.Parameter('bar', inspect.Parameter.KEYWORD_ONLY, default=1)])
    c = Completer(dict(func=func))
    assert c.inspect('func(').signatures[0].label=='func(*, bar=1)'
    assert 'bar=' in names('func(ba', func=func)

def test_live_annotations():
    def func(a:1, b:str, c:int=1.0) -> bytes: pass
    c = Completer(dict(func=func))
    params = c.inspect('func(').signatures[0].parameters
    assert tuple(p.label.replace(' ', '') for p in params)==('a:1','b:str','c:int=1.0')
    assert 'decode' in names('func().dec', func=func)

@pytest.mark.parametrize('args, kwargs, first', [((),{},'a'), ((1,),{},'b'), ((1,),dict(c=2),'b')])
def test_partial_signature(args,kwargs,first):
    def func(a,b,c): pass
    info = Completer(dict(f=partial(func,*args,**kwargs))).inspect('f(')
    assert info.active_parameter==0
    assert [p.label.partition('=')[0] for p in info.signatures[0].parameters] == list('abc' if first=='a' else 'bc')

@pytest.mark.parametrize('src,expected', [
    ('strs[|', ["'asdf'","'fbar'","'foo'"]), ('strs[|]', ["'asdf'","'fbar'","'foo'"]),
    ("strs['|", ["'asdf'", "'fbar'", "'foo'"]), ("strs['|]", ["'asdf'", "'fbar'", "'foo'"]),
    ('strs["|]', ['"asdf"', '"fbar"', '"foo"']), ('mixed[|', [r"'a\\sdf'",'1','1.1','None',"b'foo'"]),
    ('mixed[1|', ['1','1.1']), ('mixed[Non|',['None']), ('implicit[10|',['1000']), ('inherited["|', ['"blablu"']),
    ('d["fo|',['"foo"']), ('d["foo"]["ba|',['"bar"']), ('(d["foo"])["ba|',['"bar"']), ('((d["foo"]))["ba|',['"bar"'])])
def test_key_edits(src,expected):
    class Inherited(dict): pass
    ns = dict(strs=dict(asdf=1,foo=2,fbar=3), mixed={1:2,1.1:4,None:6,r'a\sdf':8,b'foo':9},
        implicit={1000:3}, inherited=Inherited(blablu=3), d={'foo':{'bar':1}})
    before,_,after = src.partition('|')
    prefix = before.rpartition('[')[0]+'['
    matches = Completer(ns).complete(before+after, len(before))
    if before.endswith('['): matches = [m for m in matches if m.type=='value']
    edits = {before[:m.start]+m.text+(before+after)[m.end:] for m in matches}
    assert edits == {prefix+k+after for k in expected}

@pytest.mark.parametrize('expr, member', [
    ('d[1]', 'bit_length'), ('d["asdf"]','hex'), ('d[r"asdf"]', 'hex')])
def test_inferred_dict_value(expr,member): assert member in names(expr+'.'+member, d={1:2,'asdf':1.})

@pytest.mark.parametrize('annotation, expr, member', [
    ('str', 'f()', 'upper'),
    ('typing.Tuple[int, str]', 'f()[0]', 'bit_length'), ('typing.Tuple[int, str]', 'f()[1]', 'upper'),
    ('typing.List[int]', 'f()', 'append'), ('typing.List[int]', 'f()[0]', 'bit_length'),
    ('typing.Iterator[int]', 'next(f())', 'bit_length'),
    ('typing.Union[str, int]', 'v=f()\nif not isinstance(v, int): v', 'upper'),
    ('typing.Union["str", int]', 'v=f()\nif not isinstance(v, str): v', 'bit_length'),
    ('typing.Optional[str]', 'v=f()\nif v is not None: v', 'upper')])
def test_forward_annotation(annotation,expr,member):
    def f(): pass
    f.__annotations__ = {'return':annotation}
    assert member in names(expr+'.'+member, f=f)

def test_forward_element_type():
    def f() -> 'typing.Iterable[float]': ...
    assert Completer(dict(f=f)).inspect('list(f())[0]').text == 'float'

@pytest.mark.parametrize('annotation', ['unknown', 'missing.Name', 'typing.Optional[int,str]', 'f()', 'str().upper'])
def test_unresolved_annotation(annotation):
    def f(): pass
    f.__annotations__ = {'return':annotation}
    assert not names('f().upp', f=f)

_T = typing.TypeVar('_T')
class Reader(typing.Generic[_T]):
    @classmethod
    def read(cls) -> _T: raise AssertionError
    def method(self) -> _T: raise AssertionError

class Foo(Reader[str]): pass

@pytest.mark.parametrize('code', ['Foo().method()', 'Foo.method()', 'foo.method()', 'Foo().read()', 'Foo.read()', 'foo.read()'])
def test_generic_method(code): assert names(code+'.upp', Foo=Foo, foo=Foo()) == {'upper'}

def test_star_import(): assert {'dump','dumps'} <= names('from json import *\ndum')
