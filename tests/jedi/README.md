# Jedi integration fixtures

Adapted from [Jedi's completion corpus](https://github.com/davidhalter/jedi/tree/dee5b68dcd0d76db3c57f293a2b2267b2760f913/test/completion), by David Halter and [contributors](AUTHORS.txt), under the [MIT licence](LICENSE.txt).

The integration tests pass each `.case` file to Jety as an unexecuted cell, with `# %%` separating independent examples after syntax errors. The fixtures contain incomplete and deliberately invalid Python. Keep whitespace, including trailing spaces, intact. The test ID gives the file stem, one-based source line and kind of check.

Each `#?` comment describes the following line. A leading integer is the zero-based cursor column, otherwise the cursor is at the end of the line.

- `#? ['append']`: exact set of suggested names, ignoring order and trailing insertion spaces. `#? []` means no suggestions.
- `#? str()` or `#? int() str()`: check exactly the outer instance types, ignoring generic arguments. A literal counts as its type. For a complete expression at the end of a line, inspect a temporary binding to its result. For example, inspecting `a+b` directly would describe only `b`.
- `#? <class 'int'>` or `#? type[int]`: match the entire first line of inspection text. Use a leading `~` for a prefix such as `#? ~def join(` when the rest of the signature doesn't matter.
- Bare `#?`: expect no inspection label, not an empty completion menu.

The static cases focus on Python annotations, literal expressions, standard library stubs and names visible in the cell. Use annotations rather than legacy `# type:` comments or docstrings. Don't require inference from callers, mutations or unannotated function bodies.

Keep tests for Jety's filtering, edits and recovery on unfinished input. Don't require Jety to emulate Jedi's parser or override ty's handling of scope, name mangling or malformed expressions. For example, a static call tests that supplied keywords disappear, not that Jety reconstructs which parameters positional arguments consumed.

Expectations reflect Jety's case-sensitive prefixes, dunder visibility, existing dictionary quotes and suppression of Python completions inside comments and string text. The ordinary package and stub fixtures resolve from this directory. Stubs take precedence over the corresponding Python source. `passthrough.pyi` supplies the two signatures that `pep0604` imports from other source fixtures.

The port excludes pytest and Django plugin behaviour, third-party plugins, sys.path modifications, multi-root namespace packages and relative imports tied to Jedi's own project. The latter are marked `# relative:` where they share a file with ordinary imports. Jedi's `#!` and `#<` comments test navigation and references, not completion or inspection.
