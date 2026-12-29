"""Selecting an os-optics source for scripts/engine_env.py. Nothing here is downloaded or installed."""

import contextlib
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.request import url2pathname

from scripts import engine_env

COMMIT = "0123456789abcdef0123456789abcdef01234567"


class EngineSource(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="lens engine test ")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()

    def scratch(self):
        return Path(tempfile.mkdtemp(dir=self.root))

    def selection(self, **document):
        path = self.scratch() / "sources.json"
        path.write_text(json.dumps(document))
        return path

    def url(self, path):
        return engine_env.source_url(*engine_env.read_selection(path), self.scratch())

    def checkout(self):
        root = self.scratch()
        (root / "engine.py").write_text("first\n")
        self.git(root, "init", "-q")
        self.commit(root)
        return root

    @staticmethod
    def git(root, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", *identity, *args], cwd=root, check=True, capture_output=True, text=True).stdout

    def commit(self, root):
        self.git(root, "add", "-A")
        self.git(root, "commit", "-qm", "change")

    @staticmethod
    def exported(url):
        return {path.name: path.read_text() for path in Path(url2pathname(url.removeprefix("file://"))).iterdir()}

    def test_a_selected_commit_is_installed_from_its_repository(self):
        for entry in (COMMIT, {"commit": COMMIT, "repo": engine_env.ENGINE_REPOSITORY}):
            self.assertEqual(self.url(self.selection(commits={"os-optics": entry, "other": {}})),
                             f"git+{engine_env.ENGINE_REPOSITORY}@{COMMIT}")

    def test_a_selection_without_a_usable_engine_is_refused(self):
        for document in ({}, {"commits": {"os-optics-kit": COMMIT}}, {"commits": {"os-optics": "main"}},
                         {"commits": {"os-optics": {"commit": COMMIT, "local_edits": ["a.py"]}}},
                         {"commits": {"os-optics": COMMIT},
                          "builds": {"os-optics": {"commit": "f" * 40, "path": "engine.whl"}}}):
            with self.subTest(document), self.assertRaisesRegex(engine_env.SourceError, "os-optics"):
                self.url(self.selection(**document))

    def test_a_wheel_must_match_its_digest_and_a_refusal_leaves_no_environment(self):
        wheel = self.root / "os_optics-1-py3-none-any.whl"
        wheel.write_bytes(b"wheel")
        build = {"commit": COMMIT, "path": str(wheel), "sha256": hashlib.sha256(b"wheel").hexdigest()}
        sources = self.selection(commits={"os-optics": COMMIT}, builds={"os-optics": build})
        self.assertEqual(self.url(sources), wheel.as_uri())
        relative = self.root / "relative.json"
        relative.write_text(json.dumps({"builds": {"os-optics": {**build, "path": wheel.name}}}))
        self.assertEqual(self.url(relative), wheel.as_uri())
        wheel.write_bytes(b"tampered")
        target = self.root / "env"
        with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stderr(io.StringIO()) as errors:
            engine_env.main([str(target), "--sources", str(sources)])
        self.assertEqual(stopped.exception.code, 1)
        self.assertIn("SHA-256", errors.getvalue())
        self.assertFalse(target.exists())

    def test_a_clean_checkout_supplies_its_commit_after_moving_on(self):
        root = self.checkout()
        entry = engine_env.select(str(root), self.scratch())
        self.assertNotIn("local_edits", entry)
        (root / "engine.py").write_text("second\n")
        self.commit(root)
        sources = self.selection(commits={"os-optics": entry})
        self.assertEqual(self.exported(self.url(sources)), {"engine.py": "first\n"})
        with self.assertRaises(engine_env.SourceError):
            self.url(self.selection(commits={"os-optics": {**entry, "commit": COMMIT}}))

    def test_local_edits_are_described_exported_and_not_written_to_the_checkout(self):
        root = self.checkout()
        (root / "engine.py").write_text("edited\n")
        (root / "new.py").write_text("new\n")
        before = self.git(root, "status", "--porcelain"), self.git(root, "count-objects")
        entry = engine_env.select(str(root), self.scratch())
        self.assertEqual(entry["commit"], self.git(root, "rev-parse", "HEAD").strip())
        self.assertEqual(entry["local_edits"], ["engine.py", "new.py"])
        sources = self.selection(commits={"os-optics": entry})
        self.assertEqual(self.exported(self.url(sources)), {"engine.py": "edited\n", "new.py": "new\n"})
        self.assertEqual((self.git(root, "status", "--porcelain"), self.git(root, "count-objects")), before)
        (root / "new.py").write_text("changed again\n")
        with self.assertRaisesRegex(engine_env.SourceError, "changed since it was selected"):
            self.url(sources)


if __name__ == "__main__":
    unittest.main()
