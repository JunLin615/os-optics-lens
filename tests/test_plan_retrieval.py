"""The retrieval plan selects the checks that read a changed path (scripts/plan_retrieval.py)."""

import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from scripts import plan_retrieval as planner

ROOT = Path(__file__).resolve().parents[1]
CORE, YUTONG, DOCS = planner.CORE, planner.YUTONG, planner.DOCS_MODULE
BLOB = "https://github.com/JunLin615/os-optics-lens/blob/main/"


def source(text: str) -> str:
    return textwrap.dedent(text).lstrip()


# A small repository: test modules that read what the real ones read, by the same means.
TESTS = {
    "tests/test_query_unit.py": source('''
        import unittest
        ROOT = None

        class Facets(unittest.TestCase):
            def test_facets(self):
                pass

        class Requests(unittest.TestCase):
            def test_documented_request(self):
                """Runs the request in docs/RETRIEVAL.md."""
                (ROOT / "docs" / "RETRIEVAL.md").read_text()
        '''),
    "tests/test_cli.py": source('''
        import unittest

        class EnvelopeTest(unittest.TestCase):
            def test_detail_matches_help(self):
                pass

            def test_envelope(self):
                pass

        class UsageErrorTest(EnvelopeTest):
            def test_help_topics(self):
                pass
        '''),
    "tests/test_build_foundation.py": source('''
        import unittest
        ROOT = None
        REFERENCE = ROOT / "tests" / "test_yutong_acceptance.py"

        class StoreTests(unittest.TestCase):
            def test_bands(self):
                (ROOT / "docs" / "RECORD_FORMAT.md").read_text()

            def test_other(self):
                pass
        '''),
    "tests/test_yutong_acceptance.py": "import unittest\n",
    "tests/test_retrieval_yutong.py": 'VERIFY = "scripts/verify_wheel.py"\nREF = "tests/test_yutong_acceptance.py"\n',
    "tests/test_configurations.py": 'HELPERS = "tests/test_build_foundation.py"\n',
    "tests/test_contribution_check.py": "from test_build_foundation import StoreTests\nC = 'alpha-lenses'\n",
    "tests/test_docs_examples.py": "import unittest\n",
    "tests/test_intake_review.py": 'WHEEL = "scripts/verify_wheel.py"\nFUZZ = "tests/fuzz_helper.py"\n',
    "tests/fuzz_helper.py": 'CORPUS = "records/gamma-lenses"\n',
    "tests/test_alpha.py": 'COLLECTION = "records/alpha-lenses"\n',
    "tests/test_named_record.py": "# Reads beta-record-1 through the CLI.\n",
    "tests/test_model_band_coverage.py": source('''
        import importlib.util
        import unittest
        MANIFESTS = ("delta-lenses/batch-1.json",)

        class StaticScan(unittest.TestCase):
            def test_scan(self):
                pass

        ENGINE = importlib.util.find_spec("os_optics") is not None

        @unittest.skipUnless(ENGINE, "requires os-optics")
        class EngineImaging(unittest.TestCase):
            def test_imaging(self):
                pass
        '''),
    "tests/test_command_engine.py": source('''
        import shutil
        import unittest
        COLLECTION = "records/zeta-lenses"

        def engine_binary():
            return shutil.which("os-optics")

        ENGINE = engine_binary()

        @unittest.skipUnless(ENGINE, "requires the os-optics command")
        class EngineTest(unittest.TestCase):
            def test_check(self):
                pass
        '''),
}
README = source('''
    # os-optics-lens

    Search a committed corpus. See [the guide](https://github.com/JunLin615/os-optics-lens/blob/main/docs/GUIDE.md).

    ```bash
    pip install os-optics-lens
    os-optics-lens search --mode starting_point --where first_order.efl_mm=50
    os-optics-lens inspect beta-record-1
    ```
    ''')
GUIDE = source('''
    # Retrieval

    ```json
    {"mode": "specification", "constraints": [{"fact": "first_order.efl_mm", "op": "lte", "value": 50}]}
    ```
    ''')
HELP = source('''
    # Quickstart

    ```
    os-optics-lens facets
    ```
    ''')
BASE = {
    **TESTS,
    "README.md": README,
    "docs/RETRIEVAL.md": GUIDE,
    "docs/RECORD_FORMAT.md": "Bands: `visible` and `near_infrared`.\n",
    "docs/GUIDE.md": "A guide.\n",
    "src/os_optics_lens/help/quickstart.md": HELP,
    "pyproject.toml": '[project]\nname = "os-optics-lens"\nversion = "0.2.0"\nreadme = "README.md"\n',
    "scripts/check_intake.py": 'ENGINE_VERSION = "9.8.7"\n',
    "scripts/plan_retrieval.py": (ROOT / "scripts" / "plan_retrieval.py").read_text(encoding="utf-8"),
}


def plan_for(edits: dict[str, str | None], base: dict[str, str] = BASE) -> dict:
    """The plan for a change that sets each path in `edits` to the given text, or deletes it (None)."""
    head = dict(base)
    changes = {}
    for path, text in edits.items():
        if text is None:
            head.pop(path)
            changes[path] = "D"
        else:
            changes[path] = "M" if path in base else "A"
            head[path] = text
    return planner.plan(changes, planner.DictTree(base), planner.DictTree(head))


def selected(result: dict) -> set[str]:
    return ({CORE} if result["core"] else set()) | ({YUTONG} if result["yutong"] else set()) | set(result["targets"])


class Documentation(unittest.TestCase):
    def test_readme_prose_selects_nothing(self):
        text = README.replace("Search a committed corpus.", "Search the committed corpus offline.")
        self.assertEqual(selected(plan_for({"README.md": text})), set())

    def test_readme_install_command_selects_nothing(self):
        text = README.replace("pip install os-optics-lens", "python -m pip install 'os-optics-lens==0.3.0'")
        self.assertEqual(selected(plan_for({"README.md": text})), set())

    def test_readme_command_or_link_selects_the_examples(self):
        command = README.replace("efl_mm=50", "efl_mm=85")
        link = README.replace("docs/GUIDE.md", "docs/RETRIEVAL.md")
        for text in (command, link):
            self.assertEqual(selected(plan_for({"README.md": text})), {DOCS})

    def test_retrieval_guide_request_selects_the_single_query_test(self):
        self.assertEqual(selected(plan_for({"docs/RETRIEVAL.md": GUIDE.replace("# Retrieval", "# Search")})), set())
        result = plan_for({"docs/RETRIEVAL.md": GUIDE.replace('"value": 50', '"value": 85')})
        self.assertEqual(selected(result), {"test_query_unit.Requests.test_documented_request"})

    def test_record_format_terms_select_the_band_test(self):
        self.assertEqual(selected(plan_for({"docs/RECORD_FORMAT.md": "Band terms: `visible` and `near_infrared`.\n"})),
                         set())
        result = plan_for({"docs/RECORD_FORMAT.md": "Bands: `visible`.\n"})
        self.assertEqual(selected(result), {"test_build_foundation.StoreTests.test_bands"})

    def test_help_page_prose_selects_the_help_tests_only(self):
        help_tests = {"test_cli.EnvelopeTest.test_detail_matches_help", "test_cli.UsageErrorTest.test_help_topics"}
        path = "src/os_optics_lens/help/quickstart.md"
        self.assertEqual(selected(plan_for({path: HELP.replace("# Quickstart", "# Start here")})), help_tests)
        self.assertEqual(selected(plan_for({path: HELP.replace("facets", "fields")})), help_tests | {DOCS})
        self.assertEqual(selected(plan_for({"src/os_optics_lens/help/new.md": "# New\n"})), help_tests | {DOCS})

    def test_command_the_runnable_filter_skips_still_selects_the_examples(self):
        # test_quickstart_compare_example_is_runnable runs every quickstart compare command, --index or not.
        path = "src/os_optics_lens/help/quickstart.md"
        text = HELP.replace("os-optics-lens facets", "os-optics-lens facets\nos-optics-lens compare a b --index x.sqlite")
        self.assertIn(DOCS, selected(plan_for({path: text})))

    def test_deleting_a_linked_file_selects_the_examples(self):
        self.assertEqual(selected(plan_for({"docs/GUIDE.md": None})), {DOCS})


class Records(unittest.TestCase):
    def test_record_in_a_collection_with_a_module(self):
        result = plan_for({"records/alpha-lenses/alpha-1/record.json": "{}"})
        self.assertEqual(selected(result), {CORE, YUTONG, "test_alpha", planner.MODEL_BAND_SCAN})
        self.assertFalse(result["engine"])

    def test_record_in_a_collection_without_a_module(self):
        result = plan_for({"records/epsilon-lenses/epsilon-1/project.json": "{}"})
        self.assertEqual(selected(result), {CORE, YUTONG, planner.MODEL_BAND_SCAN})

    def test_record_named_by_a_test_or_a_documented_command(self):
        result = plan_for({"records/epsilon-lenses/beta-record-1/record.json": "{}"})
        self.assertEqual(selected(result), {CORE, YUTONG, planner.MODEL_BAND_SCAN, "test_named_record", DOCS})

    def test_collection_named_by_a_helper_selects_its_loaders(self):
        result = plan_for({"records/gamma-lenses/batch-1.json": "{}"})
        self.assertEqual(selected(result), {CORE, YUTONG, planner.MODEL_BAND_SCAN, "test_intake_review"})

    def test_whole_model_band_module_needs_the_engine(self):
        result = plan_for({"records/delta-lenses/delta-1/project.json": "{}"})
        self.assertEqual(selected(result), {CORE, YUTONG, "test_model_band_coverage"})
        self.assertTrue(result["engine"])
        self.assertEqual(result["engine_version"], "9.8.7")

    def test_module_that_runs_the_engine_command_needs_the_engine(self):
        result = plan_for({"records/zeta-lenses/zeta-1/project.json": "{}"})
        self.assertEqual(selected(result), {CORE, YUTONG, planner.MODEL_BAND_SCAN, "test_command_engine"})
        self.assertTrue(result["engine"])


class Code(unittest.TestCase):
    def test_package_code_selects_both_suites_and_the_examples(self):
        result = plan_for({"src/os_optics_lens/query.py": "# changed\n"})
        self.assertEqual(selected(result), {CORE, YUTONG, DOCS})

    def test_core_test_module_selects_the_core_suite_and_its_loaders(self):
        result = plan_for({"tests/test_build_foundation.py": TESTS["tests/test_build_foundation.py"] + "# x\n"})
        self.assertEqual(selected(result), {CORE, "test_configurations"})
        result = plan_for({"tests/test_yutong_acceptance.py": "import unittest  # x\n"})
        self.assertEqual(selected(result), {CORE, YUTONG, "test_configurations", "test_yutong_acceptance"})

    def test_other_test_module_selects_itself(self):
        self.assertEqual(selected(plan_for({"tests/test_alpha.py": "# x\n"})), {"test_alpha"})
        self.assertEqual(selected(plan_for({"tests/fuzz_helper.py": "# x\n"})), {"test_intake_review"})
        self.assertEqual(selected(plan_for({"tests/test_contribution_check.py": "# x\n"})), set())

    def test_documentation_test_also_selects_the_planner_test(self):
        result = plan_for({"tests/test_docs_examples.py": "# x\n"})
        self.assertEqual(selected(result), {DOCS, planner.PLAN_TEST})

    def test_scripts_select_the_tests_that_load_them(self):
        self.assertEqual(selected(plan_for({"scripts/verify_wheel.py": "# x\n"})), {YUTONG, "test_intake_review"})
        self.assertEqual(selected(plan_for({"scripts/check_intake.py": 'ENGINE_VERSION = "9.8.7"  # x\n'})), set())

    def test_pyproject_selects_the_examples_only_for_the_readme_setting(self):
        version = BASE["pyproject.toml"].replace("0.2.0", "0.3.0")
        self.assertEqual(selected(plan_for({"pyproject.toml": version})), set())
        readme = BASE["pyproject.toml"].replace('"README.md"', '"README.rst"')
        self.assertEqual(selected(plan_for({"pyproject.toml": readme})), {DOCS})

    def test_workflow_planner_or_no_base_selects_the_full_set(self):
        full = {CORE, YUTONG, DOCS, planner.PLAN_TEST}
        for path in (".github/workflows/retrieval.yml", "scripts/plan_retrieval.py"):
            result = plan_for({path: "# x\n"})
            self.assertEqual(selected(result), full, path)
            self.assertIn(path, result["full"])
        result = planner.plan(None, None, planner.DictTree(BASE))
        self.assertEqual(selected(result), full)
        self.assertEqual(result["full"], "no comparison base")

    def test_unrelated_paths_select_nothing(self):
        for path in ("CONTRIBUTING.md", "docs/GUIDE.md", ".github/workflows/wheel.yml", "hatch_build.py"):
            self.assertEqual(selected(plan_for({path: "x\n"})), set(), path)


class Command(unittest.TestCase):
    """The command line compares two commits of a Git repository."""

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Lens", "-c", "user.email=lens@example.org",
                               *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files: dict[str, str | None]) -> str:
        for path, text in files.items():
            target = self.root / path
            if text is None:
                self.git("rm", "-q", path)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            self.git("add", path)
        self.git("commit", "-q", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def plan(self, *args: str) -> dict:
        output = self.root / "plan.json"
        subprocess.run([sys.executable, str(ROOT / "scripts" / "plan_retrieval.py"), "--repo", str(self.root),
                        *args, "--output", str(output)], check=True, capture_output=True, text=True)
        return json.loads(output.read_text(encoding="utf-8"))

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.git("init", "-q")
        self.base = self.commit(BASE)

    def test_rename_counts_both_sides(self):
        self.git("mv", "tests/test_alpha.py", "tests/test_alpha_renamed.py")
        head = self.commit({})
        result = self.plan("--base", self.base, "--head", head)
        self.assertEqual(result["targets"], ["test_alpha_renamed"])
        self.assertEqual(set(result["reasons"]), {"tests/test_alpha.py", "tests/test_alpha_renamed.py"})
        self.assertEqual((result["base"], result["head"], result["changed"]), (self.base, head, 2))

    def test_full_and_missing_base(self):
        head = self.commit({"CONTRIBUTING.md": "Prose.\n"})
        self.assertEqual(self.plan("--base", self.base, "--head", head)["targets"], [])
        for args in (("--base", self.base, "--full"), ()):
            result = self.plan(*args)
            self.assertTrue(result["core"] and result["yutong"])
            self.assertEqual(result["targets"], [DOCS, planner.PLAN_TEST])


if __name__ == "__main__":
    unittest.main()
