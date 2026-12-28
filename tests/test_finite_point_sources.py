"""The finite focus settings launch from the object plane at all configured fields."""
import unittest

from corpus_samples import read_json, record_dir


class FiniteFocus(unittest.TestCase):
    def test_finite_points_and_saved_samples(self):
        for record_id in (
            "lens-416ffc2eed9b", "lens-587c068599ed", "lens-5e9de0f90966",
            "lens-ae7573d8fd52", "lens-45c4ad2bf75f",
        ):
            folder = record_dir(record_id)
            project = read_json(folder / "project.json")
            record = read_json(folder / "record.json")
            evidence = read_json(folder / "evidence.json")["sections"]["point_pupil"]
            self.assertEqual(evidence["project_sha256"], record["native_project"]["sha256"])
            samples = {s["configuration_id"]: s for s in evidence["samples"]}
            sensor_x = project["observations"][0]["pose"]["position_mm"][0]
            for config in project["configurations"]:
                key = config["configuration_id"]
                if key.endswith("Infinity"):
                    self.assertNotIn(key, samples)
                    continue
                with self.subTest(record=record_id, configuration=key):
                    distance = int(key.removeprefix("Focus").removesuffix("mm"))
                    positions = {p["instance_id"]: p["nominal_pose"]["position_mm"]
                                 for p in config["component_poses"]}
                    sample = samples[key]
                    self.assertGreater(sample["point_pupil_sine"], 0)
                    self.assertTrue(sample["axial_scan"])
                    for entry in config["source_models"]:
                        model = entry["source_model"]
                        self.assertAlmostEqual(sensor_x - positions[entry["instance_id"]][0], distance)
                        self.assertEqual(model["waist_position_mm"], 0)
                        self.assertEqual(model["point_pupil_sine"], sample["point_pupil_sine"])
