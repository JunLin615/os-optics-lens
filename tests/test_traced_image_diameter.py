"""Recompute traced image diameter from distortion and the field projection."""

import math
import unittest

from os_optics_lens.canonical import record_hash, sha256_lf
from corpus_samples import ROOT, corpus_records, sample_ids, samples

SAMPLES = (5, 6, 7)


class TracedImageDiameter(unittest.TestCase):
    def test_record_hash_recomputes(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                self.assertEqual(body["record_hash"], record_hash(body))

    def test_project_is_unique_and_matches_the_record(self):
        projects = {}
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                project = folder / "project.json"
                self.assertTrue(project.exists())
                digest = sha256_lf(project.read_bytes())
                self.assertEqual(body["native_project"]["sha256"], digest)
                self.assertEqual(body["native_project"]["path"],
                                 project.relative_to(ROOT).as_posix())
                self.assertNotIn(digest, projects, f"duplicate Project of {projects.get(digest)}")
                projects[digest] = folder.name

    def test_validation_states_are_accepted(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                validation = body["validation"]
                self.assertEqual(validation["project_check"], "ACCEPTED")
                self.assertEqual(validation["optical_solids"], "VALID")
                self.assertEqual(validation["paraxial"], "MATCHED")

    def test_paraxial_focal_length_matches_the_nominal_design(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                nominal = body["design"]["nominal_focal_length_mm"]
                actual = body["first_order"]["engine_check"]["effective_focal_length_mm"]
                self.assertAlmostEqual(actual, nominal, delta=0.00001 + 0.005 * abs(nominal))

    def test_recorded_efl_and_image_circle_estimate_are_consistent(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                first_order = body["first_order"]
                efl = first_order["effective_focal_length_mm"]["value"]
                self.assertEqual(efl, first_order["engine_check"]["effective_focal_length_mm"])
                estimate = body["image_format"]["image_circle_diameter_mm"]
                self.assertIn(estimate["basis"], {"DERIVED", "ESTIMATED"})
                self.assertEqual(estimate["eligible_for"], "DISCOVERY_ONLY")
                self.assertAlmostEqual(estimate["value"], self._image_circle(body), delta=0.01)

    def test_image_circle_estimates_stay_out_of_project_facts(self):
        indexed = corpus_records()
        for rid in sample_ids(*SAMPLES):
            record = indexed[rid]
            with self.subTest(record=record.record_id):
                for view in record.views:
                    image_format = view.view.get("image_format", {})
                    self.assertNotIn("format_facets", image_format)
                    for member in ("image_circle_diameter_mm", "width_mm", "height_mm"):
                        self.assertNotIn(member, image_format)

    @staticmethod
    def _image_circle(body):
        """Twice the image height at the outer field: the paraxial height, scaled by the recorded
        distortion when the estimate is traced. The record rounds both, so the caller allows 0.01 mm."""
        efl = abs(body["first_order"]["effective_focal_length_mm"]["value"])
        half = body["field"]["half_field_deg"]
        if body["field"]["projection"] == "EQUIDISTANT":
            height = efl * math.radians(half)
        else:
            height = efl * math.tan(math.radians(half))
        if body["image_format"]["image_circle_diameter_mm"]["definition"].startswith("Twice the paraxial"):
            return 2.0 * height
        outer = next(item for item in body["performance"]
                     if item["metric"] == "distortion" and item["field_deg"] == half)
        return 2.0 * height * (1.0 + outer["value_percent"] / 100.0)

    def test_every_basis_is_in_the_vocabulary(self):
        vocabulary = {"SOURCE_STATED", "DERIVED", "ENGINE_COMPUTED", "PROJECT_DERIVED"}
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                self.assertIn(body["first_order"]["effective_focal_length_mm"]["basis"],
                              vocabulary)
                self.assertIn(body["first_order"]["back_focal_length_mm"]["basis"], vocabulary)
                for glass in body["materials"]["model_glasses"]:
                    self.assertTrue(glass["basis"].strip())
                    self.assertEqual(glass["dispersion"]["kind"], "SELLMEIER")
                for approximation in body["approximations"]:
                    self.assertTrue(approximation["code"])
                    self.assertTrue(approximation["description"])


if __name__ == "__main__":
    unittest.main()
