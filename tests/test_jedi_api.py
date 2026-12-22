"Completion and inspection examples from Jedi's test_api, test_parso_integration and test_inference. Copyright David Halter and contributors, MIT (jedi/LICENSE.txt)."

import pytest
from jety import Completer

def complete(src):
    before,_,after = src.partition('|')
    return Completer({}).complete(before+after,len(before))

def names(src): return {m.text.rstrip() for m in complete(src)}

@pytest.mark.parametrize('src, expected', [
    ('if 1:\nisinstanc', 'isinstance'), ('if 1:\n pass\n', 'if elif'), ('import os; os.P_', 'P_NOWAIT'),
    ('if IndentationErr', 'IndentationError'), ('from typing import Generator\ndef abc() -> Generator[int, None, None]:\n    yield 1\nabc().', 'send'),
    ('with open("data") as foo: foo.|\na', 'closed'), ('with open("data") as f:\n    try:\n        f.', 'closed'),
    ('def func(foo_value):\n str(foo_valu','foo_value'),
    ('def func(foo_value):\n func(foo_valu','foo_value foo_value='),
    ('def func(arg: int): ...\nfunc(arg','arg='), ('str. ', 'strip'), ('object. |\n', 'mro'),
    ('import datetime; datetime.timedelta', 'timedelta'), ("author='öä'; author", 'author'),
    ('import datetime; datetime.d|\n# multi-byte comment あいうえおä','date datetime'),
    ('class Person:\n    name = "é"\nPerson().name.', 'strip'),
    ('class Person:\n    name = "e"\nPerson().name.', 'strip'),
    ('"\\n  @"\ndef bla(): pass\nbla.__na', '__name__'),
    ('str', 'str')])
def test_source_completion(src,expected): assert set(expected.split()) <= names(src)

@pytest.mark.parametrize('src, text, expected', [
    ('ret|urn ImportErr', 'return', 'return ImportErr'),
    ('f"""{\n   str.up|pe\n"""', 'upper', 'f"""{\n   str.upper\n"""'),
    ('import js|on.tool', 'json', 'import json.tool'),
    ('from os im|port path', 'import', 'from os import path'),
    ('import js|zzz', 'json', 'import json'),
    ('def f(key): pass\nf(ke|y=3)', 'key=', 'def f(key): pass\nf(key=3)'),
    ('foo=3\nasync def x():\n    hey=3\n    h|o', 'hey', 'foo=3\nasync def x():\n    hey=3\n    hey'),
    ('class X:\n    def __init__(self):\n       s|elf', 'self', 'class X:\n    def __init__(self):\n       self')])
def test_midword_edits(src,text,expected):
    m = next(m for m in complete(src) if m.text==text)
    cell = src.replace('|', '')
    assert cell[:m.start]+m.text+cell[m.end:] == expected

def test_empty_init(): assert not complete('class X(object): pass\nX(')

@pytest.mark.parametrize('src', [
    ' # Comment', 'max_attr_value = int(2) # Cast to int for spe', " # Foo|\n'asdf'", '...', 'import not_importable_file as x; x.',
    '1.e3..', '1.e-13..', '0x1..', '0b2.b', '0x.', '1j..', '4j', 'import math\nmath.og',
    'x = ur"""\n\ndef foo():\n    pass\n'])
def test_no_completions(src): assert not complete(src)

@pytest.mark.parametrize('src', ['', 'x;', '1\n', '1 i', '1\ti', '1\\\ni', 'def x():\n  |  pass'])
def test_keyword_context(src): assert 'if' in {m.text for m in complete(src) if m.type=='keyword'}

@pytest.mark.parametrize('src, member', [
    ('1..','is_integer'), ('1.0.','is_integer'), ('1.e14.','is_integer'), ('1.e-3.','is_integer'), ('9e3.','is_integer'),
    ('0x1.','bit_length'), ('0b1.','bit_length'), ('0x2e.','bit_length'), ('0xE7.','bit_length'), ('0xEa.','bit_length'),
    ('1j.', 'conjugate'), ('44.j.', 'conjugate'), ('4.0j.', 'conjugate'),
    ('(1_2_3).', 'bit_length'), ('(123_456_789).','bit_length'), ('0x3_4.', 'bit_length'), ('0b1_0.', 'bit_length'),
    ('0o1_0.', 'bit_length'), ('br"asdf".', 'decode'), ('rb"asdf".', 'decode'),
    ('f"asdf".','upper'), ('f"{asdf} ".','upper'), ('F"{asdf} ".','upper'), ('rF"{asdf} ".','upper')])
def test_literal_members(src,member): assert member in names(src)

def test_incomplete_class_edits():
    c = Completer({})
    cls = 'class Abc:\n    def abc(self): self.x=3\nclass Two(Abc):\n    def g(self):\n        self'
    extra = '\n    def h(self):\n        self.'
    for suffix in ('',extra,'.','.'+extra): assert c.complete(cls+suffix)

def test_exact_case():
    assert names("from pathlib import Path\npath=Path('hello.txt')\npat")=={'path'}
    assert names('string="hello"\nstring.upper')=={'upper'}
    assert 'BaseException' not in names('basee')

@pytest.mark.parametrize('src, member', [
    ('x = 0\na = \\\n  [1, 2, 3, (x)]\na[3]', 'bit_length'),
    ('def f() -> int:\n    x=3\n    if x:\n        def y(): return x\n    return y()\nf()', 'bit_length'),
    ('class V:\n    if 1: c=3\ndef a_func() -> int: return 1\n# comment\na_func()', 'bit_length'),
    ("statement=u'foo\\\n'; statement", 'upper'),
    ("def f(a:int) -> int: return a\nf(1)", 'bit_length'), ('def f(x:int): x', 'bit_length'),
    ('from typing import List\ndef f(a: List[int]): a', 'append'), ('from typing import Tuple\ndef f(x: Tuple[int]): x', 'count'),
    ('def f(x:str="hello"): x', 'upper'), ('def f(x:int=1, y=int): x','bit_length'),
    ('import os; os.stat(".")','st_size'), ('import sqlite3; sqlite3.connect(":memory:")','execute'),
    ('import time as dt; dt','sleep'),
    ('import multiprocessing.dummy; multiprocessing.dummy','Pool'),
    ("import re; re.sub('a','a','f')",'encode'), ("import re; re.sub(b'a',b'a',b'f')",'decode')])
def test_inferred_member(src,member): assert member in names(src+'.'+member)

def test_math_return_type(): assert Completer({}).inspect('import math; math.cos(1)').text == 'float'

@pytest.mark.parametrize('ref', ['assert 1','1','def x(): pass','1, 2',r'1\n'])
def test_invalid_annotation(ref): assert not names(f'def foo(bar: "{ref}"): bar.upp')

@pytest.mark.parametrize('src, match', [
    ('"test"\nimport ab','abc'), ('from datetime import','import'), ('import impor','importlib'),
    ('from datetime import ','timedelta'), ('import operator','operator'), ('import keyword','keyword'),
    ('\nfrom os. ', 'path'), ('\nfrom os ', 'import'), ('from os ', 'import'), ('\nfrom os im','import'),
    ('from os\\\n','import'), ('from os \\\n','import'), ('import os, s','sys'), ('import os|, s','os'),
    ('from os import path, e','environ'), ('from os import path, |e','environ'), ('from os import path|, e','path'),
    ('import os|, o','os'), ('from os import path|, p','path'), ('from os import path','path'),
    ('from os import chdir, path','path'), ('import math as os, o','os'), ('from os import chdir as path, p','path'),
    ('import abc; abc.ABCM','ABCMeta')])
def test_import(src,match): assert match in names(src)

@pytest.mark.parametrize('src, excluded', [
    ('from os import path, |e','json'),
    ('import abc; abc.ABCM','abc')])
def test_import_exclusion(src,excluded): assert excluded not in names(src)

@pytest.mark.parametrize('letters', ['name smart', ['name','smart']])
@pytest.mark.parametrize('part', ['n','s'])
def test_namedtuple(letters,part):
    from collections import namedtuple
    person = namedtuple('Person', letters)('Dave',False)
    assert {m.text for m in Completer(dict(dave=person)).complete('dave.'+part)} == {'name' if part=='n' else 'smart'}

@pytest.mark.parametrize('expr, member', [
    ('unnamed.bar', 'bit_length'), ('unnamed.baz','upper'), ('named.bar','hex'), ('named.baz','bit_length')])
def test_namedtuple_fields(expr,member):
    from collections import namedtuple
    Foo = namedtuple('Foo','bar baz')
    c = Completer(dict(named=Foo(baz=4,bar=3.), unnamed=Foo(4,'')))
    assert member in {m.text for m in c.complete(expr+'.')}

def test_nested_namedtuple():
    src = """from typing import NamedTuple
class Dataset(NamedTuple): data: str
class Datasets(NamedTuple): train: Dataset
train_x = Datasets(train=Dataset('data_value'))
train_x.train."""
    assert 'data' in names(src)

# Use the live dictionaries, not an inference about earlier mutations.
_ints = ('1','50')
_strs = ("'asdf'", "'fbar'", "'foo'")

@pytest.mark.parametrize('src, suffixes', [
    ('ints[|',_ints), ('ints[|]',_ints), ('ints[1|]',['']), ('ints[1|',['']),
    ('ints[5|]',['0']), ('ints[5|',['0']), ('ints[ 5|',['0']), ('ints [ 5|',['0']), ('ints[50|',['']),
    ('strs[|',_strs), ('strs[|]',_strs), ("strs['|",["asdf'","fbar'","foo'"]), ("strs['|]",["asdf'","fbar'","foo'"]),
    ('strs["|]',['asdf"','fbar"','foo"']), ('strs["|"]',['asdf','fbar','foo']),
    ('strs["""|]',['asdf"""','fbar"""','foo"""']), ('strs[b"|]',[]),
    ('raw[r"a|]', ['\\\\"']), ('strs[r"asd|',['f"']), ('strs[r"asd|"',['f']), ('strs[R"asd|',['f"']), ('strs[ R"asd|',['f"']),
    ('strs[\tR"asd|',['f"']), ('strs[\nR"asd|',['f"']), ('strs[f"asd|',[]),
    ('binary[br"""asd|',['f"""']), ('binary[br"""asd|"""',['f']), ('strs[ \t"""asd|"""',['f']),
    ('strs["f|',['bar"','oo"']), ('strs["f|"',['bar','oo']), ('strs["f|]',['bar"','oo"']), ('strs["f|"]',['bar','oo']),
    ('mixed[|',[r"'a\\sdf'",'1','1.1','None',"b'foo'"]), ('mixed[1|',['','.1']), ('mixed[Non|',['e']),
    ('casted["f|',['3"','bar"','oo"']), ('casted["f|"',['3','bar','oo']), ('casted["f3|',['"']), ('casted["f3|"',['']),
    ('casted_mod["f|',['3"','bar"','oo"','ull"','uuu"']), ('keywords["|',['a"']), ('keywords[Non|',['e']),
    ('keywords[Fa|',['lse']), ('keywords[Tr|',['ue']), ('keywords[str|',['','s']),
    ('implicit[10|',['00']), ('inherited["|',['blablu"']), ('d["fo|',['o"']),
    ('d["foo"]["ba|',['r"']), ('(d["foo"])["ba|',['r"']), ('((d["foo"]))["ba|',['r"'])])
def test_key_suffix(src,suffixes):
    class Inherited(dict): pass
    strs = dict(asdf=1, foo=2, fbar=3)
    casted = dict(strs,f3=4)
    ns = dict(ints={1:'',50:3.}, strs=strs, binary={b'asdf':1}, mixed={1:2,1.1:4,None:6,r'a\sdf':8,b'foo':9,float('inf'):1},
        raw={'a\x00':0, 'a\\\\':1}, casted=casted, casted_mod=dict(casted, fuuu=8, full=8), keywords={None:1, False:2, 'a':3},
        implicit={1000:3}, inherited=Inherited(blablu=3), d={'foo':{'bar':1}})
    left,_,right = src.partition('|')
    cell = left+right
    matches = Completer(ns).complete(cell,len(left))
    if left.endswith('['): matches = [m for m in matches if m.type=='value']
    edits = {cell[:m.start]+m.text+cell[m.end:] for m in matches}
    assert edits == {left+s+right for s in suffixes}

@pytest.mark.parametrize('src', ['ints[|1]', 'ints[|1', 'ints[|5]', 'ints[|50', 'ints[5|0'])
def test_replace_key(src):
    left,_,right = src.partition('|')
    cell = left+right
    matches = Completer(dict(ints={1:'',50:3.})).complete(cell,len(left))
    edits = {cell[:m.start]+m.text+cell[m.end:] for m in matches if m.type=='value'}
    assert edits == {'ints['+k+right.lstrip('0123456789') for k in _ints if k.startswith(left[5:])}

@pytest.mark.parametrize('src, expected', [
    ('import t','module'), ('import ','module'), ('import datetime; datetime','module'),
    ('from datetime import timedelta','class'), ('from datetime import timedelta; timedelta','class'),
    ('from json import tool','module'), ('from json import tool; tool','module'),
    ('import json.tool; json','module'), ('import json.tool; json.tool','module'),
    ('import json.tool; json.tool.main','function'), ('import json.tool','module'),
    ('import js|on.tool','module')])
def test_import_kind(src,expected): assert {m.type for m in complete(src)} == {expected}

@pytest.mark.parametrize('src, expected', [
    ('foo(bar','bar='), ('foo(bar, baz','baz='), ('    bar','bar'), ('foo(bar=isins','isinstance')])
def test_parameter_edits(src, expected):
    cell = 'def foo(bar, baz):\n    pass\n'+src
    item = next(m for m in complete(cell) if m.text==expected)
    assert cell[item.start:item.end]==('isins' if expected=='isinstance' else expected.rstrip('='))

def test_deep_expression(): assert 'bit_length' in names('x = '+'('*200+'1'+')'*200+'\nx.')
