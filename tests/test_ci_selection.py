"""What the retrieval workflow runs: its trigger, plan and result steps, and the runner.

The plan tests execute the shell of the plan step in .github/workflows/retrieval.yml in a small Git repository, with
a real merge commit for each change. The repository holds one real record of the corpus and the real intake
manifests and test modules. The tests need bash and Git, not network access or os-optics.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import select_record_tests  # noqa: E402

LENS = "lens-0a0000000001"
RECORD = f"records/0a/{LENS}/record.json"
REAL = "lens-0339c4819554"
"""A real record of the corpus, whose collection (intake-0004) optical regression modules read."""
REAL_RECORD = f"records/03/{REAL}/record.json"
REAL_SOURCE = f"maintenance/provenance/03/{REAL}.json"
ENGINE_USE = re.compile(r"""os_optics([.\"']|$)|(?:import|from)[ \t]+os_optics(?:[ \t,]|$)|OS_OPTICS_BIN""", re.M)
"""The pattern of the plan's search for the modules that use os-optics."""


def workflow_text() -> str:
    return (ROOT / ".github" / "workflows" / "retrieval.yml").read_text(encoding="utf-8")


def workflow_step(name: str) -> str:
    """The shell of the retrieval workflow step with this name."""
    step = workflow_text().split(f"- name: {name}\n", 1)[1].split("\n        run: |\n", 1)[1]
    return textwrap.dedent(re.match(r"(?:(?: {10}.*)?\n)+", step).group(0))


@unittest.skipUnless(shutil.which("bash") and os.name == "posix", "needs bash")
class Repository(unittest.TestCase):
    """A repository with the files the plan reads, and a topic branch merged into it."""

    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.scratch = Path(scratch.name)
        cls.template = cls.scratch / "template"
        for name in ("scripts", "tests", "docs", "src/os_optics_lens/help"):
            shutil.copytree(ROOT / name, cls.template / name, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("README.md", REAL_SOURCE, f"records/03/{REAL}"):
            (cls.template / name).parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if (ROOT / name).is_dir() else shutil.copy)(ROOT / name, cls.template / name)
        shutil.copytree(ROOT / "maintenance/manifests", cls.template / "maintenance/manifests")
        cls.template.joinpath(".gitignore").write_text("__pycache__/\n")
        for path, text in {RECORD: "{}\n", "src/os_optics_lens/query.py": "", "src/os_optics_lens/corpus.py": "",
                           "CONTRIBUTING.md": "Text.\n", "hatch_build.py": "", "tests/test_shared.py": "",
                           "tests/test_importer.py": "import test_shared\n", "unlisted.cfg": "",
                           "maintenance/manifests/intake-9999.json": json.dumps({"accepted_record_ids": [LENS]}),
                           }.items():
            target = cls.template / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        cls.git(cls.template, "init", "-q", "-b", "main")
        cls.git(cls.template, "add", "-A")
        cls.git(cls.template, "commit", "-qm", "base")

    @staticmethod
    def git(root, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", *identity, *args], cwd=root, check=True, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL).stdout.strip()

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(dir=self.scratch)) / "repository"
        self.git(self.scratch, "clone", "-q", str(self.template), str(self.root))
        self.git(self.root, "switch", "-qc", "topic")

    def commit(self, changes):
        """Write (text), append to (bytes) or delete (None) files on the current branch and commit."""
        for path, content in changes.items():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if content is None:
                target.unlink()
            elif isinstance(content, bytes):
                target.write_bytes(target.read_bytes() + content)
            else:
                target.write_text(content)
        self.git(self.root, "add", "-A")
        self.git(self.root, "commit", "-qm", "change")
        return self.git(self.root, "rev-parse", "HEAD")

    def merge(self):
        self.git(self.root, "switch", "-q", "main")
        self.git(self.root, "merge", "-q", "--no-ff", "-m", "merge", "topic")

    def plan(self, base):
        output, summary = self.root.parent / "output", self.root.parent / "summary"
        output.write_text("")
        env = {**os.environ, "BASE": base, "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}
        done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c",
                               workflow_step("Choose the jobs")], cwd=self.root, env=env, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = dict(line.split("=", 1) for line in output.read_text().splitlines())
        return result["suites"] == "true", set(result["modules"].split()), result["examples"].split(), \
            result["help"] == "true"

    def plan_change(self, changes):
        self.commit(changes)
        self.merge()
        return self.plan("HEAD^1")


class Plan(Repository):
    def assertEverything(self, planned):
        suites, modules, examples, helped = planned
        present = {path.stem for path in (self.root / "tests").glob("test_*.py")}
        self.assertTrue(suites)
        self.assertEqual(modules, present - select_record_tests.RUN_ELSEWHERE)
        self.assertEqual((examples, helped), ([], False))  # the suites run them

    def test_changes_that_select_nothing(self):
        for changes in ({"README.md": b"\nMore prose.\n", "docs/RETRIEVAL.md": b"\nMore prose.\n"},
                        {"CONTRIBUTING.md": "Other text.\n"}, {".github/workflows/wheel.yml": "on: {}\n"},
                        {"scripts/check_intake.py": b"# comment\n"}, {"hatch_build.py": "# comment\n"}):
            with self.subTest(changes=list(changes)):
                self.setUp()
                self.assertEqual(self.plan_change(changes), (False, set(), [], False))

    def test_documentation_that_runs_selects_its_examples_only(self):
        suites, modules, examples, helped = self.plan_change({"docs/RETRIEVAL.md": b"\n```console\nx\n```\n"})
        self.assertEqual((suites, modules, helped), (False, set(), False))
        self.assertIn("test_docs_examples", examples)
        self.assertEqual(len(examples), 2)  # and the test of the guide's request

    def test_renamed_readme_link_target_runs_the_link_test(self):
        text = (self.root / "docs/RETRIEVAL.md").read_text(encoding="utf-8")
        planned = self.plan_change({"docs/RETRIEVAL.md": None, "docs/OTHER.md": text})
        self.assertIn("test_docs_examples", planned[2])

    def test_code_and_record_changes_run_the_suites(self):
        self.assertEqual(self.plan_change({"src/os_optics_lens/query.py": "x = 1\n"}), (True, set(), [], False))
        self.setUp()
        suites, modules, examples, _ = self.plan_change({RECORD: '{"revision": 2}\n'})
        self.assertTrue(suites)
        self.assertFalse(modules & select_record_tests.RUN_ELSEWHERE)
        self.assertEqual(modules, set(select_record_tests.record_test_modules([RECORD], self.root)))
        self.setUp()
        self.assertTrue(self.plan_change({RECORD: None})[0])

    def test_edited_and_deleted_test_modules(self):
        self.assertEqual(self.plan_change({"tests/test_shared.py": "x = 1\n"}),
                         (False, {"test_shared", "test_importer"}, [], False))
        self.setUp()
        self.assertEqual(self.plan_change({"tests/test_shared.py": None}), (False, {"test_importer"}, [], False))

    def test_shared_inputs_and_unknown_paths_run_everything(self):
        for changes in ({"src/os_optics_lens/corpus.py": "x = 1\n"}, {"src/os_optics_lens/corpus.py": None},
                        {".github/workflows/retrieval.yml": "on: {}\n"}, {"scripts/run_test_modules.py": b"\n"},
                        {"unlisted.cfg": "x\n"}, {"scripts/new_tool.py": "\n"}, {"tests/test_Name.py": "\n"},
                        {"CONTRIBUTING.md": "Other text.\n", "données.txt": "x\n"}):
            with self.subTest(changes=list(changes)):
                self.setUp()
                self.assertEverything(self.plan_change(changes))

    def test_only_the_topic_counts_when_main_moved(self):
        self.commit({"CONTRIBUTING.md": "Other text.\n"})
        self.git(self.root, "switch", "-q", "main")
        self.commit({"src/os_optics_lens/corpus.py": "x = 1\n"})
        self.merge()
        self.assertEqual(self.plan("HEAD^1"), (False, set(), [], False))

    def test_real_record_changes_run_the_suites_and_the_modules_that_read_them(self):
        expected = set(select_record_tests.record_test_modules([REAL_RECORD], ROOT))
        self.assertIn("test_model_band_coverage", expected)  # an optical module that runs on the engine
        for path in (REAL_RECORD, f"records/03/{REAL}/project.json", REAL_SOURCE):
            with self.subTest(path=path):
                self.setUp()
                self.assertEqual(self.plan_change({path: b" "}), (True, expected, [], False))

    def test_engine_source_change_runs_every_module_that_uses_the_engine(self):
        users = {path.stem for path in (ROOT / "tests").glob("test_*.py")
                 if ENGINE_USE.search(path.read_text(encoding="utf-8"))} - {"test_contribution_check"}
        self.assertIn("test_model_band_coverage", users)
        self.assertIn("test_telescope_observation", users)  # through OS_OPTICS_BIN
        # The modules that import the intake check run for any change to it.
        importers = set(select_record_tests.importing_modules(["scripts/check_intake.py"], ROOT))
        pin = (self.root / "scripts/check_intake.py").read_text(encoding="utf-8")
        for old, new in (('ENGINE_REF = "main"', 'ENGINE_REF = "next"'),
                         ('ENGINE_REPOSITORY = "https://github.com/JunLin615/os-optics"',
                          'ENGINE_REPOSITORY = "https://github.com/JunLin615/os-optics-fork"'),
                         ('return f"os-optics @ git+{ENGINE_REPOSITORY}@{revision}"',
                          'return f"os-optics @ git+{ENGINE_REPOSITORY}@{revision}#egg=os-optics"'),
                         ('len(text) == 40 and', 'len(text) in (40, 64) and')):  # used by resolve_engine_commit
            with self.subTest(new=new):
                self.assertIn(old, pin)
                self.setUp()
                self.assertEqual(self.plan_change({"scripts/check_intake.py": pin.replace(old, new)}),
                                 (False, users | importers, [], False))
        with self.subTest("a module whose only use is a from-import"):
            self.setUp()
            changed = pin.replace('ENGINE_REF = "main"', 'ENGINE_REF = "next"')
            self.assertEqual(self.plan_change({"scripts/check_intake.py": changed,
                                               "tests/test_from_import.py": "from os_optics import trace\n"}),
                             (False, users | importers | {"test_from_import"}, [], False))
        with self.subTest("other intake source and formatting"):
            self.setUp()
            changed = pin.replace('def engine_requirement(revision: str = ENGINE_REF) -> str:',
                                  'def engine_requirement(revision: str=ENGINE_REF) -> str:  # comment')
            self.assertNotEqual(changed, pin)
            changed += "\n\ndef unrelated() -> None:\n    pass\n"
            self.assertEqual(self.plan_change({"scripts/check_intake.py": changed}), (False, importers, [], False))

    def test_helpers_loaded_by_path_run_their_loaders(self):
        for path in ("tests/intake_fuzz.py", "scripts/verify_wheel.py"):
            with self.subTest(path=path):
                self.setUp()
                suites, modules, examples, helped = self.plan_change({path: b"\n"})
                self.assertTrue(suites)
                self.assertIn("test_intake_review", modules)

    def test_manual_dispatch_checks_the_full_ref(self):
        triggers = workflow_text().split("\non:\n", 1)[1].split("\n\n", 1)[0]
        self.assertEqual(triggers.strip(), "workflow_dispatch:")
        self.assertEverything(self.plan(""))

    def test_unknown_changes_select_everything(self):
        for path in (".gitattributes", "tools/check.py", "conftest.py"):
            with self.subTest(unknown=path):
                self.setUp()
                self.assertEverything(self.plan_change({path: "changed\n"}))


class Result(unittest.TestCase):
    """The step of the Lens retrieval job that turns the plan and the job results into one result."""

    def result(self, **values):
        env = {"PLAN_RESULT": "success", "SUITES": "false", "SUITES_RESULT": "skipped",
               "MODULES": "", "MODULES_RESULT": "skipped", "EXAMPLES": "", "HELP": "false",
               "EXAMPLES_RESULT": "skipped", **values}
        done = subprocess.run(["bash", "--noprofile", "--norc", "-e", "-c",
                               workflow_step("Require every selected retrieval job to succeed")],
                              env={"PATH": os.environ["PATH"], **env}, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
        return done.returncode == 0

    @unittest.skipUnless(shutil.which("bash"), "needs bash")
    def test_every_selected_job_must_succeed(self):
        everything = {"SUITES": "true", "SUITES_RESULT": "success", "MODULES": "test_a test_b",
                      "MODULES_RESULT": "success", "EXAMPLES": "test_docs_examples", "EXAMPLES_RESULT": "success"}
        self.assertTrue(self.result())
        self.assertTrue(self.result(**everything))
        self.assertTrue(self.result(HELP="true", EXAMPLES_RESULT="success"))
        for name, change in {
            "plan failed": {"PLAN_RESULT": "failure", "SUITES": "", "HELP": ""},
            "plan cancelled": {"PLAN_RESULT": "cancelled"},
            "suites skipped": {"SUITES_RESULT": "skipped"}, "suites failed": {"SUITES_RESULT": "failure"},
            "modules cancelled": {"MODULES_RESULT": "cancelled"}, "examples skipped": {"EXAMPLES_RESULT": "skipped"},
        }.items():
            with self.subTest(case=name):
                self.assertFalse(self.result(**{**everything, **change}))
        self.assertFalse(self.result(MODULES_RESULT="success"))  # ran without being selected


class Runner(unittest.TestCase):
    """scripts/run_test_modules.py."""

    def run_modules(self, *modules):
        with tempfile.TemporaryDirectory() as scratch:
            for name, body in {
                "good": "class T(unittest.TestCase):\n    def test(self): pass\n",
                "bad": "class T(unittest.TestCase):\n    def test(self): self.fail('broken here')\n",
                "killed": "import os\nos.kill(os.getpid(), 9)\n",
            }.items():
                Path(scratch, f"test_{name}.py").write_text("import unittest\n" + body)
            return subprocess.run([sys.executable, str(ROOT / "scripts" / "run_test_modules.py"), *modules],
                                  cwd=scratch, env={**os.environ, "PYTHONPATH": scratch}, capture_output=True, text=True)

    def test_success_needs_every_module_to_pass(self):
        self.assertEqual(self.run_modules("test_good", "test_good").returncode, 0)
        for other in ("test_bad", "test_killed", "test_missing"):
            with self.subTest(other=other):
                done = self.run_modules(other, "test_good")
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("test_good: passed", done.stdout)
                self.assertIn(f"{other}: FAILED", done.stdout)
        self.assertIn("broken here", self.run_modules("test_bad").stdout)

    def test_no_module_is_an_error(self):
        self.assertNotEqual(self.run_modules().returncode, 0)


if __name__ == "__main__":
    unittest.main()
