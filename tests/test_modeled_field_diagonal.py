"""Check the angular field derived from the image diagonal."""

import math
import unittest

from os_optics_lens.canonical import record_hash, sha256_lf
from corpus_samples import ROOT, samples

SAMPLES = (9, 10)
DIAGONAL_MM = 43.2666


class FieldDiagonal(unittest.TestCase):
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

    def test_field_is_the_format_diagonal(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                focal = body["design"]["nominal_focal_length_mm"]
                expected = math.degrees(math.atan(DIAGONAL_MM / 2 / abs(focal)))
                self.assertAlmostEqual(body["field"]["half_field_deg"], expected, delta=1e-3)
                self.assertEqual(body["field"]["basis"], "DERIVED")

    def test_the_records_claim_no_format(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                image_format = body["image_format"]
                self.assertTrue(image_format["format_basis"].startswith("NOT_STATED"))
                self.assertNotIn("format_facets", image_format)

    def test_the_entrance_pupil_f_number_is_recorded(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                fact = body["aperture"].get("entrance_pupil_f_number")
                self.assertIsInstance(fact, dict)
                self.assertEqual(fact["basis"], "PROJECT_DERIVED")
                self.assertGreater(fact["value"], 0)
                # the vacuum d line: the engine reads every Project wavelength as vacuum (#154)
                self.assertEqual(fact["conditions"]["wavelength_nm"], 587.721865)
                self.assertEqual(fact["conditions"]["wavelength_nm"], body["spectrum"]["primary_wavelength_nm"])
                self.assertEqual(body["aperture"]["f_number"]["basis"], "SOURCE_STATED")

    def test_recorded_efl_and_image_circle_estimate_are_consistent(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                first_order = body["first_order"]
                efl = first_order["effective_focal_length_mm"]["value"]
                self.assertEqual(efl, first_order["engine_check"]["effective_focal_length_mm"])
                estimate = body["image_format"]["image_circle_diameter_mm"]
                self.assertEqual(estimate["basis"], "DERIVED")
                self.assertEqual(estimate["eligible_for"], "DISCOVERY_ONLY")
                half = body["field"]["half_field_deg"]
                paraxial = abs(efl) * math.tan(math.radians(half))
                if estimate["definition"].startswith("Twice the paraxial"):
                    expected = 2.0 * paraxial
                else:
                    outer = next(item for item in body["performance"]
                                 if item["metric"] == "distortion" and item["field_deg"] == half)
                    expected = 2.0 * paraxial * (1.0 + outer["value_percent"] / 100.0)
                self.assertAlmostEqual(estimate["value"], expected, delta=2e-2)

    def test_every_basis_is_in_the_vocabulary(self):
        vocabulary = {"SOURCE_STATED", "DERIVED", "ENGINE_COMPUTED"}
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                self.assertIn(body["first_order"]["effective_focal_length_mm"]["basis"],
                              vocabulary)
                self.assertIn(body["first_order"]["back_focal_length_mm"]["basis"], vocabulary)
                self.assertTrue(body["materials"]["model_glasses"])
                for glass in body["materials"]["model_glasses"]:
                    self.assertEqual(len(glass["dispersion"]["b"]), 3)
                    self.assertEqual(len(glass["dispersion"]["c_um2"]), 3)
                for approximation in body["approximations"]:
                    self.assertTrue(approximation["code"])
                    self.assertTrue(approximation["description"])


if __name__ == "__main__":
    unittest.main()
