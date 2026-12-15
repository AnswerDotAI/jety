'The Jedi integration corpus. See tests/jedi/README.md for the fixture format and scope.'

import ast, re, sys
from contextlib import chdir
from pathlib import Path

import pytest
from jety import Completer

data = Path(__file__).with_name('jedi')
marker = re.compile(r'^[ \t]*#\?[ \t]*(\d+)?[ \t]*(.*)\n(.*)$', re.M)


@pytest.fixture(scope='module')
def shell():
    "Resolve ordinary imports and stubs alongside the snippets. Never execute a fixture."
    with chdir(data): yield Completer({})


def cases():
    for path in sorted(data.glob('*.case')):
        source = path.read_text(encoding='utf-8')
        for m in marker.finditer(source):
            column,want,line = m.groups()
            want = want.strip()
            pos = m.start(3)+(int(column) if column else len(line))
            lineno = source.count('\n', 0, m.start(3))+1
            kind = 'completion' if want.startswith('[') else 'inference' if want else 'unknown'
            before = source[:pos].rpartition('\n# %%\n')[2]
            after = source[pos:].partition('\n# %%\n')[0]
            yield pytest.param(path.stem, before+after, len(before), line, want, id=f'{path.stem}:{lineno}:{kind}')


def _completions(shell, source, pos, line, want):
    expected = set(ast.literal_eval(want))
    names = {c.text.rstrip() for c in shell.complete(source, pos)}
    if names!=expected:
        missing,extra = sorted(expected-names),sorted(names-expected)
        pytest.fail(f'{line!r}: missing {missing}, unexpected {extra[:10]}', pytrace=False)


def _inference(shell, source, pos, line, want):
    "Hover over an expression's result, not just its final name or punctuation."
    if source[pos:pos+1] in ('', '\n'):
        indent = line[:len(line)-len(line.lstrip())]
        expr = line.lstrip().removeprefix('return ').removeprefix('assert ')
        try: ast.parse(expr, mode='eval')
        except SyntaxError: pass
        else:
            before = source[:pos-len(line)] + f'{indent}__result = {expr}\n{indent}__result'
            source,pos = before+source[pos:],len(before)
    label = shell.inspect(source, pos).text.partition('\n')[0]
    if not want:
        if label: pytest.fail(f'{line!r}: expected no inferred type, got {label!r}', pytrace=False)
        return
    expected = {n.removesuffix('()').split('.')[-1] for n in want.split()}
    types = re.sub(r'\bLiteral\[([^\]]+)\]', _literal_types, label).replace('LiteralString', 'str')
    types = re.sub(r'\btype\[(\w+)', r'\1[', types)
    while re.search(r'\[[^\[\]]*\]', types): types = re.sub(r'\[[^\[\]]*\]', '', types)
    actual = set(re.findall(r'\w+', types))
    if ' -> ' in label: actual.add('Callable')
    if not expected<=actual: pytest.fail(f'{line!r}: expected {want}, got {label!r}', pytrace=False)


def _literal_types(match):
    "Literal[1, 'two'] is evidence for both int and str."
    try: values = ast.literal_eval(f'[{match[1]}]')
    except (SyntaxError, ValueError): return match[0]
    return ' '.join(type(v).__name__ for v in values)


@pytest.mark.parametrize('module,source,pos,line,want', list(cases()))
def test_integration(shell, module, source, pos, line, want):
    if sys.version_info<(3,12) and (module=='pep0695_type_parameter_syntax' or line=='int.is_integer'): pytest.skip('Requires Python 3.12')
    check = _completions if want.startswith('[') else _inference
    check(shell, source, pos, line, want)
