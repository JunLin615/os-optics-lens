"""FlareSim field evidence states the conditions it was obtained under (PR #168 review, issue #154).

Revision 2 of the converted FlareSim records moved their sources from the air F, d and C lines to the vacuum
lines. The stop-centred chief-ray trace behind the field check, the distortion samples and the traced
image-circle estimates was made on revision 1 at the air lines and is not repeated here. These tests hold the
records to that: the field check of the current revision is not reported as MATCHED, the revision 1 result is
kept with its own conditions, and each traced or paraxial value is labelled with where it comes from.

The records checked are the ones the original batch manifests accepted, keyed by collection and record ID, so a
later batch or collection is not bound by this conversion.
"""

import json
import math
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RECORDS = REPO / "records"
BATCH_MANIFESTS = (
    "flaresim-canon/batch-canon-1.json",
    "flaresim-fujifilm-gfx/batch-fujifilm-gfx-1.json",
    "flaresim-fujifilm-x/batch-fujifilm-x-1.json",
    "flaresim-mft/batch-flaresim-mft-1.json",
    "flaresim-sigma/batch-sigma-1.json",
    "flaresim-sony/batch-sony-1.json",
    "flaresim-tamron/batch-tamron-1.json",
)
AIR_LINES = [486.1327, 587.5618, 656.2725]
AIR_D = 587.5618


def converted_records():
    """(collection, record_id, record) for every record the original FlareSim batches accepted."""
    for manifest in BATCH_MANIFESTS:
        collection = manifest.split("/")[0]
        accepted = json.loads((RECORDS / manifest).read_text(encoding="utf-8"))["accepted_record_ids"]
        for record_id in sorted(accepted):
            path = RECORDS / collection / record_id / "record.json"
            yield collection, record_id, json.loads(path.read_text(encoding="utf-8"))


class FieldEvidenceProvenance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = list(converted_records())

    def test_batches_are_nonempty(self):
        self.assertTrue(self.records)

    def test_current_field_check_is_not_claimed(self):
        for collection, record_id, record in self.records:
            with self.subTest(record=f"{collection}/{record_id}"):
                verification = record["field"]["verification"]
                self.assertEqual(verification["state"], "NOT_CHECKED")
                self.assertEqual(verification["wavelength_nm"], record["spectrum"]["sampling_wavelengths_nm"])
                self.assertEqual(verification["wavelength_medium"], "vacuum")
                self.assertEqual(verification["project_revision"], record["record_revision"])

    def test_historical_field_check_keeps_its_conditions(self):
        for collection, record_id, record in self.records:
            with self.subTest(record=f"{collection}/{record_id}"):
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
        self.assertEqual(conditions["provenance"], "HISTORICAL")
        self.assertEqual(conditions["project_revision"], historical["project_revision"])
        self.assertEqual(conditions["project_sha256"], historical["project_sha256"])
        self.assertEqual((conditions["wavelength_nm"], conditions["wavelength_medium"]), (AIR_D, "air"))
        self.assertIs(conditions["retraced_at_project_wavelengths"], False)
        self.assertGreater(conditions["paraxial_reference_efl_mm"], 0)

    def test_distortion_samples_are_labelled_historical(self):
        for collection, record_id, record in self.records:
            with self.subTest(record=f"{collection}/{record_id}"):
                samples = [entry for entry in record["performance"] if entry["metric"] == "distortion"]
                self.assertTrue(samples)
                for entry in samples:
                    self.assert_historical_trace(entry, record)

    def test_image_circle_is_labelled_by_how_it_was_obtained(self):
        for collection, record_id, record in self.records:
            with self.subTest(record=f"{collection}/{record_id}"):
                circle = record["image_format"]["image_circle_diameter_mm"]
                if circle["definition"].startswith("Twice the paraxial image height"):
                    self.assertNotIn("trace_conditions", circle)
                    conditions = circle["calculation_conditions"]
                    efl = record["first_order"]["effective_focal_length_mm"]["value"]
                    self.assertEqual(conditions["provenance"], "PARAXIAL")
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
        for collection, record_id, record in self.records:
            with self.subTest(record=f"{collection}/{record_id}"):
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
