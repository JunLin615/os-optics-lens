"""Pin the marker for microscope objective Projects traced opposite to their use (#244)."""
from __future__ import annotations

import math
import unittest

from corpus_samples import read_json, record_dir

CODE = "REVERSED_OBJECTIVE_MODEL"
LEAD = "The Project runs opposite to the objective's use: collimated light enters on the tube side"
REVERSED = {
    # Collimated reverse trace to the specimen, with a separate tube lens in use.
    "lens-2ed10271121b": "infinity", "lens-77dc0c99cba5": "infinity",
    "lens-830572259999": "infinity", "lens-863c47db90de": "infinity",
    "lens-ac64c6d846a4": "infinity", "lens-af99f2e1ff77": "infinity",
    "lens-973d438db650": "infinity", "lens-4a3cfbaf3fa4": "infinity",
    "lens-5d1a1245b789": "infinity", "lens-931064045d5a": "infinity",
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

    def test_combined_objective_and_tube_lens_start_at_the_specimen(self):
        folder = record_dir("lens-6784adb4903b")
        record = read_json(folder / "record.json")
        self.assertEqual(record["design"]["conjugate"], "FINITE_TO_FINITE")
        self.assertEqual(markers(record), [])
        project = read_json(folder / "project.json")
        models = {m["model_id"]: m["model"] for m in project["optical_models"]}
        train = [models[m["model_id"]] for m in models["LENS"]["members"]]
        self.assertEqual(float(train[0]["surfaces"][1]["vertex_z_mm"]), 0.17)
        self.assertEqual(float(train[1]["surfaces"][0]["radius_mm"]), -5.9965)
        self.assertEqual(float(train[-2]["surfaces"][0]["radius_mm"]), 68.7541)
        for component in project["components"]:
            if "source_model" in component:
                self.assertLess(component["nominal_pose"]["position_mm"][2], 0)
                self.assertGreater(component["source_model"]["point_pupil_sine"], 0)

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
