"""Complete and inspect names in a live Python namespace without using ty.

Use `complete` for candidates and `inspect_name` for a known name. For calls, `inspect_name(ns, *target(code))` also selects the active parameter."""
# - title: Live Python lookup

import ast, builtins, inspect, keyword, tokenize
from collections.abc import Iterator, Mapping, Sequence
from functools import partialmethod
from types import ModuleType

from fastcore.utils import *
from fastcore.docments import docstring, format_params

__all__ = ['Completion', 'Signature', 'Inspection', 'lookup', 'compact_signature', 'word_start', 'CompletionContext',
           'candidates', 'complete', 'target', 'inspect_name']

class Completion(BasicRepr):
    "Replace code[start:end] with text. Lower ranks come first."
    def __init__(self, text:str, start:int, end:int, type:str, signature:str='', rank:float=3): store_attr()

Completions = list[Completion]
ArgKeys = list[str|None]

class Signature(BasicRepr):
    "A call signature, parameter labels and documentation."
    def __init__(self, label:str, parameters:tuple[str,...], documentation:str=''): store_attr()

class Inspection(BasicRepr):
    "Readable help and any call signatures. Indices are zero-based. An unmatched keyword has no active parameter."
    def __init__(self, text:str='', signatures:tuple[Signature,...]=(), active_parameter:int|None=0, active_signature:int=0):
        if not text and signatures:
            s = signatures[active_signature]
            text = f'{s.label}\n{s.documentation}'.rstrip()
        store_attr()

def _tokens(src:str, in_call=False) -> list[str] | None:
    "Suppress suggestions in strings, but keep the enclosing call for signature help."
    ts = []
    try:
        for t in tokenize.generate_tokens(io.StringIO(src).readline):
            if t.type == tokenize.COMMENT and not t.line.endswith('\n'): return
            if t.type == tokenize.ERRORTOKEN and t.string in ("'", '"'): return ts if in_call else None
            if not t.string or t.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NL, tokenize.COMMENT): continue
            if t.type == tokenize.NEWLINE or t.string == ';': ts.clear()
            else: ts.append(t.string)
    except tokenize.TokenError as e:
        if not in_call and 'multi-line statement' not in e.args[0]: return
    except IndentationError: pass
    return ts

def _name(ts:list[str]) -> str:
    "Trailing dotted name. A call result such as f().x is not a reference to x."
    if ts and ts[-1] in (']',')') and '[' in ts: return ''.join(ts)
    if not ts or not ts[-1].isidentifier(): return ''
    i = len(ts)-1
    while i and ts[i-1] == '.':
        if i<2 or not ts[i-2].isidentifier(): return ''
        i -= 2
    return ''.join(ts[i:])

def _groups(ts:list[str]):
    "Enclosing brackets, innermost first. Only calls have argument keys."
    stack = []
    for i,t in enumerate(ts):
        if t in ('(', '[', '{'): stack.append((i, [i+1]))
        elif t in (')', ']', '}') and stack: stack.pop()
        elif t == ',' and stack: stack[-1][1].append(i+1)
    for i,starts in reversed(stack):
        op = ts[i]
        if op=='(' and i>=2 and ts[i-2] in ('def','class'): op = ts[i-2]
        name,keys = _call(ts, i, starts) if op=='(' and i else ('', [])
        yield op,name,keys

def _call(ts:list[str], i:int, starts:list[int]) -> tuple[str,ArgKeys]:
    name = _name(ts[:i])
    if not name and i>=2 and ts[i-2]=='.': name = ''.join(ts[:i])
    if not name and ts[i-1] not in (')',']'): return '',[]
    return name, [ts[j] if j+1<len(ts) and ts[j+1]=='=' else None for j in starts]

_missing = object()

def _attr(obj, key:str):
    "Bind ordinary methods without calling properties."
    cls = type(obj)
    if is_namedtuple(cls) and key in cls._fields: return tuple.__getitem__(obj, cls._fields.index(key))
    v = inspect.getattr_static(obj, key, _missing)
    if isinstance(v, (FunctionType, MethodDescriptorType, classmethod, staticmethod, partialmethod)): return getattr(obj, key)
    return v

def _indexed(ns:dict, node:ast.expr, default):
    "Follow literal indices on builtins only. Never invoke a user-defined __getitem__."
    if isinstance(node, ast.Name): return lookup(ns, node.id, default)
    if not isinstance(node, ast.Subscript) or not isinstance(node.slice, ast.Constant): return default
    obj = _indexed(ns, node.value, _missing)
    if type(obj) not in (list,tuple,dict): return default
    try: return obj[node.slice.value]
    except (LookupError, TypeError): return default

def lookup(ns:dict, name:str, default=None):
    """Look up a dotted name or literal builtin index in `ns` or the builtins. Return `default` on a miss.

    Methods bind to their receiver. Properties are returned as descriptors, never invoked."""
    if '[' in name:
        try: node = ast.parse(name, mode='eval').body
        except SyntaxError: return default
        return _indexed(ns, node, default)
    base,*path = name.split('.')
    obj = ns.get(base, vars(builtins).get(base, _missing))
    for k in path:
        if obj is _missing or isinstance(obj, property): return default
        obj = _attr(obj, k)
    return default if obj is _missing else obj

def _signature(obj) -> inspect.Signature | None:
    if callable(obj):
        try: return inspect.signature(obj)
        except (ValueError, TypeError): pass

def _kind(v) -> str:
    if isinstance(v, ModuleType): return 'module'
    if isinstance(v, type): return 'class'
    if isinstance(v, property): return 'property'
    return 'function' if callable(v) else 'instance'

def compact_signature(obj) -> str:
    "Format callable parameters without rendering defaults or annotations."
    if not (sig := _signature(obj)): return ''
    def brief(name,p): return name if p.default is p.empty else name+'=…'
    return '('+', '.join(s for s,_ in format_params(sig.parameters, brief))+')'

def word_start(src:str) -> int:
    "Start offset of the word being completed, given the text up to the cursor."
    return re.search(r'\w*\Z', src).start()

_key_pat = re.compile(r"""(?i)\[\s*(?:(br|rb|b|r)?('{3}|"{3}|['"])([^'"\n]*)|(-?\d+(?:\.\d*)?))?\Z""")

class CompletionContext(BasicRepr):
    "The kind of completion and replacement span at the cursor."
    def __init__(self, code:str, cursor_pos:int=None):
        src = code[:cursor_pos]
        self.end = len(src)
        self.start = word_start(src)
        self.part = src[self.start:]
        m = _key_pat.search(src)
        ts = _tokens(src[:m.start() if m else self.start])
        if ts is None or ts[:1]==['%']: self.kind = 'skip'
        elif m:
            self.kind,self.name = 'key',_name(ts)
            prefix,self.quote,text,number = m.groups('')
            self.binary = 'b' in prefix.lower()
            self.part = text or number
            self.start = self.end-len(self.part)
            self.end += len(re.match(r'\w*' if self.quote else r'\d*',code[self.end:])[0])
            self.close = '' if code.startswith(self.quote,self.end) else self.quote
        elif ts and ts[0] in ('from','import'): self.kind = 'import'
        elif ts and ts[-1] in ('def','class','as'): self.kind = 'binding'
        elif ts and ts[-1]=='.': self.kind,self.name = 'attr',_name(ts[:-1])
        else:
            groups = _groups(ts) if ts and ts[-1] in ('(', ',') else ()
            op,self.name,self.keys = first(groups) or ('', '', [])
            if op=='def': self.kind = 'binding'
            else: self.kind = 'name' if not ts or self.part or self.keys else 'skip'

    def item(self, text:str, kind:str, signature:str='') -> Completion:
        "Make a completion replacing the same prefix for either provider."
        return Completion(text, self.start, self.end, kind, signature)

    def _keys(self, obj) -> list[Completion]:
        if isinstance(obj, Mapping): keys = obj
        elif not isinstance(obj, type) and callable(fn := _attr(obj, '_ipython_key_completions_')): keys = fn()
        else: return []
        out = []
        for k in keys:
            if type(k) not in (str, bytes, int, float, bool, type(None)): continue
            text = repr(k)
            if self.quote:
                if type(k) is not (bytes if self.binary else str): continue
                text = text.removeprefix('b')
                quote = self.quote[0]
                text = text[1:-1] if text[0]==quote else text[1:-1].replace(quote, '\\'+quote)
            if text.startswith(self.part): out.append(self.item(text+self.close, 'value'))
        return out

    def _params(self, ns:dict) -> list[Completion]:
        if not self.keys or not (sig := _signature(lookup(ns, self.name))): return []
        used = self.keys[:-1].count(None)
        out = []
        for i,p in enumerate(sig.parameters.values()):
            if p.name in self.keys or not p.name.startswith(self.part): continue
            if p.kind==p.KEYWORD_ONLY or (p.kind==p.POSITIONAL_OR_KEYWORD and i>=used): out.append(self.item(p.name+'=', 'param'))
        return out

    def _names(self, names, get) -> Iterator[Completion]:
        for k in sorted(k for k in names if isinstance(k,str) and k.startswith(self.part)):
            v = get(k)
            yield self.item(k, 'keyword' if keyword.iskeyword(k) else _kind(v), compact_signature(v))

    def candidates(self, ns:dict) -> tuple[Completions,bool]:
        "Return live candidates and whether to also query a static analyzer."
        if self.kind=='skip': return [],False
        if self.kind in ('import','binding'): return [],True
        if self.kind=='key':
            obj = lookup(ns,self.name,_missing)
            if obj is _missing: return [],bool(self.name and self.quote and not self.binary)
            return self._keys(obj),False
        if self.kind=='attr':
            obj = lookup(ns, self.name, _missing)
            if obj is _missing or isinstance(obj, property): return [],True
            names = dir(obj)
            if isinstance(obj,type): names = set(names).union(dir(type(obj)))
            items = list(self._names(names, partial(_attr, obj)))
            return items,not items
        items = self._params(ns)
        if self.part or not self.keys:
            names = ns.keys() | vars(builtins).keys() | set(keyword.kwlist)
            items.extend(self._names(names, partial(lookup, ns)))
        return items,True

def candidates(ns:dict, src:str) -> tuple[Completions,bool]:
    "Live candidates and whether to ask a static analyzer too. Pass the source up to the cursor."
    return CompletionContext(src).candidates(ns)

def complete(ns:dict, code:str, cursor_pos:int=None) -> list[Completion]:
    "Return unranked live matches. The cursor defaults to the end of the cell."
    return CompletionContext(code, cursor_pos).candidates(ns)[0]

def target(code:str, cursor_pos:int=None) -> tuple[str,ArgKeys]:
    "Return the enclosing callable or name at the cursor and its argument keywords (None for positional arguments)."
    pos = ifnone(cursor_pos, len(code))
    ts = _tokens(code[:pos]+re.match(r'\w*',code[pos:])[0], in_call=True)
    if ts is None: return '',[]
    for _,name,keys in _groups(ts):
        if keys: return name,keys
    return _name(ts),[]

def inspect_name(
    ns:dict, # Live namespace
    name:str, # Name or dotted path
    keys:Sequence[str|None]=(), # Argument keywords from target(), for active parameter selection
    detail_level:int=0, # Use 1 to request source instead of help text
) -> Inspection | None:
    "Inspect a live name, returning None if it cannot be resolved."
    if keyword.iskeyword(name) and name not in ('True','False','None'):
        from pydoc import Helper
        buf = io.StringIO()
        Helper(output=buf).showtopic(name)
        return Inspection(buf.getvalue().strip())
    obj = lookup(ns, name, _missing)
    if obj is _missing: return
    text = ''
    if detail_level:
        try: text = inspect.getsource(obj.func if isinstance(obj, partial) else obj)
        except (OSError, TypeError): pass
    doc = docstring(type(obj) if isinstance(obj,str) else obj)
    if not (sig := _signature(obj)): return Inspection(text or f'{name}: {type(obj).__name__}\n{doc}'.rstrip())
    ps = sig.parameters
    idx = max(0, len(keys)-1)
    if keys and (key := keys[-1]):
        def matches(p): return p.kind==p.VAR_KEYWORD or (p.name==key and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY))
        idx = first_match(ps.values(), matches)
    else: idx = min(idx, first_match(ps.values(), lambda p:p.kind==p.VAR_POSITIONAL, idx))
    parts = format_params(ps)
    label = name+'('+', '.join(s for s,_ in parts)+')'
    if sig.return_annotation is not sig.empty: label += ' -> '+inspect.formatannotation(sig.return_annotation)
    params = tuple(s for s,p in parts if p is not None)
    return Inspection(text, (Signature(label, params, doc),), idx)
