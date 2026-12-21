"""Complete and inspect names in a live Python namespace without using ty.

Use `complete` for candidates and `inspect_name` for a known name. For calls, `inspect_name(ns, *target(code))` also selects the active parameter."""
# - title: Live Python lookup

import ast, builtins, inspect, keyword, tokenize
from collections.abc import Iterator, Mapping, Sequence
from functools import partialmethod
from types import MemberDescriptorType, ModuleType

from fastcore.utils import *
from fastcore.docments import docments, docstring, format_params

__all__ = ['Completion', 'Parameter', 'Signature', 'Inspection', 'lookup', 'compact_signature', 'word_start', 'code_tokens',
           'shadowed', 'CompletionContext', 'candidates', 'complete', 'target', 'inspect_name']

class Completion(BasicRepr):
    "Replace code[start:end] with text. Lower ranks come first."
    def __init__(self, text:str, start:int, end:int, type:str, signature:str='', rank:float=3): store_attr()

Completions = list[Completion]
ArgKeys = list[str|None]

class Parameter(BasicRepr):
    "A parameter's label in the signature and its documentation."
    def __init__(self, label:str, documentation:str=''): store_attr()

class Signature(BasicRepr):
    "A call signature, its parameters and documentation."
    def __init__(self, label:str, parameters:tuple[Parameter,...], documentation:str=''): store_attr()

class Inspection(BasicRepr):
    "Readable help and any call signatures. Indices are zero-based. An unmatched argument has no active parameter."
    def __init__(self, text:str='', signatures:tuple[Signature,...]=(), active_parameter:int|None=0, active_signature:int=0):
        if signatures:
            s = signatures[active_signature]
            if active_parameter is not None and active_parameter>=len(s.parameters): active_parameter = None
            if not text:
                notes = [f'{p.label}: {p.documentation}' for p in s.parameters if p.documentation and p.documentation not in s.documentation]
                text = '\n'.join(filter(None, (s.label, s.documentation.rstrip(), *notes)))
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
    "Trailing receiver, including dotted attributes and bracketed indices."
    depth = 0
    for i in reversed(range(len(ts))):
        t = ts[i]
        if t in (']', ')'): depth += 1
        elif depth:
            if t in ('[', '('): depth -= 1
            if not depth and t=='(' and (not i or (ts[i-1] not in (')',']') and (not ts[i-1].isidentifier() or keyword.iskeyword(ts[i-1])))):
                return ''.join(ts[i:])
        elif t=='.': continue
        elif not t.isidentifier() or (keyword.iskeyword(t) and i < len(ts)-1): break
        elif not i or ts[i-1]!='.': return ''.join(ts[i:])
    return ''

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
    if isinstance(v, MemberDescriptorType) and not isinstance(obj, type):
        try: return v.__get__(obj, cls)
        except AttributeError: return _missing
    if isinstance(v, (FunctionType, MethodDescriptorType, classmethod, staticmethod, partialmethod)): return getattr(obj, key)
    return v

def _resolve(ns:dict, node:ast.expr):
    if isinstance(node, ast.Name): return lookup(ns, node.id, _missing)
    if not isinstance(node, (ast.Attribute, ast.Subscript)): return _missing
    obj = _resolve(ns, node.value)
    if obj is _missing or isinstance(obj,property): return _missing
    if isinstance(node, ast.Attribute): return _attr(obj, node.attr)
    if type(obj) not in (list,tuple,dict): return _missing
    match node.slice:
        case ast.Constant(key): pass
        case ast.UnaryOp(ast.USub(), ast.Constant(n)) if type(n) is int: key = -n
        case ast.UnaryOp(ast.UAdd(), ast.Constant(n)) if type(n) is int: key = n
        case _: return _missing
    try: return obj[key]
    except (LookupError, TypeError): return _missing

def lookup(ns:dict, name:str, default=None):
    """Look up a dotted name or literal builtin index in `ns` or the builtins. Return `default` on a miss.

    Methods bind to their receiver. Properties are returned as descriptors, never invoked."""
    if not name: return default
    if name.isidentifier(): return ns.get(name, vars(builtins).get(name, default))
    try: node = ast.parse(name, mode='eval').body
    except SyntaxError: return default
    obj = _resolve(ns, node)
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

def _word_end(code:str, pos:int) -> int:
    "Exclusive end of the identifier at the cursor."
    return pos + len(re.match(r'\w*', code[pos:])[0])

def code_tokens(code:str) -> Iterator[tokenize.TokenInfo]:
    "Names, operators and statement boundaries before an incomplete string or tokenization error."
    try:
        for t in tokenize.generate_tokens(io.StringIO(code).readline):
            if t.type==tokenize.ERRORTOKEN and t.string in ("'", '"'): break
            if t.type in (tokenize.NAME, tokenize.OP, tokenize.NEWLINE): yield t
    except (tokenize.TokenError, IndentationError): pass

_bind_end = {'for':('in', ':', ';', '\n'), 'import':(';', '\n'), 'as':(',', ':', ';', '\n')}
_block_kws = {'if', 'elif', 'else', 'while', 'for', 'try', 'except', 'finally', 'with', 'def', 'class', 'match', 'case', 'async'}

def _in_span(ts:list[str], i:int, ends:tuple[str,...], target:str, param_depth:int=None) -> bool:
    depth = 0
    for j in range(i, len(ts)):
        s = ts[j]
        if depth==0 and s in ends: return False
        if s in ('(', '[', '{'): depth += 1
        elif s in (')', ']', '}'):
            depth -= 1
            if depth<0: return False
        elif s==target and ts[j-1]!='.':
            if param_depth is None: return True
            if (param_depth and j==i) or (depth==param_depth and ts[j-1] in ('(', 'lambda', ',', '*', '**')): return True
    return False

def _kw_binds(ts:list[str], i:int, target:str) -> bool:
    s = ts[i]
    if s in _bind_end: return _in_span(ts, i+1, _bind_end[s], target)
    if s=='def': return _in_span(ts, i+1, (':', '\n'), target, 1)
    if s=='lambda': return _in_span(ts, i+1, (':', '\n'), target, 0)
    if s=='class': return ts[i+1:i+2]==[target]
    return s==':=' and i>0 and ts[i-1]==target and (i<2 or ts[i-2]!='.')

def shadowed(code:str, name:str) -> bool:
    "Does the cell potentially bind this receiver's root? Leave scope resolution to the analyzer."
    root = re.match(r'\w+', name.lstrip('('))
    if not root or root[0] not in code: return False
    target = root[0]
    ts = ['\n' if t.type==tokenize.NEWLINE else t.string for t in code_tokens(code)]
    depth,start = 0,0
    seen = annotation = False
    for i,s in enumerate(ts):
        if s in ('(', '[', '{'): depth += 1
        elif s in (')', ']', '}'): depth = max(0, depth-1)
        elif not depth and s in ('\n', ';', '=', ':'):
            if s=='=' and seen: return True
            if s==':' and i and ts[i-1]==target and (i==start+1 or ts[i-2]=='case'): return True
            annotation = s==':' and ts[start] not in _block_kws
            start,seen = i+1,False
        elif _kw_binds(ts, i, target): return True
        elif not annotation and s==target and (not i or ts[i-1]!='.') and i+1<len(ts) and ts[i+1] not in ('.','[','('): seen = True
    return False

_key_pat = re.compile(r"""(?i)\[\s*(?:(br|rb|b|r)?('{3}|"{3}|['"])([^'"\n]*)|(-?\d+(?:\.\d*)?))?\Z""")

class CompletionContext(BasicRepr):
    "The kind of completion and replacement span at the cursor."
    def __init__(self, code:str, cursor_pos:int=None):
        self.code = code
        self.src = src = code[:cursor_pos]
        pos = len(src)
        self.start = word_start(src)
        self.part = src[self.start:]
        m = _key_pat.search(src)
        self.end = _word_end(code,pos) if self.part or m else pos
        self.tail = code[self.end:]
        self.params_only = False
        ts = _tokens(src[:m.start() if m else self.start])
        if ts is None or ts[:1]==['%']: self.kind = 'skip'
        elif m: self._key(ts, m)
        elif ts and ts[0] in ('from','import'): self.kind = 'import'
        elif ts and ts[-1] in ('def','class','as'): self.kind = 'binding'
        elif ts and ts[-1]=='.': self.kind,self.name = 'attr',_name(ts[:-1])
        else: self._name_context(ts)

    def _key(self, ts, m):
        self.kind,self.name = 'key',_name(ts)
        prefix,self.quote,text,number = m.groups('')
        self.binary,self.raw = 'b' in prefix.lower(),'r' in prefix.lower()
        self.part = text or number
        self.start = len(self.src)-len(self.part)
        # Replace the whole literal, including decimal points and spaces past the cursor.
        begin = self.start-len(self.quote)
        if self.code.startswith('-', begin): begin += 1
        try: tok = next(tokenize.generate_tokens(io.StringIO(self.code[begin:]).readline))
        except tokenize.TokenError: tok = None
        if tok and tok.type in (tokenize.STRING, tokenize.NUMBER): self.end = begin+len(tok.string)-len(self.quote)
        self.tail = self.code[self.end:]
        self.close = '' if self.tail.startswith(self.quote) else self.quote

    def _name_context(self, ts):
        groups = _groups(ts) if ts and ts[-1] in ('(', ',') else ()
        op,self.name,self.keys = first(groups) or ('', '', [])
        if op=='def': self.kind = 'binding'
        else: self.kind = 'name' if not ts or self.part or self.keys else 'skip'
        if not self.keys: return
        keyword_arg = self.tail.startswith('=') and not self.tail.startswith('==')
        self.params_only = not self.part or keyword_arg
        if keyword_arg: self.end += 1

    def item(self, text:str, kind:str, signature:str='') -> Completion:
        "Make a completion replacing the same prefix for either provider."
        return Completion(text, self.start, self.end, kind, signature)

    def _literal(self, k):
        if not self.quote:
            if type(k) in (str, bytes, int, float, bool, type(None)): return repr(k)
            return
        if type(k) is not (bytes if self.binary else str): return
        if self.raw:
            if self.binary and not k.isascii(): return
            s = k.decode() if self.binary else k
            if self.quote in s or s.endswith('\\') or '\n' in s or '\r' in s: return
            return s
        text = repr(k).removeprefix('b')
        q = self.quote[0]
        return text[1:-1] if text[0]==q else text[1:-1].replace(q, '\\'+q)

    def _keys(self, obj) -> list[Completion]:
        if isinstance(obj, Mapping): keys = obj
        elif callable(fn := _attr(obj, '_ipython_key_completions_')):
            if isinstance(obj, type) and not inspect.ismethod(fn): return []
            keys = fn()
        elif (pd := sys.modules.get('pandas')) and isinstance(obj, pd.DataFrame): keys = obj.columns
        elif (np := sys.modules.get('numpy')) and isinstance(obj, (np.ndarray, np.void)): keys = obj.dtype.names or ()
        else: return []
        return [self.item(s+self.close, 'value') for s in map(self._literal, keys) if s is not None and s.startswith(self.part)]

    def _params(self, sig:inspect.Signature) -> list[Completion]:
        used = self.keys[:-1].count(None)
        def eligible(i,p): return p.kind==p.KEYWORD_ONLY or (p.kind==p.POSITIONAL_OR_KEYWORD and i>=used)
        return [self.item(p.name+'=', 'param') for i,p in enumerate(sig.parameters.values())
                if eligible(i,p) and p.name not in self.keys and p.name.startswith(self.part)]

    def _names(self, names, get) -> Iterator[Completion]:
        for k in sorted(k for k in names if isinstance(k,str) and k.startswith(self.part)):
            v = get(k)
            yield self.item(k, 'keyword' if keyword.iskeyword(k) else _kind(v), compact_signature(v))

    def candidates(self, ns:dict, *, check_shadow:bool=True) -> tuple[Completions,bool]:
        "Return live candidates and whether to also query a static analyzer."
        if self.kind=='skip': return [],False
        if self.kind in ('import','binding'): return [],True
        obj = _missing if (check_shadow and shadowed(self.code,self.name)) else lookup(ns, self.name, _missing)
        if self.kind=='key':
            if obj is _missing: return [],bool(self.name and self.quote and not self.binary)
            return self._keys(obj),False
        if self.kind=='attr':
            if obj is _missing or isinstance(obj, property): return [],True
            names = dir(obj)
            if isinstance(obj,type): names = set(names).union(dir(type(obj)))
            items = list(self._names(names, partial(_attr, obj)))
            return items,not items
        sig = _signature(obj) if self.keys else None
        items = self._params(sig) if sig else []
        if self.params_only: return items,sig is None
        names = ns.keys() | vars(builtins).keys() | set(keyword.kwlist)
        items.extend(self._names(names, partial(lookup, ns)))
        return items,True

def candidates(ns:dict, src:str) -> tuple[Completions,bool]:
    "Live candidates and whether to ask a static analyzer too. Pass the source up to the cursor."
    return CompletionContext(src).candidates(ns)

def complete(ns:dict, code:str, cursor_pos:int=None) -> list[Completion]:
    "Return unranked live matches. The cursor defaults to the end of the cell."
    return CompletionContext(code, cursor_pos).candidates(ns, check_shadow=False)[0]

def target(code:str, cursor_pos:int=None) -> tuple[str,ArgKeys]:
    "Return the enclosing callable or name at the cursor and its argument keywords (None for positional arguments)."
    pos = ifnone(cursor_pos, len(code))
    ts = _tokens(code[:_word_end(code, pos)], in_call=True)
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
    try: notes = docments(obj.func if isinstance(obj,partial) else obj, returns=False)
    except (OSError, TypeError): notes = {}
    params = tuple(Parameter(s, notes.get(p.name) or '') for s,p in parts if p is not None)
    return Inspection(text, (Signature(label, params, doc),), idx)
