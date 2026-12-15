# jety

Code completion and signature help for interactive Python, combining live object introspection with ty's static analysis.

## Development

```bash
uv pip install -e '.[dev]'
ship-test
```

## Versioning

Version lives in `jety/__init__.py` as `__version__`.
Bump it with:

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
