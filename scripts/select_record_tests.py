"""Select the regression modules that a record or test-helper change needs.

Read changed repository paths, one per line, on standard input and print the test modules to run, one per line.
With `--all`, print every module that no other job runs instead, for the full regression suite.
A changed record is one whose directory under `records/` or whose original-source entry under
`maintenance/provenance/` changed. For each changed record this selects:

- the modules that read the record's collection: an intake manifest `maintenance/manifests/intake-NNNN.json`
  that accepts the record, read through `corpus_samples` as `samples(N)` or `sample_ids(N)`;
- the modules that name the record ID.

For a changed or deleted test module it selects the modules that import it.

The intake check owns `test_contribution_check`, and the retrieval suites run their own modules and the documented
examples for every record change, so those modules are never printed (`RUN_ELSEWHERE`). A module whose collection
numbers cannot be read from its source is selected for every record change.

Standard library only: the retrieval plan job runs it before it installs anything.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READERS = frozenset({"samples", "sample_ids"})
"""The `corpus_samples` functions that read a collection by its manifest number."""
RUN_ELSEWHERE = frozenset({
    "test_contribution_check",  # Lens intake
    "test_query_unit", "test_evaluate_unit", "test_build_foundation", "test_build", "test_cli",
    "test_sampled_grid_ranking", "test_retrieval_mirrorless", "test_docs_examples",  # Retrieval suites
})
"""Modules that another job runs for every record change."""
RECORD_PATH = re.compile(r"^(?:records/[0-9a-f]{2}/(lens-[0-9a-f]{12})(?:/|$)"
                         r"|maintenance/provenance/[0-9a-f]{2}/(lens-[0-9a-f]{12})\.json$)")
TEST_MODULE = re.compile(r"^tests/(test_\w+)\.py$")
MANIFEST = re.compile(r"^intake-(\d{4})\.json$")
EVERY_RECORD = None
"""The collections of a module whose collection numbers could not be read: it reads every record."""


def changed_records(paths: list[str]) -> set[str]:
    """The record IDs whose record directory or original-source entry a changed path belongs to."""
    found = set()
    for path in paths:
        match = RECORD_PATH.match(path)
        if match:
            found.add(match.group(1) or match.group(2))
    return found


def collections_of(record_ids: set[str], root: Path = ROOT) -> set[int]:
    """The numbers of the intake manifests that accept one of the records."""
    numbers = set()
    for path in sorted((root / "maintenance" / "manifests").glob("intake-*.json")):
        match = MANIFEST.match(path.name)
        try:
            accepted = json.loads(path.read_bytes()).get("accepted_record_ids") or []
        except (ValueError, AttributeError):
            continue  # a malformed manifest is selected by its own change and reported by the corpus loader
        if match and record_ids.intersection(accepted):
            numbers.add(int(match.group(1)))
    return numbers


def _constant_ints(node: ast.AST) -> set[int] | None:
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    values = value if isinstance(value, (tuple, list, set, frozenset)) else (value,)
    if all(isinstance(item, int) and not isinstance(item, bool) for item in values):
        return set(values)
    return None


def read_collections(source: str) -> set[int] | None:
    """The manifest numbers a test module passes to `samples` or `sample_ids`, or None when one cannot be read.

    An argument is an integer literal, a module-level name bound once to integer literals or a tuple or list of
    them, a loop or comprehension variable over such a value, or a parameter of a function that passes it on to a
    reader; calls of that function count as reader calls.
    """
    tree = ast.parse(source)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    constants: dict[str, set[int] | None] = {}
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        for target in targets:
            if isinstance(target, ast.Name):
                # A name bound twice could hold either value: it is unreadable.
                constants[target.id] = None if target.id in constants else _constant_ints(node.value)

    def enclosing(node: ast.AST) -> list[ast.AST]:
        chain = []
        while node in parents:
            node = parents[node]
            chain.append(node)
        return chain

    def resolve(node: ast.AST) -> set[int] | tuple[str, str] | None:
        if isinstance(node, ast.Starred):
            return resolve(node.value)
        if not isinstance(node, ast.Name):
            return _constant_ints(node)
        for scope in enclosing(node):
            generators = scope.generators if isinstance(scope, (ast.ListComp, ast.SetComp, ast.GeneratorExp,
                                                                  ast.DictComp)) else []
            loops = [(g.target, g.iter) for g in generators]
            if isinstance(scope, ast.For):
                loops.append((scope.target, scope.iter))
            for target, iterable in loops:
                if isinstance(target, ast.Name) and target.id == node.id:
                    return resolve(iterable)
            if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
                arguments = scope.args
                names = [a.arg for a in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs)]
                names += [a.arg for a in (arguments.vararg,) if a is not None]
                if node.id in names:
                    return ("parameter", scope.name)
                return None if any(isinstance(n, ast.Name) and n.id == node.id and isinstance(n.ctx, ast.Store)
                                   for n in ast.walk(scope)) else constants.get(node.id)
        return constants.get(node.id)

    readers = {alias.asname or alias.name for node in ast.walk(tree)
               if isinstance(node, ast.ImportFrom) and node.module == "corpus_samples"
               for alias in node.names if alias.name in READERS}
    numbers: set[int] = set()
    changed = True
    while changed:
        changed = False
        numbers = set()
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            func = call.func
            if not (isinstance(func, ast.Name) and func.id in readers or isinstance(func, ast.Attribute)
                    and func.attr in READERS and isinstance(func.value, ast.Name) and func.value.id == "corpus_samples"):
                continue
            for argument in [*call.args, *(k.value for k in call.keywords)]:
                found = resolve(argument)
                if isinstance(found, tuple):
                    if found[1] not in readers:
                        readers.add(found[1])
                        changed = True
                elif found is None:
                    return EVERY_RECORD
                else:
                    numbers |= found
    return numbers


def record_test_modules(paths: list[str], root: Path = ROOT) -> list[str]:
    """The test modules, by name, that the changed records of `paths` need."""
    records = changed_records(paths)
    if not records:
        return []
    collections = collections_of(records, root)
    names = re.compile(r"(?<![0-9a-z-])(?:" + "|".join(sorted(records)) + r")(?![0-9a-z])")
    selected = []
    for path in _modules(root):
        source = path.read_text(encoding="utf-8")
        read = read_collections(source)
        if read is EVERY_RECORD or read & collections or names.search(source):
            selected.append(path.stem)
    return selected


def _modules(root: Path) -> list[Path]:
    return [path for path in sorted((root / "tests").glob("test_*.py")) if path.stem not in RUN_ELSEWHERE]


def importing_modules(paths: list[str], root: Path = ROOT) -> list[str]:
    """The test modules, by name, that import a changed or deleted test module of `paths`."""
    changed = sorted(match.group(1) for match in map(TEST_MODULE.match, paths) if match)
    if not changed:
        return []
    imports = re.compile(r"^\s*(?:from|import)\s+(?:" + "|".join(changed) + r")\b", re.M)
    return [path.stem for path in _modules(root) if imports.search(path.read_text(encoding="utf-8"))]


def main() -> int:
    if sys.argv[1:] == ["--all"]:
        selected = {path.stem for path in _modules(ROOT)}
    else:
        paths = [line.strip() for line in sys.stdin if line.strip()]
        selected = {*record_test_modules(paths), *importing_modules(paths)}
    for module in sorted(selected):
        print(module)
    return 0


if __name__ == "__main__":
    sys.exit(main())
