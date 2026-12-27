"""Complete and inspect names in a live Python namespace without using ty.

Use `complete` for candidates and `inspect_name` for a known name. For calls, `inspect_name(ns, *target(code))` also selects the active parameter."""
# - title: Live Python lookup

import ast, builtins, inspect, keyword, tokenize
from collections.abc import Iterator, Mapping, Sequence
from functools import partialmethod
from types import MemberDescriptorType, ModuleType

from fastcore.utils import *
from fastcore.docments import docments, docstring, format_signature
from fastcore.pyparse import PySource

__all__ = ['Completion', 'Parameter', 'Signature', 'Inspection', 'lookup', 'compact_signature', 'word_start', 'code_tokens',
           'shadowed', 'quoted_text', 'CompletionContext', 'candidates', 'complete', 'target', 'inspect_name', 'inspect_object']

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

    @property
    def signature_help(self) -> dict | None:
        "Monaco signature help for this call, or None for plain text help."
        if not self.signatures: return
        def entry(obj, **fields):
            if obj.documentation: fields['documentation'] = dict(value=obj.documentation)
            return dict(label=obj.label, **fields)
        sigs = [entry(s, parameters=[entry(p) for p in s.parameters]) for s in self.signatures]
        res = dict(signatures=sigs, activeSignature=self.active_signature)
        if self.active_parameter is not None: res['activeParameter'] = self.active_parameter
        return res

def _word(t):
    "Read names and operators as code, not punctuation in literal f-string text."
    if t.type in (tokenize.NAME, tokenize.OP): return t.string
    return '\n' if t.type==tokenize.NEWLINE else ''

def _statement(src:str, in_call=False):
    "Suppress suggestions in strings, but keep the enclosing call for signature help."
    ts = []
    try:
        for t in tokenize.generate_tokens(io.StringIO(src).readline):
            if t.type == tokenize.COMMENT and not t.line.endswith('\n'): return
            if t.type == tokenize.ERRORTOKEN and t.string in ("'", '"'): return _Tokens(src, ts) if in_call else None
            if not t.string or t.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NL, tokenize.COMMENT): continue
            if t.exact_type in (tokenize.NEWLINE, tokenize.SEMI): ts.clear()
            else: ts.append(t)
    except tokenize.TokenError as e:
        if not in_call and 'multi-line statement' not in e.args[0]: return
    except IndentationError: pass
    return _Tokens(src, ts)

class _Tokens:
    "Tokens and their source spans in a statement or a whole cell."
    def __init__(self, src, tokens):
        self.src,self.tokens = src,tokens
        self.words = [_word(t) for t in tokens]

    def _text(self, start, end):
        offsets = PySource(self.src).offsets
        def pos(line,col): return offsets[line-1]+col
        return self.src[pos(*self.tokens[start].start):pos(*self.tokens[end-1].end)]

    def assigns(self, start, eq, target):
        "Parse only the target of an assignment, since the value can be unfinished."
        if target not in self.words[start:eq]: return False
        try: tree = ast.parse(self._text(start, eq+1)+'None')
        except SyntaxError: return False
        return any(isinstance(n, ast.Name) and n.id==target and isinstance(n.ctx, ast.Store) for n in ast.walk(tree))

    def name(self, end=None):
        "Trailing receiver, including dotted attributes and bracketed indices."
        ts = self.words
        if end is None: end = len(ts)
        depth = 0
        for i in reversed(range(end)):
            t = ts[i]
            if t in (']', ')'): depth += 1
            elif depth:
                if t in ('[', '('): depth -= 1
                if depth or t!='(': continue
                prev = ts[i-1] if i else ''
                if prev not in (')',']') and (not prev.isidentifier() or keyword.iskeyword(prev)): return self._text(i,end)
            elif t=='.': continue
            elif not t.isidentifier() or (keyword.iskeyword(t) and i < end-1): break
            elif not i or ts[i-1]!='.': return self._text(i,end)
        return ''

    def groups(self):
        "Enclosing brackets, innermost first. Only calls have argument keys."
        ts,stack = self.words,[]
        for i,t in enumerate(ts):
            if t in ('(', '[', '{'): stack.append((i, [i+1]))
            elif t in (')', ']', '}') and stack: stack.pop()
            elif t == ',' and stack: stack[-1][1].append(i+1)
        for i,starts in reversed(stack):
            op = ts[i]
            if op=='(' and i>=2 and ts[i-2] in ('def','class'): op = ts[i-2]
            name,keys = '',[]
            if op=='(' and i:
                name = self.name(i)
                if not name and i>=2 and ts[i-2]=='.': name = self._text(0,i)
                if name or ts[i-1] in (')',']'):
                    keys = [ts[j] if j+1<len(ts) and ts[j+1]=='=' else None for j in starts]
            yield op,name,keys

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
    try: node = ast.parse(f'({name})', mode='eval').body
    except SyntaxError: return default
    obj = _resolve(ns, node)
    return default if obj is _missing else obj

def _kind(v) -> str:
    if isinstance(v, ModuleType): return 'module'
    if isinstance(v, type): return 'class'
    if isinstance(v, property): return 'property'
    return 'function' if callable(v) else 'instance'

def compact_signature(obj) -> str:
    "Format callable parameters without rendering defaults or annotations."
    return format_signature(sig, compact=True)[0] if (sig := display_signature(obj)) else ''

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
            if _word(t): yield t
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
    target = next((t.string for t in code_tokens(name) if t.type==tokenize.NAME), None)
    if not target or target not in code: return False
    cell = _Tokens(code, list(code_tokens(code)))
    ts = cell.words
    depth,start = 0,0
    for i,s in enumerate(ts):
        if s in ('(', '[', '{'): depth += 1
        elif s in (')', ']', '}'): depth = max(0, depth-1)
        elif not depth and s in ('\n', ';', '=', ':'):
            if s=='=' and cell.assigns(start, i, target): return True
            if s==':' and i and ts[i-1]==target and (i==start+1 or ts[i-2]=='case'): return True
            if s!=':' or ts[start] in _block_kws: start = i+1
        elif _kw_binds(ts, i, target): return True
    return False

def quoted_text(value:str|bytes, quote:str, prefix:str='') -> str | None:
    "Text to insert inside a Python string literal, or None when its prefix and delimiter cannot represent the value."
    prefix = prefix.lower()
    binary = 'b' in prefix
    if type(value) is not (bytes if binary else str): return
    if 'r' in prefix:
        if binary and not value.isascii(): return
        text = value.decode() if binary else value
        if quote in text or text.endswith(quote[0]) or '\0' in text or '\n' in text or '\r' in text: return
        if (len(text)-len(text.rstrip('\\'))) % 2: return
    else:
        rendered = repr(value).removeprefix('b')
        text = rendered[1:-1]
        if rendered[0]!=quote[0]: text = text.replace(quote[0], '\\'+quote[0])
    return text.replace('{', '{{').replace('}', '}}') if 'f' in prefix else text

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
        stmt = _statement(src[:m.start() if m else self.start])
        ts = stmt.words if stmt else None
        if ts is None or ts[:1]==['%']: self.kind = 'skip'
        elif m: self._key(stmt, m)
        elif ts and ts[0] in ('from','import'): self.kind = 'import'
        elif ts and ts[-1] in ('def','class','as'): self.kind = 'binding'
        elif ts and ts[-1]=='.': self.kind,self.name = 'attr',stmt.name(len(ts)-1)
        else: self._name_context(stmt)

    def _key(self, stmt, m):
        self.kind,self.name = 'key',stmt.name()
        prefix,self.quote,text,number = m.groups('')
        self.prefix = prefix.lower()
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

    def _name_context(self, stmt):
        groups = stmt.groups() if stmt.words and stmt.words[-1] in ('(', ',') else ()
        op,self.name,self.keys = first(groups) or ('', '', [])
        if op=='def': self.kind = 'binding'
        else: self.kind = 'name' if not stmt.words or self.part or self.keys else 'skip'
        if not self.keys: return
        keyword_arg = self.tail.startswith('=') and not self.tail.startswith('==')
        self.params_only = not self.part or keyword_arg
        if keyword_arg: self.end += 1

    def query_source(self) -> tuple[str,int]:
        "Cell and cursor for a static query, replacing the word's suffix and closing an open key."
        tail = self.close+']' if self.kind=='key' and self.close else self.tail
        return self.src+tail,len(self.src)

    def item(self, text:str, kind:str, signature:str='') -> Completion:
        "Make a completion replacing the same prefix for either provider."
        if text=='import' and kind=='keyword' and not self.tail[:1].isspace(): text += ' '
        return Completion(text, self.start, self.end, kind, signature)

    def match(self, text:str, kind:str, signature:str='') -> Completion | None:
        "Filter candidates and turn a matching key or keyword argument into a replacement."
        if not text.startswith(self.part): return
        if self.kind=='key':
            if kind!='value': return
            text += self.close
        elif kind=='param':
            if self.kind=='name' and text[:-1] in self.keys: return
        elif self.params_only: return
        return self.item(text,kind,signature)

    def _literal(self, k):
        if self.quote: return quoted_text(k, self.quote, self.prefix)
        if type(k) is float and not math.isfinite(k): return
        if type(k) in (str, bytes, int, float, bool, type(None)): return repr(k)

    def _keys(self, obj) -> list[Completion]:
        if isinstance(obj, Mapping): keys = obj
        elif callable(fn := _attr(obj, '_ipython_key_completions_')):
            if isinstance(obj, type) and not inspect.ismethod(fn): return []
            keys = fn()
        elif (pd := sys.modules.get('pandas')) and isinstance(obj, pd.DataFrame): keys = obj.columns
        elif (np := sys.modules.get('numpy')) and isinstance(obj, (np.ndarray, np.void)): keys = obj.dtype.names or ()
        else: return []
        return [m for s in map(self._literal, keys) if s is not None and (m := self.match(s, 'value'))]

    def _params(self, sig:inspect.Signature) -> list[Completion]:
        used = self.keys[:-1].count(None)
        def eligible(i,p): return p.kind==p.KEYWORD_ONLY or (p.kind==p.POSITIONAL_OR_KEYWORD and i>=used)
        return [m for i,p in enumerate(sig.parameters.values()) if eligible(i,p) and (m := self.match(p.name+'=', 'param'))]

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
            if obj is _missing: return [],bool(self.name and self.quote and 'b' not in self.prefix)
            return self._keys(obj),False
        if self.kind=='attr':
            if obj is _missing or isinstance(obj, property): return [],True
            names = dir(obj)
            if isinstance(obj,type): names = set(names).union(dir(type(obj)))
            items = list(self._names(names, partial(_attr, obj)))
            return items,not items
        sig = display_signature(obj) if self.keys else None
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
    stmt = _statement(code[:_word_end(code, pos)], in_call=True)
    if stmt is None: return '',[]
    for _,name,keys in stmt.groups():
        if keys: return name,keys
    return stmt.name(),[]

def _active_parameter(params, keys):
    if not keys: return 0
    key = keys[-1]
    for i,p in enumerate(params):
        if not key:
            if i==len(keys)-1 or p.kind==p.VAR_POSITIONAL: return i
        elif p.kind==p.VAR_KEYWORD or (p.name==key and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)): return i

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
    if obj is not _missing: return inspect_object(obj, name, keys, detail_level)

def inspect_object(obj, name:str, keys:Sequence[str|None]=(), detail_level:int=0) -> Inspection:
    "Inspect `obj` under the display name `name`, with the argument keys and detail level of `inspect_name`."
    source = obj.func if isinstance(obj, partial) else obj
    text = ''
    if detail_level:
        try: text = inspect.getsource(source)
        except (OSError, TypeError): pass
    doc = docstring(type(obj) if isinstance(obj,str) else obj)
    if not (sig := display_signature(obj)): return Inspection(text or f'{name}: {type(obj).__name__}\n{doc}'.rstrip())
    label,labels = format_signature(sig)
    try: notes = docments(source, returns=False, sig=sig)
    except (OSError, TypeError): notes = {}
    params = tuple(Parameter(s, notes.get(k) or '') for k,s in labels.items())
    return Inspection(text, (Signature(name+label, params, doc),), _active_parameter(sig.parameters.values(), keys))
