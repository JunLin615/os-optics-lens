"""Opt-in source inspection and material substitution on a synthetic indexed Project."""

from __future__ import annotations

import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from os_optics_lens import output, query
from os_optics_lens.build import build_index
from os_optics_lens.canonical import canonical_json, sha256_lf, sha256_text
from os_optics_lens.corpus import original_source_path
from os_optics_lens.errors import LensError
from os_optics_lens.reuse import audit_material_substitution, inspect_donor
from os_optics_lens.store import open_index
from test_build_foundation import SynthCorpus, minimal_project
from test_configurations import two_configurations

DONOR = "lens-721234567890"
OTHER = "lens-721234567891"
SINGLE = "lens-721234567892"
PARTIAL = "lens-721234567893"
CITATION = {"type": "patent", "reference": "US1234567", "locator": "Example 2, Table 4"}
LICENSE = {"attribution": "Synthetic example", "redistribution": "Terms", "notice_paths": ["LICENSE"]}


def _project():
    project = minimal_project([{"configuration_id": "Wide"}, {"configuration_id": "Tele"}])
    project["model_materials"] = [
        {"material_id": key, "display_name": key,
         "dispersion": {"kind": "CONSTANT_INDEX", "refractive_index": index},
         "valid_band_nm": {"min_nm": "400", "max_nm": "700", "status": "SPECIFIED"}}
        for key, index in (("B", "1.52"), ("C", "1.60"))
    ]
    project["model_materials"][0]["copied_from"] = {
        "catalog_version": "2024-01-01.1", "material_id": "B", "source_edition": "First",
    }
    for model_id, media in (("front", ["B", "C"]), ("rear", ["B"])):
        surfaces = [{"surface_id": f"S{i + 1}", "vertex_z_mm": str(i)} for i in range(len(media) + 1)]
        project["optical_models"].append({
            "model_id": model_id,
            "model": {"model_kind": "SURFACE_SEQUENCE", "surfaces": surfaces, "media": media},
        })
    return project


def _encode(project):
    return (json.dumps(project, indent=2) + "\n").replace("\n", "\r\n").encode()


class DonorReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        corpus = SynthCorpus(root)
        cls.record = corpus.add(DONOR, project=_project(), mutate=two_configurations)
        corpus.add(OTHER, project=dict(minimal_project(), model_materials=None, optical_models=None))
        corpus.add(SINGLE, project=minimal_project([{"configuration_id": "Only"}]))

        def partial(record):
            two_configurations(record)
            record["configurations"].pop()
            record["design"]["configuration_count"] = 1

        corpus.add(PARTIAL, project=minimal_project([{"configuration_id": "Wide"}, {"configuration_id": "Tele"}]),
                   mutate=partial)
        (root / original_source_path(DONOR)).write_text(json.dumps(CITATION), encoding="utf-8")
        (root / original_source_path(OTHER)).write_text(
            json.dumps({"type": "patent", "reference": "US1234567"}), encoding="utf-8")
        (root / "licenses").mkdir()
        (root / "licenses/attributions.json").write_text(json.dumps({DONOR: LICENSE}), encoding="utf-8")
        cls.path = root / "index.sqlite"
        build_index(root, cls.path)
        cls.index = open_index(cls.path)
        cls.addClassCleanup(cls.index.close)

    def audit(self, **kwargs):
        options = dict(revision=1, configuration="Wide", model_id="front", from_surface_id="S1",
                       requested_material_id="C")
        return audit_material_substitution(self.index, DONOR, **{**options, **kwargs})["result"]

    def test_review_is_explicit_pinned_and_uses_model_local_surface_ids(self):
        report = inspect_donor(self.index, DONOR, revision=1, configuration="Tele")
        self.assertEqual(report["snapshot"]["id"], self.index.snapshot_id)
        self.assertEqual(report["bounds"]["output_bytes"], len(output.serialize(report)))
        result = report["result"]
        self.assertEqual(result["record_id"], DONOR)
        self.assertEqual(result["record_hash"], self.record["record_hash"])
        self.assertEqual(result["configuration_id"], "Tele")
        self.assertEqual(result["native_project"]["sha256"], sha256_lf(query.project_bytes(self.index, DONOR)))
        self.assertEqual(result["provenance"], CITATION)
        self.assertEqual(result["license"], LICENSE)
        self.assertEqual(result["unconfirmed"], [])
        self.assertEqual([(m["model_id"], m["from_surface_id"], m["to_surface_id"], m["material_id"])
                          for m in result["media"]], [
            ("front", "S1", "S2", "B"), ("front", "S2", "S3", "C"), ("rear", "S1", "S2", "B")])
        ordinary = query.inspect(self.index, DONOR, configuration="Wide")["result"]
        self.assertFalse({"provenance", "license", "media", "substitution"} & ordinary.keys())

    def test_do_not_guess_a_locator_permission_or_surface(self):
        report = inspect_donor(self.index, OTHER, revision=1)["result"]
        self.assertIsNone(report["configuration_id"])
        self.assertIsNone(report["license"])
        self.assertEqual(report["unconfirmed"], ["provenance.locator", "license", "media"])
        self.assertEqual(report["media"], [])

    def test_single_native_configuration_and_partial_mapping_are_distinct(self):
        self.assertEqual(inspect_donor(self.index, SINGLE, revision=1)["result"]["configuration_id"], "Only")
        with self.assertRaises(LensError) as caught:
            inspect_donor(self.index, PARTIAL, revision=1)
        self.assertEqual(caught.exception.code, "INVALID_REQUEST")
        review = inspect_donor(self.index, PARTIAL, revision=1, configuration="Wide")
        self.assertEqual(review["result"]["configuration_id"], "Wide")

    def test_configuration_and_revision_must_identify_one_donor(self):
        for revision, configuration, code in (
            (1, None, "INVALID_REQUEST"), (True, "Wide", "INVALID_REQUEST"),
            (1, False, "INVALID_REQUEST"), (1, " ", "INVALID_REQUEST"),
            (2, "Wide", "REVISION_NOT_AVAILABLE"), (1, "Missing", "CONFIGURATION_NOT_FOUND"),
        ):
            with self.subTest(code=code), self.assertRaises(LensError) as caught:
                inspect_donor(self.index, DONOR, revision=revision, configuration=configuration)
            self.assertEqual(caught.exception.code, code)

    def test_change_one_medium_and_keep_the_original_project(self):
        original = query.project_bytes(self.index, DONOR)
        candidate = json.loads(original)
        candidate["optical_models"][0]["model"]["media"][0] = "C"
        data = _encode(candidate)
        result = self.audit(candidate_project=data, target_catalog_version="local-2")
        change = result["substitution"]
        self.assertEqual(change["status"], "CHANGED")
        self.assertEqual(change["source_catalog_version"], "2024-01-01.1")
        self.assertEqual(change["target_catalog_version"], "local-2")
        self.assertEqual(change["candidate_project_sha256"], sha256_lf(data))
        self.assertEqual(change["before"]["material_id"], "B")
        self.assertEqual(change["after"]["material_id"], "C")
        self.assertEqual(change["after"]["material_sha256"],
                         sha256_text(canonical_json(candidate["model_materials"][1])))
        self.assertEqual(change["other_changes"], [])
        self.assertEqual(change["definition_changes"], [])
        self.assertEqual(result["material_validation"], "NOT_PERFORMED")
        self.assertEqual(query.project_bytes(self.index, DONOR), original)

    def test_same_name_new_edition_affects_all_models_using_the_material(self):
        project = _project()
        material = project["model_materials"][0]
        material["copied_from"].update(catalog_version="2025-01-01.1", source_edition="Second")
        material["dispersion"]["refractive_index"] = "1.53"
        change = self.audit(candidate_project=_encode(project), requested_material_id="B")["substitution"]
        self.assertEqual(change["status"], "CHANGED")
        self.assertNotEqual(change["before"]["material_sha256"], change["after"]["material_sha256"])
        self.assertEqual(change["before"]["copied_from"]["source_edition"], "First")
        self.assertEqual(change["target_catalog_version"], "2025-01-01.1")
        [definition] = change["definition_changes"]
        self.assertTrue(definition["referenced_before"] and definition["referenced_after"])
        self.assertEqual(definition["before_sha256"], change["before"]["material_sha256"])
        [other] = change["other_changes"]
        self.assertEqual(other["before"]["model_id"], "rear")
        self.assertEqual(other["after"]["material_sha256"], change["after"]["material_sha256"])

    def test_unused_declaration_change_does_not_change_a_gap(self):
        project = _project()
        extra = {**project["model_materials"][1], "material_id": "D"}
        project["model_materials"].append(extra)
        change = self.audit(candidate_project=_encode(project), requested_material_id="B")["substitution"]
        self.assertEqual(change["status"], "UNCHANGED")
        self.assertEqual(change["other_changes"], [])
        self.assertEqual(change["definition_changes"], [{
            "material_id": "D", "before_sha256": None, "after_sha256": sha256_text(canonical_json(extra)),
            "referenced_before": False, "referenced_after": False,
        }])

    def test_unchanged_mismatched_and_failed_are_distinct(self):
        unchanged = _encode(_project())
        self.assertEqual(self.audit(candidate_project=unchanged, requested_material_id="B")["substitution"]["status"],
                         "UNCHANGED")
        self.assertEqual(self.audit(candidate_project=unchanged)["substitution"]["status"], "MISMATCH")
        report = self.audit(failure="Grade missing", target_catalog_version="new")
        attempt = report["substitution"]
        self.assertEqual(attempt["status"], "FAILED")
        self.assertEqual(attempt["reason"], "Grade missing")
        self.assertEqual(attempt["requested_material_id"], "C")
        self.assertEqual(attempt["before"]["copied_from"]["source_edition"], "First")
        self.assertEqual(attempt["target_catalog_version"], "new")
        self.assertNotIn("after", attempt)
        self.assertNotIn("candidate_project_sha256", attempt)
        self.assertEqual(self.audit(failure="Missing", from_surface_id="S2")["unconfirmed"],
                         ["substitution.source_catalog_version", "substitution.target_catalog_version"])

    def test_no_ambiguous_attempt_or_conflicting_version(self):
        for kwargs in (
            {}, {"failure": " "}, {"failure": "Failed", "candidate_project": _encode(_project())},
            {"failure": "Failed", "model_id": "no such model"}, {"failure": "Failed", "from_surface_id": "S3"},
            {"failure": "Failed", "source_catalog_version": "wrong"},
            {"candidate_project": _encode(_project()), "target_catalog_version": "wrong"},
            {"candidate_project": b'{"schema":"opensci.project","schema":"opensci.project"}'},
            {"failure": "Failed", "requested_material_id": 7}, {"failure": "Failed", "model_id": False},
            {"failure": "Failed", "from_surface_id": ["S1"]}, {"failure": "Failed", "revision": True},
        ):
            with self.subTest(keys=kwargs.keys()), self.assertRaises(LensError) as caught:
                self.audit(**kwargs)
            self.assertEqual(caught.exception.code, "INVALID_REQUEST")

    def test_reject_shape_edits_unknown_grade_and_ambiguous_addresses(self):
        for mutation in (
            lambda p: p["configurations"].pop(),
            lambda p: p["optical_models"][0]["model"]["surfaces"][1].update(vertex_z_mm="1.1"),
            lambda p: p["optical_models"][0]["model"]["surfaces"][1].update(surface_id="S1"),
            lambda p: p["optical_models"][0]["model"]["media"].pop(),
            lambda p: p["optical_models"][1].update(model_id="front"),
            lambda p: p["model_materials"].pop(),
            lambda p: p["model_materials"].append(copy.deepcopy(p["model_materials"][0])),
        ):
            candidate = _project()
            mutation(candidate)
            with self.subTest(mutation=mutation), self.assertRaises(LensError) as caught:
                self.audit(candidate_project=_encode(candidate))
            self.assertEqual(caught.exception.code, "INVALID_REQUEST")

    def test_reject_missing_material_evidence_and_nonfinite_or_untyped_data(self):
        for mutation in (
            lambda p: p["model_materials"][0].pop("dispersion"),
            lambda p: p["model_materials"][0].update(dispersion={"kind": "SELLMEIER"}),
            lambda p: p["model_materials"][0]["dispersion"].update(kind=2),
            lambda p: p["model_materials"][0]["dispersion"].update(refractive_index=float("nan")),
            lambda p: p["model_materials"][0]["dispersion"].update(refractive_index="Infinity"),
            lambda p: p["model_materials"][0]["dispersion"].update(refractive_index=False),
            lambda p: p["model_materials"][0].pop("valid_band_nm"),
            lambda p: p["model_materials"][0]["valid_band_nm"].update(min_nm="800"),
            lambda p: p["model_materials"][0].update(material_id=1),
            lambda p: p["optical_models"][0].update(model_id=1),
            lambda p: p["optical_models"][0]["model"].update(media=[True, "C"]),
            lambda p: p["optical_models"][0]["model"].update(model_kind=["SURFACE_SEQUENCE"]),
        ):
            candidate = _project()
            mutation(candidate)
            with self.subTest(mutation=mutation), self.assertRaises(LensError) as caught:
                self.audit(candidate_project=_encode(candidate), requested_material_id="B")
            self.assertEqual(caught.exception.code, "INVALID_REQUEST")

    def test_null_or_omitted_material_library_is_empty_only_for_builtin_media(self):
        candidate = _project()
        for entry in candidate["optical_models"]:
            model = entry["model"]
            model["media"] = ["AIR"] * len(model["media"])
        candidate.pop("model_materials")
        for project in (candidate, dict(candidate, model_materials=None)):
            with self.subTest(keys=project.keys()):
                change = self.audit(candidate_project=_encode(project), requested_material_id="AIR")["substitution"]
                self.assertEqual(change["status"], "CHANGED")
                self.assertIsNone(change["after"]["material_sha256"])
                self.assertEqual([row["material_id"] for row in change["definition_changes"]], ["B", "C"])
        for project in (dict(_project(), model_materials=None), dict(candidate, model_materials=False),
                        dict(candidate, model_materials={}), dict(candidate, model_materials="")):
            with self.subTest(library=project["model_materials"]):
                with self.assertRaises(LensError) as caught:
                    self.audit(candidate_project=_encode(project))
                self.assertEqual(caught.exception.code, "INVALID_REQUEST")

    def test_reserved_media_cannot_be_redeclared_even_if_unused(self):
        for name in ("AIR", "VACUUM"):
            candidate = _project()
            candidate["model_materials"].append(dict(candidate["model_materials"][1], material_id=name))
            with self.subTest(name=name), self.assertRaises(LensError) as caught:
                self.audit(candidate_project=_encode(candidate))
            self.assertEqual(caught.exception.code, "INVALID_REQUEST")

    def test_material_band_is_a_strict_decimal_interval(self):
        candidate = _project()
        band = candidate["model_materials"][0]["valid_band_nm"]
        band.update(min_nm="600", max_nm="600.00000000000001")
        change = self.audit(candidate_project=_encode(candidate), requested_material_id="B")["substitution"]
        self.assertEqual(change["status"], "CHANGED")
        for low in ("600.00000000000001", "600.00000000000002", False, "NaN"):
            band["min_nm"] = low
            with self.subTest(low=low), self.assertRaises(LensError) as caught:
                self.audit(candidate_project=_encode(candidate))
            self.assertEqual(caught.exception.code, "INVALID_REQUEST")

    def test_check_each_coefficient_including_paired_and_nested_arrays(self):
        for law in (
            {"kind": "NOT_A_LAW", "version": 1},
            {"kind": "SELLMEIER", "b": ["1", False], "c_um2": ["0", "1"]},
            {"kind": "SELLMEIER", "b": ["1", "2"], "c_um2": ["0", "Infinity"]},
            {"kind": "SELLMEIER", "b": ["1", "2"], "c_um2": ["0"]},
            {"kind": "TABULATED", "wavelength_nm": ["400", "700"], "refractive_index": ["1.6", "NaN"]},
            {"kind": "POWER_SERIES", "coefficients": ["1"], "exponents": [True]},
            {"kind": "TEMPERATURE_SELLMEIER", "s_coefficients": [["1", None]], "pole_coefficients_um": [["0"]],
             "temperature_k_range": ["290", "310"], "reference_temperature_k": "300"},
        ):
            candidate = _project()
            candidate["model_materials"][0]["dispersion"] = law
            with self.subTest(law=law), self.assertRaises(LensError) as caught:
                self.audit(candidate_project=_encode(candidate), requested_material_id="B")
            self.assertEqual(caught.exception.code, "INVALID_REQUEST")

    def test_supported_series_and_table_metadata_keep_the_original_fingerprint(self):
        for law in (
            {"kind": "SELLMEIER", "b": ["1.2"], "c_um2": ["0.01"]},
            {"kind": "TABULATED", "wavelength_nm": ["400", "700"], "refractive_index": ["1.6", "1.5"],
             "origin": "SOURCE_TABLE", "interpolation": "PCHIP"},
            {"kind": "POWER_SERIES", "coefficients": ["2", "0.01"], "exponents": [0, -2]},
            {"kind": "HERZBERGER", "coefficients": ["1.5", "0", "0", "0", "0", "0"]},
            {"kind": "TEMPERATURE_SELLMEIER", "s_coefficients": [["1", "0"]], "pole_coefficients_um": [["0"]],
             "temperature_k_range": ["290", "310"], "reference_temperature_k": "300"},
        ):
            with self.subTest(kind=law["kind"]):
                candidate = _project()
                material = candidate["model_materials"][0]
                material["dispersion"] = law
                change = self.audit(candidate_project=_encode(candidate), requested_material_id="B")["substitution"]
                self.assertEqual(change["after"]["material_sha256"], sha256_text(canonical_json(material)))

    def check_damaged(self, sql, *args, revision=1, configuration="Tele"):
        with self.subTest(sql=sql, args=args):
            damaged = self.path.with_name("damaged.sqlite")
            damaged.write_bytes(self.path.read_bytes())
            connection = sqlite3.connect(damaged)
            try:
                with connection:
                    connection.execute(sql, args)
            finally:
                connection.close()
            with open_index(damaged) as index, self.assertRaises(LensError) as caught:
                inspect_donor(index, DONOR, revision=revision, configuration=configuration)
            self.assertEqual(caught.exception.code, "INDEX_UNAVAILABLE")

    def test_damaged_project_or_stale_record_identity_blocks_review(self):
        for sql in (
            "UPDATE projects SET content=x'7b7d'",
            "UPDATE records SET project_sha256='wrong'",
            "UPDATE records SET engine_version='0.99.0'",
            "UPDATE projects SET native_configuration_ids='[]'",
            "DELETE FROM configurations",
            "DELETE FROM projects",
        ):
            self.check_damaged(sql)
        self.check_damaged("UPDATE records SET record_hash=?", "f" * 64)
        self.check_damaged("UPDATE records SET revision=9", revision=9)
        self.check_damaged("UPDATE configurations SET configuration_key='Stale' WHERE configuration_key='Tele'",
                           configuration="Stale")

    def test_damaged_sources_and_notices_block_review(self):
        self.check_damaged("UPDATE original_sources SET source_json='{'")
        self.check_damaged("DELETE FROM licenses WHERE path='LICENSE'")
        self.check_damaged("UPDATE licenses SET content='{' WHERE path='licenses/attributions.json'")
        for source in ({"type": "paper"}, {"reference": "Author"}, dict(CITATION, locator=None),
                       dict(CITATION, reference=" "), dict(CITATION, type="unknown")):
            self.check_damaged("UPDATE original_sources SET source_json=?", json.dumps(source))
        for notice in (dict(LICENSE, redistribution=" "), dict(LICENSE, notice_paths=""),
                       dict(LICENSE, notice_paths=["licenses/attributions.json"]), None):
            self.check_damaged("UPDATE licenses SET content=? WHERE path='licenses/attributions.json'",
                               json.dumps({DONOR: notice}))

    def test_ambient_media_have_no_synthetic_material_record(self):
        candidate = _project()
        candidate["optical_models"][0]["model"]["media"][0] = "VACUUM"
        attempt = self.audit(candidate_project=_encode(candidate), requested_material_id="VACUUM")["substitution"]
        self.assertEqual(attempt["status"], "CHANGED")
        self.assertIsNone(attempt["after"]["material_sha256"])

    def test_output_budget_does_not_silently_truncate_a_failure(self):
        with self.assertRaises(LensError) as caught:
            self.audit(failure="e" * 2500, max_output_bytes=2048)
        self.assertEqual(caught.exception.code, "OUTPUT_LIMIT_EXCEEDED")
