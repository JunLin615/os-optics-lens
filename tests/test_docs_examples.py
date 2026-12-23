"""Documented examples run as written, and the PyPI project description has no broken links.

The shipped help topics (`os-optics-lens help ...`), the README and the retrieval guide show CLI
commands and JSON requests that agents copy verbatim. Each runnable command is executed against an
index built from the checkout, and every fact key a documented request names must exist in that
index. PyPI renders README.md as the project description without rewriting relative links, so every
README link must be absolute or an in-page anchor, and links into this repository must resolve to a
committed file.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from os_optics_lens.build import build_index  # noqa: E402

HELP_TOPICS = sorted((SRC / "os_optics_lens" / "help").glob("*.md"))
DOCUMENTS = [*HELP_TOPICS, ROOT / "README.md", ROOT / "docs" / "RETRIEVAL.md"]
REPOSITORY_BLOB = "https://github.com/JunLin615/os-optics-lens/blob/main/"

FENCE = re.compile(r"^```[A-Za-z]*\n(.*?)^```", re.S | re.M)
PLACEHOLDER = re.compile(r"[A-Z][A-Z0-9_]*(\.\.\.)?|\.\.\.")
FACT_IN_JSON = re.compile(r'"fact":\s*"([^"]+)"')
FACT_IN_FLAG = re.compile(r"--(?:where|target|prefer|fields|fact|range)[ =]'?([a-z_]+\.[a-z0-9_.,=~:]+)")
MARKDOWN_LINK = re.compile(r"\]\(([^)\s]+)\)")

_TMP: tempfile.TemporaryDirectory | None = None
INDEX: Path = Path()


def setUpModule() -> None:
    global _TMP, INDEX
    _TMP = tempfile.TemporaryDirectory(prefix="os-optics-lens-docs-")
    INDEX = Path(_TMP.name) / "index.sqlite"
    build_index(ROOT, INDEX)


def tearDownModule() -> None:
    if _TMP is not None:
        _TMP.cleanup()


def cli(*argv: str, cwd: Path) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("OS_OPTICS_LENS_")}
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run([sys.executable, "-m", "os_optics_lens", "--index", str(INDEX), *argv],
                          capture_output=True, cwd=str(cwd), env=env, timeout=300)


def documented_commands(path: Path) -> list[tuple[int, list[str]]]:
    """Every `os-optics-lens ...` line in the fenced blocks of `path`, as (line number, argv).

    Continuation lines are joined; a trailing comment (`# ...` or prose after a run of spaces) is
    dropped. Synopsis lines (placeholders such as RECORD_ID, [options], <ref>, alternatives with |,
    elided values with ...) and shell redirections are not runnable and are skipped."""
    text = path.read_text(encoding="utf-8")
    commands = []
    for block in FENCE.finditer(text):
        first_line = text[:block.start(1)].count("\n") + 1
        lines = block.group(1).split("\n")
        number = 0
        while number < len(lines):
            start = number
            line = lines[number]
            while line.endswith("\\") and number + 1 < len(lines):
                number += 1
                line = line[:-1].rstrip() + " " + lines[number].strip()
            number += 1
            line = line.strip()
            comment = re.search(r"\s+#|\s{2,}", line)
            tail = line[comment.end():] if comment else ""
            line = line[:comment.start()] if comment else line
            if not line.startswith("os-optics-lens "):
                continue
            if tail.startswith(("[", "<")):  # a synopsis aligned after the command name
                continue
            argv = shlex.split(line)[1:]
            if any(PLACEHOLDER.fullmatch(token) or token.startswith(("[", "<", ">")) or "|" in token
                   or "..." in token for token in argv):
                continue
            commands.append((first_line + start, argv))
    return commands


def runnable(argv: list[str]) -> bool:
    """Commands that need state the documentation sets up elsewhere are covered by other tests:
    `index` subcommands write or read a corpus checkout, a global `--index` names the checkout's
    build/ output, and `--request FILE` names a file the reader writes first."""
    return argv[0] != "index" and "--index" not in argv and "--request" not in argv


def index_fact_keys() -> set[str]:
    with tempfile.TemporaryDirectory() as work:
        proc = cli("fields", "--limit", "100", cwd=Path(work))
    doc = json.loads(proc.stdout)
    assert doc["ok"], doc
    assert doc["result"]["more"] == 0, "raise the --limit above to list every key"
    return set(doc["result"]["fields"])


class DocumentedCommands(unittest.TestCase):
    def test_every_documented_command_runs(self) -> None:
        executed = {}
        for path in DOCUMENTS:
            for line, argv in documented_commands(path):
                if not runnable(argv):
                    continue
                executed[path.name] = executed.get(path.name, 0) + 1
                with self.subTest(document=path.relative_to(ROOT).as_posix(), line=line, argv=argv), \
                        tempfile.TemporaryDirectory() as work:
                    proc = cli(*argv, cwd=Path(work))
                    self.assertEqual(proc.returncode, 0, proc.stdout[:400])
                    if argv[0] != "help" and "--help" not in argv:
                        self.assertIs(json.loads(proc.stdout)["ok"], True)
        # The documents that show commands keep doing so; an extraction regression would make this
        # test vacuous.
        for name in ("quickstart.md", "README.md", "RETRIEVAL.md"):
            self.assertGreater(executed.get(name, 0), 0, name)

    def test_documented_fact_keys_exist_in_the_index(self) -> None:
        keys = index_fact_keys()
        sections = {key.split(".")[0] for key in keys}
        for path in DOCUMENTS:
            text = path.read_text(encoding="utf-8")
            for block in FENCE.finditer(text):
                body = block.group(1)
                found = [m.group(1) for m in FACT_IN_JSON.finditer(body)]
                for match in FACT_IN_FLAG.finditer(body):
                    found.extend(re.split(r"[=~:]", item, maxsplit=1)[0] for item in match.group(1).split(","))
                for key in found:
                    with self.subTest(document=path.relative_to(ROOT).as_posix(), fact=key):
                        # inspect --fields also accepts a whole section such as `first_order`.
                        self.assertTrue(key in keys or key in sections, f"{key} is not an indexed fact key")

    def test_quickstart_compare_example_is_runnable(self) -> None:
        # Issue #152: the quickstart compare example named aperture.f_number, which no record carries.
        commands = [argv for _, argv in documented_commands(SRC / "os_optics_lens" / "help" / "quickstart.md")
                    if argv[0] == "compare"]
        self.assertTrue(commands)
        for argv in commands:
            with tempfile.TemporaryDirectory() as work:
                doc = json.loads(cli(*argv, cwd=Path(work)).stdout)
            self.assertIs(doc["ok"], True, doc)


class PackageDescriptionLinks(unittest.TestCase):
    def test_readme_is_the_package_description(self) -> None:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertRegex(text, r'(?m)^readme = "README\.md"$')

    def test_readme_links_resolve_on_pypi(self) -> None:
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        links = MARKDOWN_LINK.findall(text)
        self.assertTrue(links)
        for target in links:
            with self.subTest(link=target):
                self.assertRegex(target, r"^(https?://|mailto:|#)",
                                 "PyPI does not rewrite relative links; use an absolute URL")
                if target.startswith(REPOSITORY_BLOB):
                    path = target[len(REPOSITORY_BLOB):].split("#", 1)[0]
                    self.assertTrue((ROOT / path).is_file(), f"{path} is not a committed file")

    def test_readme_link_targets_start_the_retrieval_workflow(self) -> None:
        # Issue #183: a pull request that deletes a linked file without editing README.md must still start
        # retrieval.yml, whose plan then runs the link test above.
        workflow = (ROOT / ".github" / "workflows" / "retrieval.yml").read_text(encoding="utf-8")
        block = re.search(r"^    paths:\n((?:      (?:- .*|#.*)\n)+)", workflow, re.M)
        self.assertIsNotNone(block, "retrieval.yml has no pull_request paths list")
        patterns = re.findall(r"^      - '([^']+)'$", block.group(1), re.M)
        self.assertTrue(patterns)

        def covered(path: str) -> bool:
            # GitHub's filter: the last pattern that matches decides, and a leading ! excludes.
            included = False
            for pattern in patterns:
                negated = pattern.startswith("!")
                expression = "".join(".*" if part == "**" else "[^/]*" if part == "*" else re.escape(part)
                                     for part in re.split(r"(\*\*|\*)", pattern.removeprefix("!")))
                if re.fullmatch(expression, path):
                    included = not negated
            return included

        targets = sorted({target[len(REPOSITORY_BLOB):].split("#", 1)[0]
                          for target in MARKDOWN_LINK.findall((ROOT / "README.md").read_text(encoding="utf-8"))
                          if target.startswith(REPOSITORY_BLOB)})
        self.assertTrue(targets)
        for path in targets:
            with self.subTest(link=path):
                self.assertTrue(covered(path), f"{path} is linked from README.md but not in retrieval.yml paths")


if __name__ == "__main__":
    unittest.main()
