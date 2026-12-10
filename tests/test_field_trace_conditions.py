"""Check the field conditions on historical chief-ray traces after a change of wavelength convention."""

import math
import unittest

from corpus_samples import samples

VACUUM_LINE_SAMPLES = (4, 5, 6, 7, 8, 9, 10)
AIR_LINES = [486.1327, 587.5618, 656.2725]
AIR_D = 587.5618


class FieldEvidenceProvenance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = list(samples(*VACUUM_LINE_SAMPLES))

    def test_batches_are_nonempty(self):
        self.assertTrue(self.records)

    def test_current_field_check_is_not_claimed(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                verification = record["field"]["verification"]
                self.assertEqual(verification["state"], "NOT_CHECKED")
                self.assertEqual(verification["wavelength_nm"], record["spectrum"]["sampling_wavelengths_nm"])
                self.assertEqual(verification["wavelength_medium"], "vacuum")
                self.assertEqual(verification["project_revision"], record["record_revision"])

    def test_historical_field_check_keeps_its_conditions(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                historical = record["field"]["verification"]["historical"]
                self.assertEqual(historical["state"], "MATCHED")
                self.assertEqual(historical["wavelength_nm"], AIR_LINES)
                self.assertEqual(historical["wavelength_nm"], record["spectrum"]["sampling_wavelengths_air_nm"])
                self.assertEqual(historical["wavelength_medium"], "air")
                self.assertEqual(historical["project_revision"], 1)
                self.assertLess(historical["project_revision"], record["record_revision"])
                self.assertNotEqual(historical["project_sha256"], record["native_project"]["sha256"])

    def assert_historical_trace(self, value, record):
        conditions = value["trace_conditions"]
        historical = record["field"]["verification"]["historical"]
        self.assertEqual(conditions["method_basis"], "HISTORICAL")
        self.assertEqual(conditions["project_revision"], historical["project_revision"])
        self.assertEqual(conditions["project_sha256"], historical["project_sha256"])
        self.assertEqual((conditions["wavelength_nm"], conditions["wavelength_medium"]), (AIR_D, "air"))
        self.assertIs(conditions["retraced_at_project_wavelengths"], False)
        self.assertGreater(conditions["paraxial_reference_efl_mm"], 0)

    def test_distortion_samples_are_labelled_historical(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                samples = [entry for entry in record["performance"] if entry["metric"] == "distortion"]
                self.assertTrue(samples)
                for entry in samples:
                    self.assert_historical_trace(entry, record)

    def test_image_circle_is_labelled_by_how_it_was_obtained(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                circle = record["image_format"]["image_circle_diameter_mm"]
                if circle["definition"].startswith("Twice the paraxial image height"):
                    self.assertNotIn("trace_conditions", circle)
                    conditions = circle["calculation_conditions"]
                    efl = record["first_order"]["effective_focal_length_mm"]["value"]
                    self.assertEqual(conditions["method_basis"], "PARAXIAL")
                    self.assertEqual(conditions["efl_mm"], efl)
                    self.assertEqual(conditions["wavelength_nm"], record["spectrum"]["primary_wavelength_nm"])
                    self.assertEqual(conditions["project_revision"], record["record_revision"])
                    half = math.radians(record["field"]["half_field_deg"])
                    self.assertAlmostEqual(circle["value"], 2 * efl * math.tan(half), delta=1.5e-4)
                else:
                    self.assertIn("traced", circle["definition"])
                    self.assertNotIn("calculation_conditions", circle)
                    self.assert_historical_trace(circle, record)

    def test_traced_estimate_notes_name_the_revision_1_trace(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                circle = record["image_format"]["image_circle_diameter_mm"]
                notes = [note for note in record["validation"]["evidence_notes"] if "image diameter estimate" in note]
                self.assertEqual(len(notes), 1)
                if "trace_conditions" in circle:
                    self.assertIn("traced image diameter estimate", notes[0])
                    self.assertIn("revision 1 chief-ray trace at the air d line", notes[0])
                else:
                    self.assertIn("paraxial image diameter estimate", notes[0])


if __name__ == "__main__":
    unittest.main()
