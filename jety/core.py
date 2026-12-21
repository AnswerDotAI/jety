"""Combine live Python lookup with ty's static analysis.

`Completer` merges live names and in-cell definitions. It uses live attributes and signatures first, and asks ty about imports and unresolved expressions. `declaration` exposes the type information Jety can send to an analyzer."""
# - title: Interactive completion

import asyncio, tokenize
from collections.abc import Iterator
from types import MethodType, ModuleType, UnionType
from typing import get_args, get_origin

from fastcore.utils import *
from fastcore.pyparse import PySource

from . import live, ty
from .live import Completion, Inspection, Parameter, Signature

__all__ = ['Completer', 'Completion', 'Inspection', 'Parameter', 'Signature', 'declaration', 'analysis_source']

def _module(obj) -> str | None:
    # Stubs often expose the public name only, e.g. pathlib.PosixPath, not pathlib._local.PosixPath.
    mod = obj.__module__
    if not mod or mod=='__main__' or '<locals>' in obj.__qualname__: return
    root = mod.partition('.')[0]
    if (pkg := sys.modules.get(root)) and vars(pkg).get(obj.__name__) is obj: return root
    if isinstance(obj, MethodType): return
    return mod

def _references(code:str):
    "Collect root names and the position after any future imports, even in an unfinished cell."
    names,prev,future,end = {},'',False,None
    for t in live.code_tokens(code):
        if t.type==tokenize.NAME and prev!='.': names[t.string] = None
        if prev=='from' and t.string=='__future__': future = True
        if future and (t.type==tokenize.NEWLINE or t.string==';'):
            end,future = t.end,False
        prev = t.string
    if not end: return names,0
    line,col = end
    at = min(len(code), PySource(code).offsets[line-1]+col)
    if code[at-1]==';':
        while at<len(code) and code[at] in ' \t': at += 1
    return names,at

def _annotation(typ, ns:dict, imports:set) -> str | None:
    if isinstance(typ, str):
        # Leave string annotations to ty. Don't eval them in the live process.
        names,_ = _references(typ)
        for name in names:
            obj = ns.get(name)
            if isinstance(obj, (type, ModuleType)) and (d := _binding(name, obj, ns, imports)): imports.add(d)
        return typ
    if typ is type(None): return 'None'
    if origin := get_origin(typ):
        args = [_annotation(t, ns, imports) for t in get_args(typ)]
        if not args or not all(args): return
        if origin in (UnionType, Union): return ' | '.join(args)
        if base := _annotation(origin, ns, imports): return f"{base}[{', '.join(args)}]"
    if not isinstance(typ, type) or not (mod := _module(typ)): return
    if mod=='builtins': return typ.__qualname__
    imports.add(f'import {mod}')
    return f'{mod}.{typ.__qualname__}'

def _binding(name, obj, ns, imports):
    if isinstance(obj, ModuleType): return f'import {obj.__name__} as {name}'
    if isinstance(obj, partial): obj = obj.func
    if isinstance(obj, FunctionType) and (ret := obj.__annotations__.get('return')) is not None:
        if ref := _annotation(ret, obj.__globals__, imports): return f'def {name}(*args, **kwargs) -> {ref}: ...'
    if isinstance(obj, (type, FunctionType, BuiltinFunctionType, MethodType)):
        if mod := _module(obj): return f'from {mod} import {obj.__name__} as {name}'
        return
    ann = ns.get('__annotations__', {}).get(name)
    base = live.lookup(ns,ann.partition('[')[0]) if isinstance(ann,str) else ann
    if (get_origin(base) or base) is not type(obj): ann = type(obj)
    if ref := _annotation(ann, ns, imports):
        imports.add('import typing as _jety_typing')
        return f'{name} = _jety_typing.cast({ref}, ...)'

def declaration(name:str, obj) -> str | None:
    "Describe one live binding as source for static analysis. Never execute the declaration."
    imports = set()
    if d := _binding(name, obj, {}, imports): return '\n'.join([*sorted(imports), d])

def analysis_source(ns:dict, code:str, pos:int) -> tuple[str,int]:
    "Insert declarations for referenced live bindings into a cell and adjust the cursor position for ty."
    names,at = _references(code)
    imports = set()
    decls = [d for n in names if n in ns and (d := _binding(n, ns[n], ns, imports))]
    prefix = ''.join(d+'\n' for d in [*sorted(imports), *decls])
    if prefix and at and not code[:at].endswith('\n'): prefix = '\n'+prefix
    return code[:at]+prefix+code[at:], pos+len(prefix) if pos>=at else pos

_kinds = {2:'method', 3:'function', 5:'attribute', 6:'variable', 7:'class', 9:'module', 10:'property', 14:'keyword', 17:'file', 19:'folder'}

def _static_items(res:ty.LspResult, ctx:live.CompletionContext) -> Iterator[Completion]:
    for item in (res['items'] if isinstance(res,dict) else res or ()):
        text = item.get('insertText', item['label'])
        if not text.startswith(ctx.part): continue
        if ctx.kind=='key':
            if item.get('kind')==12: yield ctx.item(text+ctx.close, 'value')
            continue
        kind = 'param' if text.endswith('=') else _kinds.get(item.get('kind'), 'variable')
        if ctx.params_only and kind!='param': continue
        if kind=='param' and ctx.kind=='name' and text[:-1] in ctx.keys: continue
        if text=='import' and not ctx.tail[:1].isspace(): text += ' '
        yield ctx.item(text, kind, item.get('detail', ''))

def _merge(ctx:live.CompletionContext, ns:dict, items:list[Completion], res:ty.LspResult) -> list[Completion]:
    "Live matches win ties. Keep each provider's order within a rank."
    if ctx.kind=='key': return items or list(_static_items(res,ctx))
    out = {}
    for item in itertools.chain(items, _static_items(res, ctx)):
        text = item.text
        if text in out or (text.startswith('__') and not ctx.part.startswith('__')): continue
        if item.type=='param': item.rank = 1
        elif ctx.kind=='name' and text in ns: item.rank = 2
        if text.startswith('_'): item.rank += 0.1
        out[text] = item
    return sorted_ex(out.values(), 'rank')

def _documentation(info):
    doc = info.get('documentation', '')
    return doc['value'] if isinstance(doc,dict) else doc

def _signature(name:str, sig:dict) -> Signature:
    label = sig['label']
    if ')' in name: name = name.split('.')[-1]
    if label.startswith(('(', '[')): label = name+label
    params = tuple(Parameter(p['label'], _documentation(p)) for p in sig.get('parameters', ()))
    return Signature(label, params, _documentation(sig))

def _call_info(name:str, fallback:Inspection|None, result:dict|None) -> Inspection:
    if not result: return fallback or Inspection()
    sigs = tuple(_signature(name, s) for s in result['signatures'])
    return Inspection('', sigs, result.get('activeParameter', 0), result.get('activeSignature', 0))

def _hover(result:dict|None) -> Inspection:
    text = result['contents']['value'] if result else ''
    return Inspection('' if text=='Unknown' else text)

_ty_errors = (TimeoutError, OSError, EOFError, RuntimeError)

async def _await_ty(job):
    try: return await asyncio.wrap_future(job)
    except _ty_errors: return None

class Completer:
    "Combine live namespace lookup with static analysis of the current cell."
    def __init__(self,
        ns:dict, # Live namespace, e.g. globals(). Changes are visible on the next request.
        timeout:float=5, # Seconds allowed for a ty request
    ): store_attr()

    def _query(self, method:str, code:str, pos:int, async_:bool):
        if not ty.available(): return None
        source,pos = analysis_source(self.ns,code,pos)
        job = ty.submit(method, source, pos, self.timeout)
        if async_: return _await_ty(job)
        try: return job.result()
        except _ty_errors: return None

    def _complete(self, code:str, pos:int|None, async_:bool=False):
        ctx = live.CompletionContext(code, pos)
        items,static = ctx.candidates(self.ns, check_shadow=ty.available())
        res = None
        if static:
            tail = ctx.close+']' if ctx.kind=='key' and ctx.close else ctx.tail
            res = self._query('completion', ctx.src+tail, len(ctx.src), async_)
        return then(res, lambda r:_merge(ctx, self.ns, items, r))

    def complete(self,
        code:str, # Current cell
        cursor_pos:int=None, # Python character offset, defaulting to the end of the cell
    ) -> list[Completion]:
        "Candidates whose text replaces code[start:end]."
        return self._complete(code, cursor_pos)

    async def acomplete(self, code:str, cursor_pos:int=None) -> list[Completion]:
        "Like complete, yielding the event loop while waiting for ty."
        return await maybe_await(self._complete(code, cursor_pos, async_=True))

    def _inspect(self, code:str, pos:int|None, detail_level:int, async_:bool=False):
        pos = ifnone(pos, len(code))
        name,keys = live.target(code, pos)
        info = None if (ty.available() and live.shadowed(code,name)) else live.inspect_name(self.ns, name, keys, detail_level)
        if info and (not keys or info.signatures): return info
        if keys: return then(self._query('signatureHelp', code, pos, async_), partial(_call_info, name, info))
        return then(self._query('hover', code, pos, async_), _hover)

    def inspect(self, code:str, cursor_pos:int=None, detail_level:int=0) -> Inspection:
        "Inspect the enclosing callable, otherwise the name at the cursor. Use detail_level=1 for live source."
        return self._inspect(code, cursor_pos, detail_level)

    async def ainspect(self, code:str, cursor_pos:int=None, detail_level:int=0) -> Inspection:
        "Like inspect, yielding the event loop while waiting for ty."
        return await maybe_await(self._inspect(code, cursor_pos, detail_level, async_=True))
