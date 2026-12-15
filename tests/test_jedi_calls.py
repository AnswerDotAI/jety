"Signature help adapted from Jedi's test_api/test_call_signatures.py, test_signatures.py and test_inference/test_signature.py. Copyright David Halter and contributors, MIT (jedi/LICENSE.txt)."

import pytest
from jety import Completer

def inspect_at(src):
    before,_,after = src.partition('|')
    return Completer({}).inspect(before+after, len(before))


def active(info):
    sig = info.signatures[info.active_signature]
    i = info.active_parameter
    if i is not None and i<len(sig.parameters): return i

# Each cursor is independent. A missing active parameter differs from a missing signature.
@pytest.mark.parametrize('src, name, idx', [
    ('bool(|)', 'bool', 0),
    ('from typing import Self\nclass C:\n    def __new__(cls, b) -> Self: pass\nC(| )', 'C', 0),
    ('tuple(|a, bool(', 'tuple', 0), ('tuple(a,| bool(', 'tuple', None),
    ('tuple(a, |bool(', 'tuple', None), ('tuple(a, bool(', 'bool', 0),
    ('abs(|), ', 'abs', 0), ('abs(|bool(), , set,', 'abs', 0),
    ('abs(bool(|), , set,', 'bool', 0), ('abs(bool()|, , set,', 'abs', 0),
    ('abs(bool(),| , set,', 'abs', None),
    ('tuple(|1,\nif 2:\n def a():', 'tuple', 0), ('tuple(1,|\nif 2:\n def a():', 'tuple', None),
    ('bool().__eq__(', '__eq__', 0), ('bool(|).__eq__(', 'bool', 0),
    ('bool(int[abs(', 'abs', 0), ('bool(int[a|bs(', 'bool', 0),
    ('import time; abc = time; abc.sleep(', 'sleep', 0),
    ("def func(alpha, beta): pass\nfunc(alpha='1|01',", 'func', 0),
    ('for tuple(', 'tuple', 0), ('for s in tuple(', 'tuple', 0), ('with open(', 'open', 0),
    ('def f(a, b): pass\nf( |)', 'f', 0), ('abs( |\ndef x():\n    pass', 'abs', 0),
    ('abs((', 'abs', 0), ('abs(";', 'abs', 0), ('abs (', 'abs', 0), ('abs (";', 'abs', 0),
    ('abs (" (', 'abs', 0), ('abs (" )', 'abs', 0), ('abs(\ndef x', 'abs', 0),
    ('class B:\n    def test2(self, arg): pass\nclass A:\n    def test1(self) -> B: return B()\nA().test1().test2(', 'test2', 0),
    ('def foo():\n    return (1).conjugate(|)', 'conjugate', None),
    ('def abc(a,b): pass\ndef a(self):\n    abc(|)\nif 1: pass', 'abc', 0),
    ('import re\ndef f():\n    re.compile(|)\n    return 1', 'compile', 0),
    ("from itertools import chain as test; test(", 'test', 0),
    ("import json\ndef foo():\n    json.loads(|)\n    json.load.return_value = {'foo': [], 'bar': True}", 'loads', 0),
    ('class X: pass\nX(|)(', 'X', None),
    ('sorted([], key=a', 'sorted', 1), ('sorted([], key=', 'sorted', 1), ('sorted([], no_key=a', 'sorted', None),
    ('abs(()|\ndef foo(): pass', 'abs', 0), ('abs(chr() |\ndef foo(): pass', 'abs', 0),
    ('abs(chr()|\ndef foo(): pass', 'abs', 0), ('abs(chr(|)\ndef foo(): pass', 'chr', 0),
    ('abs(chr|()\ndef foo(): pass', 'abs', 0), ('abs(chr  ( |\nclass y: pass', 'chr', 0),
    ('abs(chr | (\nclass y: pass', 'abs', 0), ('abs(chr  |(\nclass y: pass', 'abs', 0),
    ('abs(chr  (| \nclass y: pass', 'chr', 0), ('abs(foo.bar=3|)', 'abs', 0)])
def test_call_at_cursor(src, name, idx):
    info = inspect_at(src)
    assert info.signatures and all(s.label.partition('(')[0].partition('[')[0].split('.')[-1]==name for s in info.signatures)
    assert active(info)==idx

@pytest.mark.parametrize('src', ['[abs][0](', '[abs][0](|)', '(abs)(', '(abs)(|)'])
def test_callable_expression(src):
    info = inspect_at(src)
    assert active(info)==0 and 'absolute value' in info.signatures[0].documentation.lower()

@pytest.mark.parametrize('src', [
    'abs()|, ', 'abs(), ', 'abs()|.', 'abs().', 'abs\n(', 'if (1', 'import datetime; datetime(',
    'def foo(', 'str()(', 'class X: pass\nX()(', '', 'class X:\n    @property\n    def func(',
    'def foo(*args): pass\nfoo() | # _', 'def foo(*args): pass\nfoo()  # |_'])
def test_not_a_call(src): assert not inspect_at(src).signatures

def test_ambiguous_callee(): assert len(inspect_at('if x:\n    def f(a, b): pass\nelse:\n    def f(a, b, c): pass\nf(').signatures)==2

def test_completion_between_calls():
    c = Completer({})
    assert c.inspect('open(').signatures
    assert c.complete('from datetime import ')
    assert c.inspect('open(').signatures

@pytest.mark.parametrize('args, call, idx', [
    ('a,b', 'foo(b|=3, a=4)', 1), ('a,b', 'foo(b=|3, a=4)', 1), ('a,b', 'foo(b=3, a=|4)', 0),
    ('a,b', 'foo(b|=4)', 1), ('a,b', 'foo(b=|4)', 1), ('*args', 'foo(a', 0), ('*args', 'foo(a,b', 0),
    ('**kwargs', 'foo(a=2', 0), ('**kwargs', 'foo(a=2,b=2', 0)])
def test_keyword_index(args,call,idx): assert active(inspect_at(f'def foo({args}): pass\n{call}'))==idx

@pytest.mark.parametrize('call, idx', [
    ('foo(a=2', 1), ('foo(a=2,b=2', 1), ('foo(a,b,c', 0), ('foo(a,b,c,', 0),
    ('f(1,2,3,(4,5)', 2), ('f(1,2,x=', 3), ('f(u=', 4), ('f(1,2,other=', 4), ('f(1,2,args=', 4)])
def test_live_variadics(call,idx):
    def foo(*args, **kwargs): pass
    def f(u, /, v, *args, x=1, **kwargs): pass
    info = Completer(dict(foo=foo, f=f)).inspect(call)
    assert info.active_parameter==idx

# Select actual arguments, not guesses about which keyword a partial name will become.
_decls = dict(f='u, /, v=3, *, abc, abd, xyz', g='u, /, v=3, *, abc, abd, xyz, **kwargs',
    h='u, /, v, *args, x=1, y', i='u, /, v, *args, x=1, y, **kwargs')

@pytest.mark.parametrize('ending', ['', ')'])
@pytest.mark.parametrize('call, idx', [
    ('f(', 0), ('f(a', 0), ('f(a,', 1), ('f(a,b', 1), ('f(a,b,', 2), ('f(v=', 1),
    ('f(a,b,abc=(', 2), ('f(a,b,abc=(f,1,2,3', 2), ('f(a,b,abd=', 3), ('f(a,b,xyz=', 4),
    ('g(a,b,xyz=', 4), ('g(a,b,xy=', 5), ('g(a,b,abc=1,abd=4,lala=', 5),
    ('g(a,b,kwargs=', 5), ('g(u=', 5), ('g(v=', 1),
    ('h(a,b,c', 2), ('h(a,b,c,d', 2), ('h(a,b,c,d[', 2), ('h(a,b,c,(3,', 2), ('h(u,v=', 1),
    ('h(u,*xxx', 1), ('h(u,*[]', 1), ('h(u,*', 1), ('h(u,1,**', 3), ('h(u,**y', 1),
    ('i(a,b,c,d', 2), ('i(a,b,c,d,e', 2), ('i(a,b,c,d,e=', 5), ('i(a,b,c,d,e=3', 5),
    ('i(a,b,c,d=5,x=4', 3), ('i(a,b,c,d=5,x=4,y=', 4), ('i(1, [a,b', 1), ('i((),', 1), ('i([(),', 0)])
def test_active_parameter(call,idx,ending):
    name = call[0]
    info = inspect_at(f'def {name}({_decls[name]}): pass\n{call}|{ending}')
    assert info.signatures and active(info)==idx
