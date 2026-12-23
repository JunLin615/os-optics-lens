"""Check the admitted aperture, full field and fitted dispersion."""

import math
import unittest

from os_optics_lens.canonical import record_hash, sha256_lf
from corpus_samples import ROOT, corpus_records, sample_ids, samples

SAMPLES = (8,)
SERIES_DIAGONAL_MM = 43.2666


class AdmittedAperture(unittest.TestCase):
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

    def test_the_project_reports_the_aperture_it_admits(self):
        for folder, body in samples(*SAMPLES):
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

    def test_the_modelled_field_is_the_format_diagonal(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                field = body["field"]
                focal = abs(body["design"]["nominal_focal_length_mm"])
                half = math.degrees(math.atan(0.5 * SERIES_DIAGONAL_MM / focal))
                self.assertAlmostEqual(field["half_field_deg"], half, delta=1e-3)
                self.assertAlmostEqual(field["full_field_deg"], 2 * half, delta=2e-3)
                self.assertEqual(field["field_points_deg"][0], 0.0)
                self.assertAlmostEqual(field["field_points_deg"][-1],
                                       field["half_field_deg"], delta=1e-3)
                self.assertIn("43.2666", field["basis_note"])

    def test_recorded_efl_and_image_circle_estimate_are_consistent(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                first_order = body["first_order"]
                efl = first_order["effective_focal_length_mm"]["value"]
                self.assertEqual(efl, first_order["engine_check"]["effective_focal_length_mm"])
                estimate = body["image_format"]["image_circle_diameter_mm"]
                self.assertEqual(estimate["basis"], "DERIVED")
                self.assertEqual(estimate["eligible_for"], "DISCOVERY_ONLY")
                self.assertAlmostEqual(estimate["value"], self._image_circle(body), delta=5e-3)

    def test_image_circle_estimates_stay_out_of_project_facts(self):
        indexed = corpus_records()
        for rid in sample_ids(*SAMPLES):
            record = indexed[rid]
            with self.subTest(record=record.record_id):
                for view in record.views:
                    image_format = view.view.get("image_format")
                    if image_format is None:
                        continue
                    for member in ("image_circle_diameter_mm", "width_mm", "height_mm"):
                        self.assertNotIn(member, image_format)

    def test_no_format_facet_is_claimed(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                image_format = body["image_format"]
                self.assertNotIn("format_facets", image_format)
                self.assertNotIn("width_mm", image_format)
                self.assertTrue(image_format["format_basis"].startswith("NOT_STATED"))

    @staticmethod
    def _image_circle(body):
        """Twice the image height at the outer field: the paraxial height, scaled by the recorded
        distortion there when the estimate is traced."""
        efl = abs(body["first_order"]["effective_focal_length_mm"]["value"])
        half = body["field"]["half_field_deg"]
        paraxial = efl * math.tan(math.radians(half))
        if body["image_format"]["image_circle_diameter_mm"]["definition"].startswith("Twice the paraxial"):
            return 2.0 * paraxial
        outer = next(item for item in body["performance"]
                     if item["metric"] == "distortion" and item["field_deg"] == half)
        return 2.0 * paraxial * (1.0 + outer["value_percent"] / 100.0)

    def test_every_basis_is_in_the_vocabulary(self):
        vocabulary = {"SOURCE_STATED", "DERIVED", "ENGINE_COMPUTED", "PROJECT_DERIVED"}
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                self.assertIn(body["first_order"]["effective_focal_length_mm"]["basis"],
                              vocabulary)
                self.assertIn(body["first_order"]["back_focal_length_mm"]["basis"], vocabulary)
                for glass in body["materials"]["model_glasses"]:
                    self.assertTrue(glass["basis"].startswith("ND_VD_CAUCHY_SELLMEIER"))
                    self.assertEqual(len(glass["dispersion"]["b"]), 3)
                    self.assertEqual(len(glass["dispersion"]["c_um2"]), 3)
                for approximation in body["approximations"]:
                    self.assertTrue(approximation["code"])
                    self.assertTrue(approximation["description"])


if __name__ == "__main__":
    unittest.main()
