# jety

Code completion and signature help for interactive Python, combining live object introspection with optional static analysis from ty.

## Install

```bash
pip install jety        # Live introspection only
pip install 'jety[ty]'  # Adds ty for static analysis and imports
```

Without `ty` installed, `Completer` uses live introspection only and `jety.shutdown()` is a no-op.

## Using Jety

Pass your REPL's namespace to `Completer` once. Jety sees new bindings as each cell runs.

```python
from pathlib import Path
from jety import Completer

ns = {}
c = Completer(ns)
ns['p'] = Path('notes.txt')

c.complete('p.read_t')           # Includes read_text
c.complete('p.read_text().upp')  # Includes upper, without opening the file

info = c.inspect("p.read_text('utf8', ")
info.text                        # Signature and documentation
info.signatures[0].parameters[0].label  # First parameter, including its default
info.active_parameter            # 1
```

Both methods take the current cell and an optional cursor position in Python characters (default: end of cell). `complete` returns a list of `Completion` objects. `inspect` returns an `Inspection` with readable help and a tuple of `Signature` objects.

For a completion `m`, replace `code[m.start:m.end]` with `m.text`. The edit can extend past the cursor. For example, selecting `upper` halfway through `s.uppe` replaces `uppe`, not just `up`. Lower `rank` values come first: parameters, then names in the live namespace, then other matches. Type `__` to see dunder names. Live menu signatures omit annotations and show defaults as `=…` without calling their `repr`.

Inside a call, `inspect` describes the callable. Elsewhere it describes the name at the cursor. Pass `detail_level=1` to request live source. An unknown name gives empty text and no signatures.

Each signature has a `label`, `documentation` and a tuple of `Parameter` objects. Each parameter has a `label` and `documentation`. Jety reads parameter documentation from Fastcore docments on live callables and from ty for static signatures. The `active_signature` and `active_parameter` indices start at zero. An extra positional argument, unmatched keyword or empty signature can leave `active_parameter` unset (`None`).

For a bare name, Jety merges live matches with names defined in the current cell, keeping live details on duplicates. Typing `rang` after defining `range_local` can suggest both `range` and `range_local` before you run the cell. At the start of an argument, Jety suggests keyword parameters. Once you type a prefix, matching names appear too. Jety skips Python suggestions in comments and strings except for dictionary keys.

For attributes and signatures Jety prefers live lookup, including literal indices on built-in lists, tuples and dictionaries. It asks ty about imports, unresolved expressions and names the cell might rebind. For example, in `def f(p: Path):` the annotation determines the suggestions for `p.` even if a previous cell set `p` to a string. A binding in an unrelated scope can also trigger static lookup.

Jety sends ty the cell with declarations for the live bindings it mentions. In the example, ty knows the return type of `Path.read_text`. Jety never calls the method. Introspection can run Python hooks such as `__dir__`.

Chained completions depend on ty knowing the return type. Jety passes on return annotations including strings, generics and unions. For a `Path | None` result, narrow it with `if p is not None:` to see the path's methods. For `paths: list[Path]`, Jety uses the namespace's `__annotations__` while `paths` is still a list. It doesn't sample the elements.

## Async calls and server lifetime

In an async application, use `await c.acomplete(code)` or `await c.ainspect(code)`. They take the same arguments and return the same objects as the synchronous methods. Namespace lookup runs on the caller's thread. Only the wait for ty yields the event loop.

Fastcore's `WarmWorker` serializes static requests to one local `ty server`. It uses the current Python environment, restarts after a directory change and exits after 10 idle seconds. No notebook file or execution history is needed. Call `jety.shutdown()` to release it earlier.

`Completer(ns, timeout=5)` allows five seconds per ty request by default. A stalled server is killed and reaped, `Completer` falls back to live or empty results (`ty.query` raises `TimeoutError`), and the next query starts a fresh server.

## Using the modules independently

Use `jety.live` for runtime introspection without invoking ty. Its completions include dunder names and have no ranking applied.

```python
from jety import live

ns = {'s': 'hello'}
live.complete(ns, 's.up')
live.lookup(ns, 's.upper')                       # Bound method
live.compact_signature(str.split)
live.inspect_name(ns, 's.upper')
live.inspect_name(ns, *live.target("s.split(',', "))  # Selects the second parameter
```

Use `jety.ty.query` for static analysis without a live namespace. It returns the language server's result directly. The optional third argument is a Python character offset.

```python
from jety.ty import query

query('completion', 'from pathlib import Pa')
query('signatureHelp', "str.split('hello', ")
query('hover', 'str.upper')
```

`jety.core` combines both approaches. Use `Completer` for ranked results and automatic fallback, `declaration(name, obj)` for a single declaration or `analysis_source(ns, code, pos)` to see the source and cursor offset Jety sends to ty.

## Development

```bash
uv pip install -e '.[dev]'
ship-test
```

## Versioning

Bump `project.version` in `pyproject.toml` with:

```bash
ship-bump --part 2   # patch
ship-bump --part 1   # minor
ship-bump --part 0   # major
```

## Release

1) Ensure your GitHub issues are labeled (`breaking`, `enhancement`, `bug`).
2) Run:

```bash
ship-release
```

## Acknowledgements

Jety was inspired by [Jedi](https://github.com/davidhalter/jedi), by David Halter and contributors. Much of Jety’s test suite is adapted from Jedi’s [tests](https://github.com/davidhalter/jedi/tree/master/test).
