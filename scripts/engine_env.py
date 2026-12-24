"""Create a virtual environment with one selected os-optics source, for the checks that use the engine.

    python scripts/engine_env.py ENV                       the current main, resolved once
    python scripts/engine_env.py ENV --engine REVISION     a full commit, or a branch by name
    python scripts/engine_env.py ENV --engine CHECKOUT     a local checkout with its uncommitted changes
    python scripts/engine_env.py ENV --sources FILE        the os-optics entry of a source selection

Run every test module and intake shard of one run with the Python of ENV: they share this one build. The command
prints what it installed and writes the same JSON to ENV/engine.json, which --sources accepts again. A checkout is
exported to a temporary directory and never written to. A source that is missing, wrong or changed since it was
selected is an error, never replaced by a package-index release, and leaves no ENV behind. The intake check keeps
its own rule: it runs only on a commit installed from the engine repository, not on a checkout or a wheel.

A selection file holds `commits.os-optics`, a commit or `{"commit", "repo", "path", "tree", "local_edits"}`, and
optionally `builds.os-optics`, `{"commit", "version", "path", "sha256"}` of a wheel, which is then installed.
A relative `path` starts from the folder of the file. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import venv
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.check_intake import ENGINE_REF, ENGINE_REPOSITORY, resolve_engine_commit  # noqa: E402

NAME = "os-optics"
COMMIT = re.compile(r"[0-9a-f]{40}")
PROBE = (f"import json, os_optics; from importlib.metadata import distribution; d = distribution('{NAME}'); "
         "print(json.dumps([d.version, os_optics.__file__, d.read_text('direct_url.json')]))")


class SourceError(Exception):
    """The selected engine source cannot be used; the message says why."""


def run(*command: Any, env: dict[str, str] | None = None) -> str:
    """The standard output of a command. A failure raises SourceError with its error output."""
    done = subprocess.run([str(part) for part in command], env={**os.environ, **(env or {})}, text=True,
                          stdin=subprocess.DEVNULL, capture_output=True)
    if done.returncode:
        raise SourceError(f"{NAME}: {' '.join(map(str, command[:6]))} failed:\n{(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


class Checkout:
    """A local os-optics checkout. Its uncommitted contents are written as Git objects to `scratch`, not to it."""

    def __init__(self, path: str | Path, scratch: Path) -> None:
        self.path = Path(run("git", "-C", path, "rev-parse", "--show-toplevel"))
        self.scratch = scratch
        objects = run("git", "-C", path, "rev-parse", "--path-format=absolute", "--git-path", "objects")
        (scratch / "objects").mkdir()
        self.env = {"GIT_INDEX_FILE": str(scratch / "index"), "GIT_OBJECT_DIRECTORY": str(scratch / "objects"),
                    "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}

    def git(self, *args: str) -> str:
        return run("git", "-C", self.path, *args, env=self.env)

    def describe(self) -> dict[str, Any]:
        """The current commit and, when files differ from it, the tree of the contents and the changed files."""
        commit = self.git("rev-parse", "HEAD")
        self.git("read-tree", commit)
        self.git("add", "--all")
        tree = self.git("write-tree")
        edits = self.git("diff-tree", "-r", "-z", "--name-only", "--no-renames", commit, tree)
        entry = {"repo": ENGINE_REPOSITORY, "commit": commit, "from": "checkout", "path": str(self.path)}
        return {**entry, "tree": tree, "local_edits": edits.strip("\0").split("\0")} if edits else entry

    def export(self, revision: str) -> Path:
        """The files of a commit or tree, in a directory outside the checkout."""
        archive, target = self.scratch / "source.tar", self.scratch / "source"
        self.git("archive", "--format=tar", f"--output={archive}", revision)
        with tarfile.open(archive) as files:
            files.extractall(target, filter="data")
        return target


def select(engine: str, scratch: Path) -> dict[str, Any]:
    """The `commits` entry of a full commit, a checkout directory or a branch."""
    if COMMIT.fullmatch(engine):
        return {"repo": ENGINE_REPOSITORY, "commit": engine, "from": "commit"}
    if Path(engine).is_dir():
        return Checkout(engine, scratch).describe()
    try:
        return {"repo": ENGINE_REPOSITORY, "commit": resolve_engine_commit(engine), "from": engine}
    except subprocess.CalledProcessError as exc:
        raise SourceError(f"cannot read the branches of {ENGINE_REPOSITORY}: {exc.stderr.strip()}") from None
    except RuntimeError as exc:
        raise SourceError(f"{exc}; --engine takes a branch, a full commit or a checkout directory") from None


def read_selection(path: Path) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """The `commits` and `builds` entries of os-optics in a selection file; the build only when it names a wheel."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        source = (document.get("commits") or {}).get(NAME)
        build = (document.get("builds") or {}).get(NAME)
    except (OSError, ValueError, AttributeError) as exc:
        raise SourceError(f"{path} is not a source selection: {exc}") from None
    source = {"commit": source} if isinstance(source, str) else source
    build = build if build and build.get("path") else None
    if not source and not build:
        raise SourceError(f"{path} selects no {NAME} source")
    if source and not COMMIT.fullmatch(str(source.get("commit"))):
        raise SourceError(f"{path}: commits.{NAME} names no full commit")
    if source and build and build.get("commit") != source["commit"]:
        raise SourceError(f"{path}: builds.{NAME} was built from {build.get('commit')}, not from {source['commit']}")
    for entry in (source, build):
        if entry and entry.get("path"):
            entry["path"] = str(path.absolute().parent / entry["path"])  # an absolute path stays as it is
    return source, build


def source_url(source: dict[str, Any] | None, build: dict[str, Any] | None, scratch: Path) -> str:
    """The URL pip installs: a verified wheel, the exported files of a checkout, or the commit in its repository."""
    if build:
        wheel = Path(build["path"])
        if not wheel.is_file():
            raise SourceError(f"the {NAME} wheel {wheel} does not exist")
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        if digest != build.get("sha256"):
            raise SourceError(f"the {NAME} wheel {wheel} has SHA-256 {digest}, "
                              f"the selection names {build.get('sha256')}")
        return wheel.resolve().as_uri()
    if not source.get("path"):
        if source.get("local_edits"):
            raise SourceError(f"{NAME} is selected with local edits but without the path of its checkout")
        return f"git+{source.get('repo') or ENGINE_REPOSITORY}@{source['commit']}"
    checkout = Checkout(source["path"], scratch)
    revision = source["commit"] + "^{commit}"
    if source.get("local_edits"):
        revision = checkout.describe().get("tree")
        if revision is None or revision != source.get("tree"):
            raise SourceError(f"the {NAME} checkout {checkout.path} changed since it was selected; select it again")
    return checkout.export(revision).as_uri()


def create(target: Path, source: dict[str, Any] | None, build: dict[str, Any] | None, scratch: Path) -> dict[str, Any]:
    """Create the environment `target` with the engine and its dependencies, and return what it holds."""
    url = source_url(source, build, scratch)
    venv.create(target, with_pip=True)
    python = target.absolute() / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    # Naming the project makes pip refuse a source of another one, which could bring a released engine with it.
    run(python, "-I", "-m", "pip", "install", "--quiet", "--disable-pip-version-check", f"{NAME} @ {url}")
    version, path, origin = json.loads(run(python, "-I", "-c", PROBE))
    if origin is None:  # pip records the URL of everything but a package-index release
        raise SourceError(f"pip installed {NAME} {version} from a package index, not from {url}")
    if build and build.get("version") not in (None, version):
        raise SourceError(f"the {NAME} wheel has version {version}, the selection names {build['version']}")
    result = {"commits": {NAME: source}} if source else {}
    if build:
        result["builds"] = {NAME: build}
    return {**result, "installed": {NAME: {"version": version, "path": path}}, "python": str(python)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("env", type=Path, metavar="ENV", help="new or empty directory for the environment")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--engine", default=ENGINE_REF, metavar="REVISION|CHECKOUT",
                        help=f"full commit, branch or local checkout (default: {ENGINE_REF})")
    choice.add_argument("--sources", type=Path, metavar="FILE", help="source selection that names os-optics")
    args = parser.parse_args(argv)
    if args.env.exists() and (not args.env.is_dir() or any(args.env.iterdir())):
        parser.error(f"{args.env} must be new or empty")
    with tempfile.TemporaryDirectory(prefix="os-optics-lens-engine-") as scratch:
        selecting, installing = Path(scratch, "select"), Path(scratch, "install")
        selecting.mkdir()
        installing.mkdir()
        try:
            source, build = (read_selection(args.sources) if args.sources else (select(args.engine, selecting), None))
            result = create(args.env, source, build, installing)
        except BaseException as exc:
            shutil.rmtree(args.env, ignore_errors=True)
            if isinstance(exc, SourceError):
                parser.exit(1, f"error: {exc}\n")
            raise
    text = json.dumps(result, indent=2)
    (args.env / "engine.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
