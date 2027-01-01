"""Check the optical and physical bounds of the revised field cases."""

import unittest

from corpus_samples import record_dir, read_json
from os_optics_lens.project_facts import project_view


def load(record_id):
    folder = record_dir(record_id)
    record = read_json(folder / "record.json")
    project = read_json(folder / "project.json")
    members = {entry["model_id"]: entry["model"] for entry in project["optical_models"]}
    view = project_view(record, project, as_written=True, applies=lambda _: True, camera_evidence=False)
    return members, record, view


class FiniteEdges(unittest.TestCase):
    def test_cemented_pair_has_two_outlines(self):
        members, _, _ = load("lens-29fb38e6a39f")
        pair = members["LENS-L1"]
        front, interface, rear = pair["surfaces"]
        self.assertEqual(front["clear_radius_mm"], pair["edge_radius_mm"])
        self.assertLess(float(interface["edge_radius_mm"]), float(pair["edge_radius_mm"]))
        self.assertEqual(rear["edge_radius_mm"], interface["edge_radius_mm"])
        self.assertLess(float(rear["clear_radius_mm"]), float(rear["edge_radius_mm"]))

    def test_opposing_lands_and_wider_rear_faces(self):
        members, record, view = load("lens-b9d9b41c6dc6")
        back = members["OPTIC-L6"]["surfaces"][-1]
        front, interface, rear = members["OPTIC-L7"]["surfaces"]
        for face in (back, front):
            self.assertEqual(face["rim_finish"], "FLAT")
            self.assertEqual(float(face["edge_radius_mm"]), 12.5277)
        for face in (interface, rear):
            self.assertGreater(float(face["clear_radius_mm"]), float(front["edge_radius_mm"]))
        trace = record["field"]["verification"]
        self.assertEqual(trace["state"], "MATCHED")
        for sample in trace["fields"]:
            self.assertEqual(sample["chief_rays"][0]["outcome"], "TRANSMITTED")
        self.assertEqual(view["field"]["half_field_deg"], 25.29)
        self.assertEqual(view["field"]["max_image_height_mm"],
                         trace["fields"][-1]["chief_rays"][0]["image_height_mm"])

    def test_flat_land_is_outside_front_clear_radius(self):
        # Full record IDs, so that scripts/select_record_tests.py selects this module when these records change.
        for record_id in ("lens-1145ed4c2d49", "lens-6f28fc99bba0", "lens-84080affda31", "lens-ddadceaa1b5e"):
            with self.subTest(lens=record_id):
                members, record, view = load(record_id)
                lens = members["LENS-L6"]
                front, rear = lens["surfaces"]
                self.assertEqual(front["rim_finish"], "FLAT")
                self.assertEqual(front["clear_radius_mm"], front["edge_radius_mm"])
                self.assertLess(float(front["edge_radius_mm"]), float(lens["edge_radius_mm"]))
                self.assertEqual(rear["clear_radius_mm"], lens["edge_radius_mm"])
                outer = record["field"]["traced_chief_rays"][0]
                self.assertEqual(view["field"]["half_field_deg"], outer["field_deg"])
                self.assertEqual(view["field"]["max_image_height_mm"], outer["image_height_mm"])
