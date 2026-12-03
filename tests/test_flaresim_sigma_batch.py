"""Check the flaresim-sigma records against the contract their manifest states.

The tests reconcile manifests, check record and Project hashes, and verify the stored
first-order comparison, the modelled field and the image-circle estimate. The intake checker
runs the Engine separately.
"""

import json
import math
import unittest
from collections import Counter
from pathlib import Path

from os_optics_lens.canonical import record_hash, sha256_lf
from os_optics_lens.corpus import load_corpus

ROOT = Path(__file__).resolve().parents[1]
COLLECTION = ROOT / "records/flaresim-sigma"
MANIFESTS = sorted(COLLECTION.glob("batch-*.json"))
SERIES_DIAGONAL_MM = 43.2666


def records():
    for path in sorted(COLLECTION.glob("*/record.json")):
        yield path.parent, json.loads(path.read_text(encoding="utf-8"))


class FlareSimSigmaBatchTest(unittest.TestCase):
    def test_manifests_are_present_and_complete(self):
        self.assertTrue(MANIFESTS, "no batch manifest in records/flaresim-sigma")
        for path in MANIFESTS:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema"], "opensci.lens.batch")
            rows = manifest["outcomes"]
            self.assertEqual(manifest["counts"]["inputs"], len(rows))
            self.assertEqual(len({row["source_input"] for row in rows}), len(rows))
            accepted = [r["record_id"] for r in rows if r["outcome"] == "ACCEPTED"]
            self.assertCountEqual(accepted, manifest["accepted_record_ids"])
            counts = Counter(row["outcome"] for row in rows)
            for outcome in ("ACCEPTED", "DEFERRED", "CONVERSION_FAILED"):
                self.assertEqual(manifest["counts"][outcome.lower()], counts[outcome])
            if "acceptance" in manifest:
                self.assertEqual(manifest["acceptance"]["reason_counts"],
                                 Counter(row["reason_code"] for row in rows if "reason_code" in row))
            for row in rows:
                self.assertIn(row["outcome"],
                              {"ACCEPTED", "DEFERRED", "CONVERSION_FAILED"})
                if row["outcome"] != "ACCEPTED":
                    self.assertTrue(row.get("reason_code"), row.get("source_input"))
                    if row["reason_code"] == "DUPLICATE_PROJECT":
                        self.assertIn(row["duplicate_of_record_id"], accepted)
                        self.assertNotIn("record_id", row)
                else:
                    self.assertTrue((COLLECTION / row["record_id"] / "record.json").exists(),
                                    row["record_id"])

    def test_every_record_is_listed_once(self):
        listed = []
        for path in MANIFESTS:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            listed.extend(r["record_id"] for r in manifest["outcomes"]
                          if r["outcome"] == "ACCEPTED")
        self.assertEqual(len(listed), len(set(listed)))
        on_disk = {folder.name for folder, _ in records()}
        self.assertEqual(on_disk, set(listed))

    def test_the_series_defers_the_aps_c_files_to_their_own_issue(self):
        deferred = []
        for path in MANIFESTS:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            deferred.extend(row for row in manifest["outcomes"]
                            if row.get("reason_code") == "FORMAT_OUTSIDE_SERIES")
        self.assertTrue(deferred, "the batch screen must account for the DC files")
        for row in deferred:
            self.assertNotIn("record_id", row)
            self.assertRegex(row["source_input"], r"(?<![A-Za-z0-9])DC(?![A-Za-z0-9])")

    def test_record_hash_recomputes(self):
        for folder, body in records():
            with self.subTest(record=folder.name):
                self.assertEqual(body["record_hash"], record_hash(body))

    def test_project_is_unique_and_matches_the_record(self):
        projects = {}
        for folder, body in records():
            with self.subTest(record=folder.name):
                project = folder / "project.json"
                self.assertTrue(project.exists())
                digest = sha256_lf(project.read_bytes())
                self.assertEqual(body["native_project"]["sha256"], digest)
                self.assertEqual(body["native_project"]["path"],
                                 f"records/flaresim-sigma/{folder.name}/project.json")
                self.assertNotIn(digest, projects, f"duplicate Project of {projects.get(digest)}")
                projects[digest] = folder.name

    def test_validation_states_are_accepted(self):
        for folder, body in records():
            with self.subTest(record=folder.name):
                validation = body["validation"]
                self.assertEqual(validation["conversion"], "PASSED")
                self.assertEqual(validation["project_check"], "ACCEPTED")
                self.assertEqual(validation["optical_solids"], "VALID")
                self.assertEqual(validation["paraxial"], "MATCHED")

    def test_paraxial_comparison_is_within_its_own_tolerance(self):
        for folder, body in records():
            with self.subTest(record=folder.name):
                comparison = body["first_order"]["engine_check"]["comparison"][
                    "effective_focal_length"]
                difference = abs(comparison["engine_mm"] - comparison["source_mm"])
                self.assertLessEqual(difference, comparison["tolerance_mm"])
                self.assertAlmostEqual(
                    comparison["absolute_difference_mm"], difference, places=9)
                self.assertTrue(comparison["within_tolerance"])

    def test_the_project_reports_the_aperture_it_admits(self):
        for folder, body in records():
            with self.subTest(record=folder.name):
                fact = body["aperture"]["entrance_pupil_f_number"]
                self.assertEqual(fact["basis"], "PROJECT_DERIVED")
                self.assertGreater(fact["value"], 0)
                self.assertEqual(fact["conditions"]["method"], "axial_paraxial_clear_apertures")
                self.assertEqual(fact["conditions"]["convention"],
                                 "efl_over_admitted_entrance_pupil_diameter")
                self.assertEqual(fact["conditions"]["wavelength_nm"],
                                 body["spectrum"]["primary_wavelength_nm"])
                # the derived apertures never admit a faster cone than the product name states
                self.assertGreaterEqual(fact["value"],
                                        0.999 * body["aperture"]["f_number"]["value"])

    def test_the_modelled_field_is_the_series_format_diagonal(self):
        for folder, body in records():
            with self.subTest(record=folder.name):
                field = body["field"]
                focal = abs(body["first_order"]["source_stated_focal_length_mm"])
                half = math.degrees(math.atan(0.5 * SERIES_DIAGONAL_MM / focal))
                self.assertAlmostEqual(field["half_field_deg"], half, delta=1e-3)
                self.assertAlmostEqual(field["full_field_deg"], 2 * half, delta=2e-3)
                self.assertEqual(field["field_points_deg"][0], 0.0)
                self.assertAlmostEqual(field["field_points_deg"][-1],
                                       field["half_field_deg"], delta=1e-3)
                self.assertIn("43.2666", field["basis_note"])

    def test_recorded_efl_and_image_circle_estimate_are_consistent(self):
        for folder, body in records():
            with self.subTest(record=folder.name):
                first_order = body["first_order"]
                efl = first_order["effective_focal_length_mm"]["value"]
                self.assertEqual(efl, first_order["engine_check"]["effective_focal_length_mm"])
                estimate = body["image_format"]["image_circle_diameter_mm"]
                self.assertEqual(estimate["basis"], "DERIVED")
                self.assertEqual(estimate["eligible_for"], "DISCOVERY_ONLY")
                self.assertAlmostEqual(estimate["value"], self._image_circle(body), delta=5e-3)

    def test_image_circle_estimates_stay_out_of_project_facts(self):
        corpus = load_corpus(ROOT)
        sigma = [record for record in corpus.records if record.collection_id == "flaresim-sigma"]
        self.assertEqual(len(sigma), sum(1 for _ in records()))
        for record in sigma:
            with self.subTest(record=record.record_id):
                for view in record.views:
                    image_format = view.view.get("image_format")
                    if image_format is None:
                        continue
                    for member in ("image_circle_diameter_mm", "width_mm", "height_mm"):
                        self.assertNotIn(member, image_format)

    def test_no_format_facet_is_claimed(self):
        for folder, body in records():
            with self.subTest(record=folder.name):
                image_format = body["image_format"]
                self.assertNotIn("format_facets", image_format)
                self.assertNotIn("width_mm", image_format)
                self.assertTrue(image_format["format_basis"].startswith("NOT_STATED"))

    @staticmethod
    def _image_circle(body):
        """Twice the traced image height at the outer field, from the recorded distortion there."""
        efl = abs(body["first_order"]["effective_focal_length_mm"]["value"])
        last = body["performance"][-1]
        paraxial = efl * math.tan(math.radians(last["field_deg"]))
        return 2.0 * paraxial * (1.0 + last["value_percent"] / 100.0)

    def test_every_basis_is_in_the_vocabulary(self):
        vocabulary = {"SOURCE_STATED", "DERIVED", "ENGINE_COMPUTED", "PROJECT_DERIVED"}
        for folder, body in records():
            with self.subTest(record=folder.name):
                self.assertIn(body["first_order"]["effective_focal_length_mm"]["basis"],
                              vocabulary)
                self.assertIn(body["first_order"]["back_focal_length_mm"]["basis"], vocabulary)
                for glass in body["materials"]["model_glasses"]:
                    self.assertTrue(glass["basis"].startswith("ND_VD_CAUCHY_SELLMEIER"))
                    self.assertEqual(len(glass["dispersion"]["b"]), 3)
                    self.assertEqual(len(glass["dispersion"]["c_um2"]), 3)
                self.assertTrue(body["materials"]["catalog_comparisons"])
                for approximation in body["approximations"]:
                    self.assertTrue(approximation["code"])
                    self.assertTrue(approximation["description"])

    def test_corpus_records_cite_a_pinned_revision(self):
        for folder, body in records():
            with self.subTest(record=folder.name):
                collection = body["collection"]
                self.assertEqual(collection["collection_id"], "flaresim-sigma")
                self.assertTrue(collection["source_input"].startswith("lenses/lens_files/"))
                self.assertRegex(collection["source_revision"], r"^[0-9a-f]{40}$")
                self.assertIn(collection["source_revision"],
                              collection["source_links"]["source_file_url"])


if __name__ == "__main__":
    unittest.main()
