"""What the retrieval workflow runs for a change: its plan step, the landing proof and the module runner.

The plan tests execute the shell of the plan step in .github/workflows/retrieval.yml in a small Git repository, with
a real merge commit for each change. They need bash and Git, not network access or os-optics.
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

JOB = "Retrieval suites"
LENS = "lens-0a0000000001"
RECORD = f"records/0a/{LENS}/record.json"
GH = """\
#!/bin/sh
# Stands in for the GitHub CLI: `gh api PATH [--jq FILTER]`, already filtered for the activity record.
[ -z "$GH_FAILS" ] || exit 1
case "$2" in
  */activity\\?*) echo "$GH_ACTIVITY" ;;
  */jobs\\?*) echo "$GH_JOBS" ;;
  */runs\\?*) echo "$GH_RUNS" ;;
  *) exit 1 ;;
esac
"""


def workflow_step(name: str) -> str:
    """The shell of the retrieval workflow step with this name."""
    text = (ROOT / ".github" / "workflows" / "retrieval.yml").read_text(encoding="utf-8")
    step = text.split(f"- name: {name}\n", 1)[1].split("\n        run: |\n", 1)[1]
    return textwrap.dedent(re.match(r"(?:(?: {10}.*)?\n)+", step).group(0))


@unittest.skipUnless(shutil.which("bash") and os.name == "posix", "needs bash")
class Repository(unittest.TestCase):
    """A repository with the files the plan reads, and pull requests merged into it."""

    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.scratch = Path(scratch.name)
        cls.template = cls.scratch / "template"
        for name in ("scripts", "tests", "docs", "src/os_optics_lens/help"):
            shutil.copytree(ROOT / name, cls.template / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "README.md", cls.template)
        cls.template.joinpath(".gitignore").write_text("__pycache__/\n")
        for path, text in {RECORD: "{}\n", "src/os_optics_lens/query.py": "", "src/os_optics_lens/corpus.py": "",
                           "CONTRIBUTING.md": "Text.\n", "hatch_build.py": "", "tests/test_shared.py": "",
                           "tests/test_importer.py": "import test_shared\n", "unlisted.cfg": "",
                           "maintenance/manifests/intake-0004.json": json.dumps({"accepted_record_ids": [LENS]}),
                           }.items():
            target = cls.template / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        cls.git(cls.template, "init", "-q", "-b", "main")
        cls.git(cls.template, "add", "-A")
        cls.git(cls.template, "commit", "-qm", "base")
        tools = cls.scratch / "bin"
        tools.mkdir()
        for name, text in {"gh": GH, "sleep": "#!/bin/sh\n"}.items():
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)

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

    def merge(self, *how):
        head = self.git(self.root, "rev-parse", "topic")
        self.git(self.root, "switch", "-q", "main")
        self.git(self.root, "merge", "-q", *(how or ("--no-ff", "-m", "merge")), "topic")
        return head

    def run_script(self, command, **values):
        env = {**os.environ, "PATH": f"{self.scratch / 'bin'}{os.pathsep}{os.environ['PATH']}",
               "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "7", **values}
        return subprocess.run(command, cwd=self.root, env=env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def plan(self, head, merged="false", **values):
        output, summary = self.root.parent / "output", self.root.parent / "summary"
        output.write_text("")
        done = self.run_script(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c",
                                workflow_step("Choose the jobs")], PR_HEAD_SHA=head, PR_MERGED=merged,
                               GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(summary), **values)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = dict(line.split("=", 1) for line in output.read_text().splitlines())
        return result["suites"] == "true", set(result["modules"].split()), result["examples"].split(), \
            result["help"] == "true"

    def plan_change(self, changes):
        self.commit(changes)
        return self.plan(self.merge())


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

    def test_only_the_pull_request_counts_when_main_moved(self):
        self.commit({"CONTRIBUTING.md": "Other text.\n"})
        self.git(self.root, "switch", "-q", "main")
        self.commit({"src/os_optics_lens/corpus.py": "x = 1\n"})
        self.assertEqual(self.plan(self.merge()), (False, set(), [], False))

    def test_unknown_base_runs_everything(self):
        self.commit({"CONTRIBUTING.md": "Other text.\n"})
        self.merge()
        self.assertEverything(self.plan("0" * 40))
        self.assertEverything(self.plan(""))
        self.assertEverything(self.plan("0" * 40, merged="true", GH_ACTIVITY=""))

    def test_squash_landing_takes_its_base_from_the_activity_record(self):
        before = self.git(self.root, "rev-parse", "main")
        self.commit({"CONTRIBUTING.md": "Other text.\n"})
        head = self.merge("--squash")
        self.git(self.root, "commit", "-qm", "squashed")
        self.assertEqual(self.plan(head, merged="true", GH_ACTIVITY=before), (False, set(), [], False))
        self.assertEverything(self.plan(head, merged="true", GH_FAILS="1"))


class LandingProof(Repository):
    def proof(self, head, *, jobs=None, runs=None, **values):
        listed = {"id": 5, "head_sha": head, "event": "pull_request", "status": "completed", "conclusion": "success"}
        runs = [{}] if runs is None else runs
        jobs = [{"name": JOB, "conclusion": "success"}] if jobs is None else jobs
        done = self.run_script([sys.executable, "scripts/landing_proof.py", "retrieval.yml", JOB], **{
            "PR_HEAD_SHA": head, "GH_RUNS": json.dumps({"workflow_runs": [{**listed, **run} for run in runs]}),
            "GH_JOBS": json.dumps({"jobs": jobs}), **values})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(bool(done.stdout.strip()), not done.stderr.strip())
        return done.stdout.strip()

    def test_same_tree_that_already_passed(self):
        self.commit({RECORD: "[]\n"})
        head = self.merge()
        self.assertEqual(self.proof(head), "5")
        self.assertEqual(self.proof(head, runs=[{"id": 7}, {"id": 6}]), "6")

    def test_squash_landing_of_the_same_tree(self):
        self.commit({RECORD: "[]\n"})
        self.commit({RECORD: "{ }\n"})
        head = self.merge("--squash")
        self.git(self.root, "commit", "-qm", "squashed")
        self.assertEqual(self.proof(head), "5")

    def test_no_proof_without_a_successful_job_of_another_run(self):
        self.commit({RECORD: "[]\n"})
        head = self.merge()
        for name, case in {
            "no run": {"runs": []}, "this run": {"runs": [{"id": 7}]}, "failed": {"runs": [{"conclusion": "failure"}]},
            "cancelled": {"runs": [{"conclusion": "cancelled"}]}, "running": {"runs": [{"status": "in_progress"}]},
            "other event": {"runs": [{"event": "push"}]}, "other head": {"runs": [{"head_sha": "0" * 40}]},
            "job skipped": {"jobs": [{"name": JOB, "conclusion": "skipped"}]}, "job absent": {"jobs": []},
            "API error": {"GH_FAILS": "1"}, "no JSON": {"GH_RUNS": "<html>"}, "other JSON": {"GH_RUNS": "{}"},
            "unknown head": {"PR_HEAD_SHA": "0" * 40},
        }.items():
            with self.subTest(case=name):
                self.assertEqual(self.proof(head, **case), "")

    def test_no_proof_when_main_moved(self):
        self.commit({RECORD: "[]\n"})
        self.git(self.root, "switch", "-q", "main")
        self.commit({"CONTRIBUTING.md": "Other text.\n"})
        self.assertEqual(self.proof(self.merge()), "")

    def test_no_proof_when_main_moved_without_changing_the_landed_tree(self):
        # The pull request already holds the change that moved main, as another commit, so the trees agree. Its run
        # may have tested an earlier main.
        self.commit({RECORD: "[]\n", "CONTRIBUTING.md": "Other text.\n"})
        self.git(self.root, "switch", "-q", "main")
        self.commit({"CONTRIBUTING.md": "Other text.\n"})
        head = self.merge()
        self.assertEqual(self.git(self.root, "diff", "HEAD", head), "")
        self.assertEqual(self.proof(head), "")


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
