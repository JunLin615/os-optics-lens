"""The regression modules a record or test-module change selects (scripts/select_record_tests.py)."""

import json
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from scripts import select_record_tests as select

ROOT = Path(__file__).resolve().parents[1]
A, B, C = "lens-0a0000000001", "lens-0b0000000002", "lens-0c0000000003"


def read(source):
    return select.read_collections(textwrap.dedent(source))


class Collections(unittest.TestCase):
    def test_literal_constant_loop_and_wrapper_arguments(self):
        self.assertEqual(read("""
            from corpus_samples import samples, sample_ids as ids
            SAMPLES = (4, 5)
            ONE = 7
            RECORDS = list(samples(*SAMPLES))

            def keys(*numbers):
                return set(ids(*numbers))

            class T:
                def test(self):
                    keys(ONE)
                    [ids(n) for n in (8, 9)]
                    for number in [10]:
                        samples(number)
                    samples(11)
        """), {4, 5, 7, 8, 9, 10, 11})

    def test_module_without_collection_reads(self):
        self.assertEqual(read("""
            from corpus_samples import record_dir
            def samples(n):
                return n
            samples(object())
            record_dir("lens-000000000000")
        """), set())

    def test_module_attribute_calls_count(self):
        self.assertEqual(read("""
            import corpus_samples
            corpus_samples.sample_ids(3)
        """), {3})

    def test_unreadable_arguments_read_every_record(self):
        for source in (
            "from corpus_samples import samples\nsamples(len([1]))\n",
            "from corpus_samples import samples\nfrom elsewhere import N\nsamples(N)\n",
            "from corpus_samples import samples\nN = 1\nN = 2\nsamples(N)\n",
            "from corpus_samples import samples\ndef f():\n    n = 3\n    return samples(n)\n",
            "from corpus_samples import samples\ndef f(n, k):\n    return samples(n)\nf(1, object())\n",
        ):
            with self.subTest(source=source):
                self.assertIs(select.read_collections(source), select.EVERY_RECORD)


class Selection(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        manifests = self.root / "maintenance" / "manifests"
        manifests.mkdir(parents=True)
        (manifests / "intake-0004.json").write_text(json.dumps({"accepted_record_ids": [A]}))
        (manifests / "intake-0012.json").write_text(json.dumps({"accepted_record_ids": [B]}))
        (manifests / "notes.json").write_text("not json")
        tests = self.root / "tests"
        tests.mkdir()
        modules = {
            "test_batch_four": "from corpus_samples import samples\nSAMPLES = (4,)\nsamples(*SAMPLES)\n",
            "test_batch_twelve": "from corpus_samples import sample_ids\nsample_ids(12)\n",
            "test_named": f'RECORD = "0c/{C}"\n',
            "test_unreadable": "from corpus_samples import samples\nsamples(int('4'))\n",
            "test_other": f'PREFIX = "{C}0"\n',
            "test_query_unit": f'RECORD = "{C}"\n',  # a retrieval suite runs it for every record change
            "test_contribution_check": "from corpus_samples import sample_ids\nsample_ids(4)\n",
        }
        for name, source in modules.items():
            (tests / f"{name}.py").write_text(source)
        (tests / "helper.py").write_text(f'RECORD = "{A}"\n')

    def modules(self, *paths):
        return select.record_test_modules(list(paths), self.root)

    def test_record_paths(self):
        self.assertEqual(select.changed_records([
            f"records/0a/{A}/project.json", f"records/0b/{B}", f"maintenance/provenance/0c/{C}.json",
            "records/0a/README.md", f"maintenance/manifests/{A}.json", f"docs/{A}/x", f"records/0a/{A}x/record.json",
        ]), {A, B, C})

    def test_collection_named_and_unreadable_modules(self):
        self.assertEqual(self.modules(f"records/0a/{A}/project.json"), ["test_batch_four", "test_unreadable"])
        self.assertEqual(self.modules(f"maintenance/provenance/0b/{B}.json"), ["test_batch_twelve", "test_unreadable"])
        self.assertEqual(self.modules(f"records/0c/{C}/record.json"), ["test_named", "test_unreadable"])
        self.assertEqual(self.modules(f"records/0a/{A}/record.json", f"records/0c/{C}/evidence/rays.json"),
                         ["test_batch_four", "test_named", "test_unreadable"])

    def test_changes_without_a_record_select_nothing(self):
        self.assertEqual(self.modules("README.md", "maintenance/manifests/intake-0004.json", "tests/helper.py"), [])

    def test_a_changed_or_deleted_test_module_selects_its_importers(self):
        importer = "from corpus_samples import samples\n\ndef load():\n    import test_shared\n"
        (self.root / "tests" / "test_importer.py").write_text(importer)
        (self.root / "tests" / "test_near_name.py").write_text("from test_shared_more import x\n")
        self.assertEqual(select.importing_modules(["tests/test_shared.py", "README.md"], self.root), ["test_importer"])
        self.assertEqual(select.importing_modules(["tests/helper.py", "docs/test_shared.py"], self.root), [])

    def test_all_prints_every_module_no_other_job_runs(self):
        result = subprocess.run([sys.executable, str(ROOT / "scripts" / "select_record_tests.py"), "--all"],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True)
        present = {path.stem for path in (ROOT / "tests").glob("test_*.py")}
        self.assertEqual(set(result.stdout.split()) | select.RUN_ELSEWHERE, present)
        self.assertFalse(set(result.stdout.split()) & select.RUN_ELSEWHERE)

    def test_command_reads_paths_from_standard_input(self):
        result = subprocess.run([sys.executable, str(ROOT / "scripts" / "select_record_tests.py")],
                                input="\nREADME.md\n", capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout, "")

    def test_modules_run_elsewhere_are_the_jobs_that_run_for_every_record_change(self):
        workflow = (ROOT / ".github" / "workflows" / "retrieval.yml").read_text(encoding="utf-8")
        body = re.search(r"^  suites:\n(.*?)(?=^  \w+:\n|\Z)", workflow, re.M | re.S).group(1)
        suites = set(re.findall(r"\btest_[a-z0-9_]+\b", body.split("run: >-", 1)[1]))
        self.assertEqual(select.RUN_ELSEWHERE, suites | {"test_contribution_check"})


if __name__ == "__main__":
    unittest.main()
