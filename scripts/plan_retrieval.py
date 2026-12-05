"""Plan the retrieval checks a change needs: the jobs `.github/workflows/retrieval.yml` starts.

The plan compares two commits (`--base`, `--head`) and selects, for each changed path, the checks that read it:
the **Retrieval, index and CLI** and **Yutong retrieval acceptance** suites, and individual test modules or tests
for **Selected retrieval checks**. Documentation selects a check only when the text that check extracts changed,
using the test's own extractor. Without a base, or with `--full`, the plan selects the full set.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Any

CHECKOUT = Path(__file__).resolve().parents[1]
for _path in (CHECKOUT / "src", CHECKOUT / "tests"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

CORE = "Retrieval, index and CLI"
YUTONG = "Yutong retrieval acceptance"
CORE_MODULES = ("test_query_unit", "test_evaluate_unit", "test_build_foundation", "test_build", "test_cli",
                "test_sampled_grid_ranking")
YUTONG_MODULES = ("test_retrieval_yutong",)
DOCS_MODULE = "test_docs_examples"
PLAN_TEST = "test_plan_retrieval"
PLANNER = "scripts/plan_retrieval.py"
OTHER_WORKFLOWS = {"test_contribution_check": "intake.yml", "test_readme_counts": "readme-counts.yml"}
"""Test modules another workflow runs; a change to them or their inputs selects nothing here."""
MODEL_BAND_SCAN = "test_model_band_coverage.StaticScan"
"""The engine-free scan of every Project's source wavelengths against its own model bands."""

FULL_FILES = {".github/workflows/retrieval.yml", PLANNER}
PACKAGE_DIR = "src/os_optics_lens/"
HELP_DIR = f"{PACKAGE_DIR}help/"
README = "README.md"
RETRIEVAL_GUIDE = "docs/RETRIEVAL.md"
RECORD_FORMAT = "docs/RECORD_FORMAT.md"
PYPROJECT = "pyproject.toml"
INTAKE_SCRIPT = "scripts/check_intake.py"
CORPUS_DIRS = ("records/", "licenses/", "acceptance/")
CORPUS_FILES = {"LICENSE"}
ENGINE_NAMES = {"os_optics", "os-optics"}
"""The engine's import name and the command its package installs."""
TARGET = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*")
TOKEN = re.compile(r"[A-Za-z0-9_-]+")
README_LINE = re.compile(r"(?m)^\s*readme\s*=.*$")
BACKTICKED = re.compile(r"(?=(`[^`\n]*`))")
"""Every backtick-delimited span, overlapping ones included: what `` f"`{term}`" in text `` can find."""


class Tree:
    """File contents at one commit."""

    def text(self, path: str) -> str | None:
        raise NotImplementedError

    def paths(self, directory: str) -> list[str]:
        """The entries directly inside `directory` (given with a trailing slash)."""
        raise NotImplementedError


class DictTree(Tree):
    def __init__(self, files: dict[str, str]) -> None:
        self.files = files

    def text(self, path: str) -> str | None:
        return self.files.get(path)

    def paths(self, directory: str) -> list[str]:
        return sorted(p for p in self.files if p.startswith(directory) and "/" not in p[len(directory):])


class GitTree(Tree):
    def __init__(self, root: Path, commit: str) -> None:
        self.root, self.commit = root, commit
        self._texts: dict[str, str | None] = {}

    def text(self, path: str) -> str | None:
        if path not in self._texts:
            proc = subprocess.run(["git", "-C", str(self.root), "cat-file", "blob", f"{self.commit}:{path}"],
                                  capture_output=True, check=False)
            try:
                self._texts[path] = proc.stdout.decode("utf-8") if proc.returncode == 0 else None
            except UnicodeDecodeError:
                self._texts[path] = None
        return self._texts[path]

    def paths(self, directory: str) -> list[str]:
        out = subprocess.check_output(["git", "-C", str(self.root), "ls-tree", "-z", "--name-only", self.commit,
                                       "--", directory])
        return sorted(p for p in out.decode("utf-8").split("\0") if p)


def resolve_commit(root: Path, ref: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}"], text=True,
    ).strip()


def changed_paths(root: Path, base: str, head: str) -> dict[str, str]:
    """Path -> status letter (A, M, D, T) between two commits; a rename counts as a deletion and an addition."""
    data = subprocess.check_output(["git", "-C", str(root), "diff", "--name-status", "--no-renames", "-z",
                                    base, head, "--"]).decode("utf-8").split("\0")
    return {path: status[0] for status, path in zip(data[0::2], data[1::2]) if path}


# Test sources: what each module loads, names and uses -------------------------------------------------------


def _docstrings(tree: ast.AST) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list):
            for statement in body:
                if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
                    found.add(id(statement.value))
    return found


def _strings(node: ast.AST, skip: set[int]) -> set[str]:
    return {n.value for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip}


def _imports(node: ast.AST) -> set[str]:
    names = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Import):
            names.update(alias.name for alias in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module:
            names.add(n.module)
            names.update(f"{n.module}.{alias.name}" for alias in n.names)
    return names


@dataclass
class Source:
    """One file under tests/ at the head commit."""

    path: str
    text: str
    tree: ast.Module | None = field(init=False)

    def __post_init__(self) -> None:
        try:
            self.tree = ast.parse(self.text)
        except (SyntaxError, ValueError):
            self.tree = None

    @property
    def stem(self) -> str:
        return PurePosixPath(self.path).stem

    @property
    def is_test_module(self) -> bool:
        return self.stem.startswith("test_")

    @cached_property
    def docstrings(self) -> set[int]:
        return _docstrings(self.tree) if self.tree else set()

    @cached_property
    def strings(self) -> set[str]:
        """String constants other than docstrings."""
        return _strings(self.tree, self.docstrings) if self.tree else set()

    @cached_property
    def segments(self) -> set[str]:
        """The `/`-separated parts of every string constant: file and directory names the module uses."""
        return {part for value in self.strings for part in value.split("/") if part}

    @cached_property
    def imports(self) -> set[str]:
        return _imports(self.tree) if self.tree else set()

    @cached_property
    def tokens(self) -> set[str]:
        return set(TOKEN.findall(self.text))

    def names(self, word: str) -> bool:
        """Whether the text names `word` as `rg -w` would (letters, digits, `_` and `-` bound a word)."""
        if TOKEN.fullmatch(word):
            return word in self.tokens
        return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", self.text) is not None

    def loads(self, path: str) -> bool:
        """Whether this module imports `path` (a test helper) or names the file in a path it builds."""
        name = PurePosixPath(path)
        module = name.with_suffix("").as_posix().replace("/", ".")
        if name.suffix == ".py" and (module in self.imports or (
                name.parent.as_posix() == "tests" and name.stem in {i.split(".")[0] for i in self.imports})):
            return True
        return name.name in self.segments

    @cached_property
    def engine_names(self) -> set[str]:
        """Module-level functions and names that reach the engine, such as `ENGINE = find_spec("os_optics")` or
        `ENGINE = engine_binary()` for a function that looks up the `os-optics` command."""
        names: set[str] = set()
        while True:
            found = set(names)
            for node in self.tree.body if self.tree else []:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and _mentions_engine(node, names):
                    found.add(node.name)
                elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None and _mentions_engine(
                        node.value, names):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    found.update(t.id for t in targets if isinstance(t, ast.Name))
            if found == names:
                return names
            names = found

    def uses_engine(self, qualname: str | None = None) -> bool:
        """Whether the module, or the named class or method, uses `os-optics` when it is installed."""
        if self.tree is None:
            return True
        if qualname is None:
            return _mentions_engine(self.tree, set())
        node: ast.AST = self.tree
        for part in qualname.split("."):
            node = next((n for n in getattr(node, "body", [])
                         if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name == part), None)
            if node is None:
                return _mentions_engine(self.tree, set())
            if _mentions_engine(node, self.engine_names):
                return True
        return False

    def test_methods(self) -> list[tuple[str, ast.FunctionDef]]:
        """(`Class.method`, node) for every `test*` method of a class in the module, in source order."""
        found = []
        for node in self.tree.body if self.tree else []:
            if isinstance(node, ast.ClassDef):
                found += [(f"{node.name}.{item.name}", item) for item in node.body
                          if isinstance(item, ast.FunctionDef) and item.name.startswith("test")]
        return found


def _mentions_engine(node: ast.AST, names: set[str]) -> bool:
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and n.value in ENGINE_NAMES:
            return True
        if isinstance(n, ast.Name) and n.id in names:
            return True
        if isinstance(n, (ast.Import, ast.ImportFrom)) and any(
                name == "os_optics" or name.startswith("os_optics.") for name in _imports(n)):
            return True
    return False


class Tests:
    """The test sources at the head commit."""

    def __init__(self, tree: Tree) -> None:
        # The planner's test uses synthetic paths and records; it reads no committed record or test helper.
        self.sources = {path: Source(path, text) for path in tree.paths("tests/")
                        if path.endswith(".py") and path != f"tests/{PLAN_TEST}.py"
                        and (text := tree.text(path)) is not None}
        self.by_stem = {source.stem: source for source in self.sources.values()}

    def loaders(self, path: str) -> set[str]:
        """Test modules that load `path`, directly or through other helpers."""
        found: set[str] = set()
        pending = [path]
        while pending:
            current = pending.pop()
            for source in self.sources.values():
                if source.path != current and source.path not in found and source.loads(current):
                    found.add(source.path)
                    pending.append(source.path)
        return {PurePosixPath(p).stem for p in found if self.sources[p].is_test_module}

    def with_loaders(self, paths: Iterable[str]) -> set[str]:
        """The test modules among `paths` and every test module that loads one of them."""
        stems = set()
        for path in paths:
            stem = PurePosixPath(path).stem
            if stem in self.by_stem and self.by_stem[stem].is_test_module:
                stems.add(stem)
            stems |= self.loaders(path)
        return stems

    def methods_reading(self, module: str, filename: str) -> list[str]:
        """`module.Class.method` for each test method that names `filename` in a path it builds."""
        source = self.by_stem.get(module)
        if source is None:
            return []
        return [f"{module}.{qualname}" for qualname, node in source.test_methods()
                if any(filename in value.split("/") for value in _strings(node, source.docstrings))]

    def matching(self, module: str, pattern: str) -> list[str]:
        """`module.Class.method` for each test whose id contains `pattern`, as `python -m unittest -k` selects.

        A method is named once, by the class that defines it."""
        source = self.by_stem.get(module)
        if source is None:
            return []
        return [f"{module}.{qualname}" for qualname, _ in source.test_methods()
                if pattern in f"{module}.{qualname}"]


# Documented examples, read with the tests' own extractors --------------------------------------------------


class _Text:
    """A stand-in for a Path whose `read_text` returns given text, for extractors that take a path."""

    def __init__(self, text: str) -> None:
        self._text = text

    def read_text(self, encoding: str = "utf-8") -> str:
        return self._text


def documented(text: str | None) -> tuple[frozenset, frozenset]:
    """(commands, fact keys) as `test_docs_examples` extracts them from one document.

    Commands are not filtered by `runnable`: the quickstart compare test runs every compare command."""
    if text is None:
        return frozenset(), frozenset()
    import test_docs_examples as docs

    commands = frozenset(tuple(argv) for _, argv in docs.documented_commands(_Text(text)))
    keys = set()
    for block in docs.FENCE.finditer(text):
        body = block.group(1)
        keys.update(m.group(1) for m in docs.FACT_IN_JSON.finditer(body))
        for match in docs.FACT_IN_FLAG.finditer(body):
            keys.update(re.split(r"[=~:]", item, maxsplit=1)[0] for item in match.group(1).split(","))
    return commands, frozenset(keys)


def readme_links(text: str | None) -> frozenset[str]:
    if text is None:
        return frozenset()
    import test_docs_examples as docs

    return frozenset(docs.MARKDOWN_LINK.findall(text))


def single_queries(text: str | None) -> list[str]:
    """The single-query requests `test_query_unit` runs from a document, as canonical JSON."""
    if text is None:
        return []
    from test_query_unit import documented_single_queries

    return sorted(json.dumps(request, sort_keys=True) for request in documented_single_queries(text))


def backticked(text: str | None) -> frozenset[str]:
    return frozenset(BACKTICKED.findall(text or ""))


def readme_settings(text: str | None) -> list[str]:
    return [line.strip() for line in README_LINE.findall(text or "")]


def engine_version(text: str | None) -> str | None:
    """The `ENGINE_VERSION` string `scripts/check_intake.py` pins."""
    try:
        tree = ast.parse(text or "")
    except SyntaxError:
        return None
    for node in tree.body:
        if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "ENGINE_VERSION"
                                                 for t in node.targets)
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            return node.value.value
    return None


# Selection --------------------------------------------------------------------------------------------------


@dataclass
class Selection:
    core: bool = False
    yutong: bool = False
    targets: set[str] = field(default_factory=set)
    reasons: dict[str, list[str]] = field(default_factory=dict)

    def add(self, path: str, *checks: str) -> None:
        for check in checks:
            if check == CORE:
                self.core = True
            elif check == YUTONG:
                self.yutong = True
            else:
                self.targets.add(check)
            listed = self.reasons.setdefault(path, [])
            if check not in listed:
                listed.append(check)

    def add_modules(self, path: str, modules: Iterable[str]) -> None:
        """Select test modules, through the suite that runs them when it is one of the two retrieval suites."""
        for module in sorted(modules):
            if module in CORE_MODULES:
                self.add(path, CORE)
            elif module in YUTONG_MODULES:
                self.add(path, YUTONG)
            elif module not in OTHER_WORKFLOWS:
                self.add(path, module)

    def full(self, path: str) -> None:
        self.add(path, CORE, YUTONG, DOCS_MODULE, PLAN_TEST)


class Planner:
    def __init__(self, changes: dict[str, str], base: Tree, head: Tree, tests: Tests) -> None:
        self.changes, self.base, self.head, self.tests = changes, base, head, tests
        self.selection = Selection()

    def changed(self, path: str, extract: Callable[[str | None], Any]) -> bool:
        return extract(self.base.text(path)) != extract(self.head.text(path))

    @cached_property
    def planner(self) -> Source:
        return Source(PLANNER, self.head.text(PLANNER) or "")

    @cached_property
    def documents(self) -> list[str]:
        """The documents `test_docs_examples` runs, at the head commit."""
        return [p for p in self.head.paths(HELP_DIR) if p.endswith(".md")] + [README, RETRIEVAL_GUIDE]

    @cached_property
    def documented_tokens(self) -> set[str]:
        """Every word of every runnable documented command."""
        words = set()
        for path in self.documents:
            for argv in documented(self.head.text(path))[0]:
                for token in argv:
                    words.update(TOKEN.findall(token))
        return words

    @cached_property
    def linked_paths(self) -> set[str]:
        import test_docs_examples as docs

        return {link[len(docs.REPOSITORY_BLOB):].split("#", 1)[0]
                for link in readme_links(self.head.text(README)) if link.startswith(docs.REPOSITORY_BLOB)}

    def plan(self) -> Selection:
        for path in sorted(self.changes):
            self.selection.reasons.setdefault(path, [])
            self.select(path, self.changes[path])
            if self.changes[path] == "D" and path in self.linked_paths:
                self.selection.add(path, DOCS_MODULE)  # README links must name committed files
        return self.selection

    def select(self, path: str, status: str) -> None:
        add = self.selection.add
        if path in FULL_FILES:
            self.selection.full(path)
        elif path.startswith(HELP_DIR) and "/" not in path[len(HELP_DIR):] and path.endswith(".md"):
            add(path, *self.tests.matching("test_cli", "help"))
            if status in ("A", "D") or self.changed(path, documented):
                add(path, DOCS_MODULE)
        elif path.startswith(PACKAGE_DIR):
            add(path, CORE, YUTONG, DOCS_MODULE)
        elif path == README:
            if self.changed(path, documented) or self.changed(path, readme_links):
                add(path, DOCS_MODULE)
        elif path == RETRIEVAL_GUIDE:
            if self.changed(path, documented):
                add(path, DOCS_MODULE)
            if self.changed(path, single_queries):
                add(path, *(self.tests.methods_reading("test_query_unit", "RETRIEVAL.md") or ["test_query_unit"]))
        elif path == RECORD_FORMAT:
            if self.changed(path, backticked):
                add(path, *(self.tests.methods_reading("test_build_foundation", "RECORD_FORMAT.md")
                            or ["test_build_foundation"]))
        elif path.startswith("records/"):
            self.select_record(path)
        elif path.startswith(CORPUS_DIRS) or path in CORPUS_FILES:
            add(path, CORE, YUTONG)
        elif path.startswith("tests/"):
            if PurePosixPath(path).stem == PLAN_TEST or self.planner.loads(path):
                add(path, PLAN_TEST)  # the planner runs the extractors of the documentation tests
            if PurePosixPath(path).stem != PLAN_TEST:
                self.selection.add_modules(path, self.tests.with_loaders([path]))
        elif path.startswith("scripts/"):
            self.selection.add_modules(path, self.tests.loaders(path))
        elif path == PYPROJECT and self.changed(path, readme_settings):
            add(path, DOCS_MODULE)

    def select_record(self, path: str) -> None:
        parts = path.split("/")
        add = self.selection.add
        add(path, CORE, YUTONG, MODEL_BAND_SCAN)
        if len(parts) < 3:
            return
        collection = parts[1]
        record = parts[2] if len(parts) > 3 else None
        modules = set()
        for source in self.tests.sources.values():
            if source.stem == PLAN_TEST or not (collection in source.segments or (record and source.names(record))):
                continue
            # A module that names the collection or record; for a helper, the modules that load it.
            modules |= {source.stem} if source.is_test_module else self.tests.loaders(source.path)
        self.selection.add_modules(path, modules)
        if record and record in self.documented_tokens:
            add(path, DOCS_MODULE)


def finish(selection: Selection, tests: Tests) -> dict[str, Any]:
    """The ordered targets after dropping those a selected suite or module already runs."""
    covered = (set(CORE_MODULES) if selection.core else set()) | (set(YUTONG_MODULES) if selection.yutong else set())
    modules = {t for t in selection.targets if "." not in t}
    targets = sorted(t for t in selection.targets
                     if t.split(".")[0] not in covered and ("." not in t or t.split(".")[0] not in modules))
    for target in targets:
        if not TARGET.fullmatch(target):
            raise ValueError(f"not a unittest target: {target!r}")
    engine = False
    for target in targets:
        module, _, qualname = target.partition(".")
        source = tests.by_stem.get(module)
        if source is not None and (source.uses_engine(qualname or None) or any(
                tests.by_stem[m].uses_engine() for m in tests.by_stem if source.loads(tests.by_stem[m].path))):
            engine = True
    return {
        "core": selection.core, "yutong": selection.yutong, "targets": targets, "engine": engine,
        "reasons": {path: checks for path, checks in sorted(selection.reasons.items())},
    }


def plan(changes: dict[str, str] | None, base: Tree | None, head: Tree, *, full: str | None = None) -> dict[str, Any]:
    """The retrieval checks for `changes` (path -> git status letter); None or `full` selects the full set."""
    tests = Tests(head)
    if changes is None or base is None or full is not None:
        selection = Selection()
        selection.full(full or "no comparison base")
        result = finish(selection, tests)
        result["full"] = full or "no comparison base"
    else:
        result = finish(Planner(changes, base, head, tests).plan(), tests)
        result["full"] = None
        if any(changes.get(p) for p in FULL_FILES):
            result["full"] = ", ".join(f"{p} changed" for p in sorted(FULL_FILES) if p in changes)
    result.update(core_modules=list(CORE_MODULES), yutong_modules=list(YUTONG_MODULES),
                  engine_version=engine_version(head.text(INTAKE_SCRIPT)))
    return result


def print_plan(result: dict[str, Any]) -> None:
    jobs = [name for name, on in ((CORE, result["core"]), (YUTONG, result["yutong"])) if on]
    if result["targets"]:
        jobs.append(f"Selected retrieval checks ({len(result['targets'])})")
    print(f"Lens retrieval plan: {'; '.join(jobs) if jobs else 'no retrieval checks'}.")
    if result["full"]:
        print(f"Full set: {result['full']}.")
    for target in result["targets"]:
        print(f"  {target}")
    if result["engine"]:
        print(f"Selected checks use os-optics {result['engine_version']}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repo", type=Path, default=CHECKOUT, help="the Git checkout to compare (default: this one)")
    parser.add_argument("--base", help="compare against this commit; without it the plan selects the full set")
    parser.add_argument("--head", default="HEAD", help="the commit to check (default: HEAD)")
    parser.add_argument("--full", action="store_true", help="select the full set whatever changed")
    parser.add_argument("--output", type=Path, help="write the plan as JSON to this file")
    args = parser.parse_args()
    try:
        head = resolve_commit(args.repo, args.head)
        base = resolve_commit(args.repo, args.base) if args.base is not None else None
        changes = changed_paths(args.repo, base, head) if base is not None else None
    except subprocess.CalledProcessError:
        parser.error(f"could not compare {args.base!r} with {args.head!r} in {args.repo}")
    result = plan(changes, GitTree(args.repo, base) if base else None, GitTree(args.repo, head),
                  full="--full" if args.full else None)
    result = {"base": base, "head": head, "changed": None if changes is None else len(changes), **result}
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print_plan(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
