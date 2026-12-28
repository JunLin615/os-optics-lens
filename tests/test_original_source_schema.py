"""The four original-source types and their shared contribution contract."""

import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from os_optics_lens.build import build_index
from os_optics_lens.canonical import record_hash
from os_optics_lens.corpus import load_corpus, original_source_path


class OriginalSourceSchema(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.rid = "lens-7a0000000000"
        folder = f"records/7a/{self.rid}"
        project = self.write(f"{folder}/project.json", {"schema": "opensci.project"})
        self.record_path = f"{folder}/record.json"
        self.record = {
            "schema": "opensci.lens.record", "record_schema_version": "1.0", "record_revision": 1,
            "record_id": self.rid, "title": "Positive singlet", "design": {"design_family_id": "fam-ab1234567890"},
            "native_project": {"path": f"{folder}/project.json", "sha256": hashlib.sha256(project).hexdigest()},
            "spectrum": {}, "record_hash_method": "SHA-256",
        }
        self.write_record()
        self.source = original_source_path(self.rid)
        self.write(self.source, {"type": "self_built", "reference": "Test author"})

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data).encode("utf-8")
        path.write_bytes(payload)
        return payload

    def write_record(self):
        self.record["record_hash"] = record_hash(self.record)
        self.write(self.record_path, self.record)

    def errors(self):
        return {(f.code, f.field) for f in load_corpus(self.root).errors}

    def test_source_contract_is_closed(self):
        for source in (
            {"type": "paper", "reference": "Title", "mirror": "Archive"},
            {"type": "archive", "reference": "Title"}, {"type": "textbook", "reference": " "},
            {"type": "patent", "reference": "US1234567", "locator": 4},
            {"type": "patent", "reference": "mirror.example.org/path/from-intake.zmx"},
            {"type": "paper", "reference": "An intake archive.zip"},
            {"type": "self_built", "reference": "mirror.example.org/optics"},
            {"type": "textbook", "reference": "Textbook title", "locator": "path/to/design.zos"},
            {"type": "paper", "reference": "https://github.com/example/records"},
            {"type": "patent", "reference": "US1234567", "locator": "https://github.com/example/records"},
            {"type": "self_built", "reference": "https://drive.google.com/file/d/example"},
            {"type": "self_built", "reference": "file:///D:/library/design"},
            {"type": "patent", "reference": "US1234567", "assignee": "  "},
            {"type": "paper", "reference": "Title", "assignee": "Publisher"},
            {"type": "patent", "reference": "US1234567", "publication_date": "2023-02-29"},
            {"type": "patent", "reference": "US1234567", "priority_date": "20240131"},
            {"type": "paper", "reference": "Title", "publication_date": "2000-01-01"},
        ):
            with self.subTest(source=source):
                self.write(self.source, source)
                self.assertTrue(self.errors())
        for kind, reference in (
            ("paper", "https://doi.org/10.1234/example"), ("patent", "WO2014-007298"),
            ("patent", "US 2025/0123456 A1"), ("self_built", "Test author"), ("textbook", "Textbook title"),
        ):
            with self.subTest(kind=kind, reference=reference):
                self.write(self.source, {"type": kind, "reference": reference, "locator": "Example 4"})
                self.assertFalse(self.errors())
        self.write(self.source, {"type": "patent", "reference": "US1234567",
                                 "locator": "https://patents.google.com/patent/US1234567",
                                 "assignee": "Original applicant", "title": "Imaging objective",
                                 "publication_date": "2024-02-29", "priority_date": "2022-01-31"})
        self.assertFalse(self.errors())
        self.write(self.source, {"type": "paper", "reference": "A. Author, Article. https://publisher.example/article"})
        self.assertFalse(self.errors())
        (self.root / self.source).unlink()
        self.assertIn(("MISSING_SOURCE", ""), self.errors())

    def test_maintenance_accepts_the_solids_snapshot_as_a_file_only(self):
        path = "maintenance/solids.json"
        self.write(path, {"projects": {}})
        self.assertFalse(self.errors())
        (self.root / path).unlink()
        (self.root / path).mkdir()
        self.assertIn(("INVALID_MAINTENANCE_LAYOUT", ""), self.errors())

    def test_only_the_four_source_types_can_be_indexed(self):
        # Supplying a list of IDs cannot change the validation contract.
        path = "maintenance/source-exceptions.json"
        self.write(path, {"record_ids": [self.rid]})
        self.write(self.source, {"type": "other", "reference": "An intake archive"})
        errors = {(e.file, e.field, e.code) for e in load_corpus(self.root).errors}
        self.assertIn((path, "", "INVALID_MAINTENANCE_LAYOUT"), errors)
        self.assertIn((self.source, "type", "INVALID_FIELD"), errors)
        (self.root / path).unlink()
        self.write(self.source, {"type": "other"})
        self.assertIn(("INVALID_FIELD", "type"), self.errors())

    def test_unknown_record_fields_and_embedded_intake_data_are_rejected(self):
        self.record["submission_channel"] = "unrequested"
        self.record["collection"] = {}
        self.record["design"]["collection_id"] = "unrequested"
        self.write_record()
        self.assertTrue({("INVALID_FIELD", name) for name in (
            "submission_channel", "collection", "design.collection_id",
        )} <= self.errors())

    def test_record_tree_rejects_stale_paths_and_unreferenced_evidence(self):
        for path in ("records/old-group/intake-list.json", "records/old-group/README.md",
                     f"records/7a/{self.rid}/archive-note.json"):
            self.write(path, {})
        self.write(f"records/7a/{self.rid}/evidence-2.json", {})
        errors = {f.file: f.code for f in load_corpus(self.root).errors}
        self.assertEqual(errors, {
            "records/old-group/intake-list.json": "INVALID_RECORD_LAYOUT",
            "records/old-group/README.md": "INVALID_RECORD_LAYOUT",
            f"records/7a/{self.rid}/archive-note.json": "INVALID_RECORD_LAYOUT",
            f"records/7a/{self.rid}/evidence-2.json": "ORPHAN_EVIDENCE",
        })

    def test_record_paths_cannot_embed_labels_that_disappear_on_normalization(self):
        native = self.record["native_project"]
        native["path"] = native["path"].replace("records/", "records/old-group/../")
        self.write_record()
        self.assertIn(("PROJECT_PATH_MISMATCH", "native_project.path"), self.errors())

    def test_multiple_independently_referenced_evidence_files_are_allowed(self):
        refs = []
        for index in (1, 2):
            path = f"records/7a/{self.rid}/evidence-{index}.json"
            payload = self.write(path, {"schema": "opensci.lens.evidence_extract", "record_id": self.rid,
                                        "sections": {"analysis": {"measure": index}}})
            refs.append({"path": path, "sha256": hashlib.sha256(payload).hexdigest()})
        self.record["evidence_extract"] = refs[0]
        self.record["performance"] = [{"metric": "mtf", "value": 0.7, "basis": "PROJECT_DERIVED",
                                       "source": {**refs[1], "section": "analysis"}}]
        self.write_record()
        self.assertFalse(self.errors())

    def test_title_rejects_empty_values_and_intake_artifacts(self):
        for title in (" ", "From https://example.org/prescription", "Design from table.csv",
                      "Fast objective sample.zmx"):
            with self.subTest(title=title):
                self.record["title"] = title
                self.write_record()
                self.assertIn(("INVALID_FIELD", "title"), self.errors())

    def test_title_validation_accepts_optical_and_publication_numbers(self):
        self.write(self.source, {"type": "patent", "reference": "US1234567B1"})
        for title in ("Distagon 60 mm f/5.6", "IR 10600 nm f/4", "Triplet US1234567B1"):
            with self.subTest(title=title):
                self.record["title"] = title
                self.write_record()
                corpus = load_corpus(self.root)
                self.assertFalse(corpus.errors)
                self.assertFalse([f for f in corpus.findings if f.field == "title"])

    def test_index_keeps_citation_out_of_record_and_search_projection(self):
        target = self.root / "index.sqlite"
        a = build_index(self.root, target)
        b = build_index(self.root, self.root / "copy.sqlite")
        self.assertEqual(a.snapshot_id, b.snapshot_id)
        self.assertEqual(target.read_bytes(), (self.root / "copy.sqlite").read_bytes())
        with closing(sqlite3.connect(target)) as connection:
            self.assertNotIn("collection_id", {c[1] for c in connection.execute("PRAGMA table_info(records)")})
            self.assertNotIn("Test author", connection.execute("SELECT record_json FROM records").fetchone()[0])
            self.assertEqual(connection.execute("SELECT value FROM facets WHERE facet='collection'").fetchall(), [])
            source = connection.execute("SELECT source_json FROM original_sources").fetchone()[0]
            self.assertEqual(json.loads(source), {"type": "self_built", "reference": "Test author"})
        self.write(self.source, {"type": "paper", "reference": "Primary paper"})
        self.assertNotEqual(a.snapshot_id, build_index(self.root, target).snapshot_id)

    def test_malformed_record_does_not_orphan_its_own_sidecar(self):
        (self.root / self.record_path).write_bytes(b"{")
        self.assertEqual(self.errors(), {("MALFORMED_JSON", "")})

    def test_evidence_sections_cannot_reintroduce_intake_metadata(self):
        folder = Path(self.record_path).parent
        path = (folder / "evidence.json").as_posix()
        data = self.write(path, {
            "schema": "opensci.lens.evidence_extract", "record_id": self.rid,
            "sections": {"analysis": {"rows": [{"upstream": "An intake archive"}]}},
        })
        self.record["evidence_extract"] = {"path": path, "sha256": hashlib.sha256(data).hexdigest()}
        self.write_record()
        self.assertIn(("EVIDENCE_MALFORMED", "evidence_extract.path"), self.errors())

    def test_release_notice_associations_resolve_independently(self):
        self.write("licenses/attributions.json", {self.rid: {
            "attribution": "Attribution", "redistribution": "Terms", "notice_paths": ["licenses/notice.txt"],
        }})
        self.assertIn(("LICENSE_NOTICE_MISSING", f"{self.rid}.notice_paths[0]"), self.errors())
        (self.root / "licenses/notice.txt").write_text("Notice", encoding="utf-8")
        self.assertFalse(self.errors())
