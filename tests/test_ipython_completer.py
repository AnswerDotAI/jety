"Adapted from IPython/tests/test_completer.py. Copyright IPython Development Team, BSD-3-Clause (LICENSE-IPython)."

import sys, pytest
from jety import Completer


def _check_keys(obj, keys, prefix=''):
    src = f"d['{prefix}']"
    items = Completer(dict(d=obj)).complete(src, len(src)-2)
    edits = {src[:m.start] + m.text + src[m.end:] for m in items}
    assert {f'd[{k!r}]' for k in keys} <= edits


def test_class_key_completion():
    class Registry:
        @classmethod
        def _ipython_key_completions_(cls): return ['qwerty', 'qwick']
    _check_keys(Registry, ['qwerty', 'qwick'], 'qw')


def test_dataframe_key_completion():
    pd = pytest.importorskip('pandas')
    df = pd.DataFrame(dict(hello=[1], world=[2]))
    _check_keys(df, df.columns)


@pytest.mark.parametrize('target', ['array', 'record'])
def test_struct_array_key_completion(target):
    np = pytest.importorskip('numpy')
    rows = np.zeros(2, dtype=[('head', [('dt', '>u4'), ('df', '>u4')]), ('data', '>f4', 5)])
    _check_keys(rows if target=='array' else rows[1], ['head', 'data'])


@pytest.mark.parametrize('src, expected', [
    ("d['k.e.y.'](us", 'user'), ('d[0].upp', 'upper'), ("d['#'] = user.upp", 'upper'),
    ("d = {'k.e.y.': user.upp", 'upper'), ("d = {'k.e.y.': us", 'user'),
    ('val = (f((user.upper(x3.bit_c', 'bit_count'), ('val = {key: [user.upp', 'upper'),
    ('f"hello {user.upp', 'upper'), ('f"hello {{{user.upp', 'upper'),
    ('f(x3.bit_c', 'bit_count'), ('-3.1.', 'is_integer'), ('(3).', 'bit_length'),
    ('user.__ad', '__add__'),
] + ([('t"hello {user.upp', 'upper')] if sys.version_info >= (3,14) else []))
def test_completion_context(src, expected):
    c = Completer(dict(user='Ada', x3=1, d={0:'value', 'k.e.y.':print}))
    assert expected in {m.text for m in c.complete(src)}


@pytest.mark.parametrize('src', [
    'f"hello {user} upp', 'f"hello {{user.upp', 'f"hello {user.upper()} user.upp',
    'text = "user.upp', "text = 'user.upp", r'text = "escaped \" user.upp',
    'text = """first\nuser.upp', 'user.upper()  # user.upp', '3.', '3.14', '-42.14', 'f(3.14', 'f(x3.12',
])
def test_no_python_completions(src):
    assert not Completer(dict(user='Ada', x3=1, upper=2)).complete(src)


@pytest.mark.parametrize('src, required, forbidden', [
    ('(a, b.', {'bit_count', 'conjugate'}, {'count'}),
    ('(a, b).', {'count'}, {'bit_count', 'capitalize'}),
    ('x = {1, b.', {'bit_count'}, {'count'}),
    ('x = [1, b.', {'bit_count'}, {'count'}),
    ('x = f(1, b.', {'bit_count'}, {'count'}),
])
def test_receiver_in_nested_expression(src, required, forbidden):
    items = {m.text for m in Completer(dict(a='str', b=1, f=pow)).complete(src)}
    assert required <= items
    assert items.isdisjoint(forbidden)
