"""Pin the marker for microscope objective Projects traced opposite to their use (#244)."""
from __future__ import annotations

import math
import unittest

from corpus_samples import read_json, record_dir

CODE = "REVERSED_OBJECTIVE_MODEL"
LEAD = "The Project runs opposite to the objective's use: collimated light enters on the tube side"
REVERSED = {
    # source describes an objective delivering collimated light to the tube or zoom optics
    "lens-3550fadd9509": "afocal", "lens-b2c29c524e02": "afocal", "lens-9fcd4abd325e": "afocal",
    "lens-338912a2b997": "afocal", "lens-df730bf03d6b": "afocal", "lens-a30b625d7a66": "afocal",
    "lens-d04978d7dfd2": "infinity",
    # source states neither a tube length nor infinity correction
    "lens-80aaea27fdbf": "unstated", "lens-efd7c9a51436": "unstated",
}
PHRASE = {
    "afocal": "delivers a collimated beam from the specimen",
    "infinity": "infinity-corrected objective",
    "unstated": "states neither a tube length nor infinity correction",
}


def markers(record):
    return [entry for entry in record.get("approximations") or [] if entry.get("code") == CODE]


class ReversedObjectiveMarker(unittest.TestCase):
    def test_reversed_projects_carry_one_marker_with_the_source_conjugate(self):
        for record_id, kind in REVERSED.items():
            with self.subTest(record=record_id):
                record = read_json(record_dir(record_id) / "record.json")
                self.assertEqual(record["design"]["conjugate"], "INFINITE_TO_FINITE")
                found = markers(record)
                self.assertEqual(len(found), 1)
                self.assertTrue(found[0]["detail"].startswith(LEAD))
                self.assertIn(PHRASE[kind], found[0]["detail"])

    def test_reversed_projects_take_collimated_light_on_the_tube_side(self):
        # A Gaussian whose Rayleigh range is at least ten times its source-to-waist distance stands for
        # collimated input within the Project.
        for record_id in REVERSED:
            with self.subTest(record=record_id):
                project = read_json(record_dir(record_id) / "project.json")
                beams = [c["source_model"] for c in project["components"] if "source_model" in c]
                self.assertTrue(beams)
                for beam in beams:
                    self.assertEqual(beam["model_kind"], "GAUSSIAN_BEAM")
                    rayleigh_mm = math.pi * beam["waist_radius_mm"] ** 2 / (beam["wavelength_nm"] * 1e-6)
                    self.assertGreaterEqual(rayleigh_mm, 10 * abs(beam["waist_position_mm"]))


if __name__ == "__main__":
    unittest.main()
