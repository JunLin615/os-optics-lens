"""Check the sigma-ff records: manifest, hashes, and that each Project images an axial point.

Issue #129 found 21 Projects without the aspheric surfaces their publications print and one
Project whose image plane sat 23.06 mm behind the paraxial focus. The record facts stayed
consistent in both cases. Only the Project's own imaging shows the defect.

The static tests compare the image plane with the record's engine-computed back focus. The
engine test traces each Project and bounds its on-axis spot at the image plane.

Every check runs on the records that batch sigma-ff-1 accepted, selected by its manifest. Later
batches in the same collection carry their own manifests and are not bound by this batch's
assumptions, such as its lens orientation or its image-plane tolerance.
"""

import importlib.util
import json
import unittest
from collections import Counter
from pathlib import Path

from os_optics_lens.canonical import record_hash, sha256_lf

ROOT = Path(__file__).resolve().parents[1]
COLLECTION = ROOT / "records/sigma-ff"
MANIFEST = COLLECTION / "batch-sigma-ff-1.json"
BATCH_ID = "sigma-ff-1"

# The paraxial focus of every healthy record lies within 0.012 mm of its image plane. The defect
# in #129 put one image plane 23.06 mm past the focus.
IMAGE_PLANE_TO_FOCUS_TOLERANCE_MM = 0.05
# Before the fix, on-axis RMS spots were 239 to 4470 um. After it they are 0.15 to 6.2 um.
# The bound is below a full-frame circle of confusion of about 30 um.
ON_AXIS_RMS_SPOT_LIMIT_MM = 0.020


def manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def records():
    """(folder, record) for each record this batch accepted, in record ID order."""
    for record_id in sorted(manifest()["accepted_record_ids"]):
        folder = COLLECTION / record_id
        yield folder, json.loads((folder / "record.json").read_text(encoding="utf-8"))


def project_of(folder):
    return json.loads((folder / "project.json").read_text(encoding="utf-8"))


def lens_unit(project):
    """(member pose z, model) for each member of the LENS unit, in order."""
    models = {m["model_id"]: m for m in project["optical_models"]}
    unit = models["LENS"]["model"]
    return [(member["pose"]["position_mm"][2], models[member["model_id"]]["model"])
            for member in unit["members"]]


def optical_surfaces(project):
    """(vertex z, surface) for every surface of the LENS unit, in the unit frame."""
    return [(z0 + float(surface["vertex_z_mm"]), surface)
            for z0, model in lens_unit(project) if model["model_kind"] == "SURFACE_SEQUENCE"
            for surface in model["surfaces"]]


def image_plane_z(project):
    """The image plane's distance from the unit origin along the lens axis."""
    (lens,) = [c for c in project["components"] if c["instance_id"] == "LENS"]
    (image,) = [o for o in project["observations"] if o["observation_id"] == "image_plane"]
    origin, at = lens["nominal_pose"]["position_mm"], image["pose"]["position_mm"]
    # The batch places the unit's +Z along the global +X axis.
    if lens["nominal_pose"]["quaternion_wxyz"] != [0.5, 0.5, 0.5, 0.5]:
        raise AssertionError("unexpected lens orientation")
    if at[1:] != origin[1:]:
        raise AssertionError("image plane off the lens axis")
    return at[0] - origin[0]


class SigmaFullFrameBatchTest(unittest.TestCase):
    def test_manifest_accounts_for_each_accepted_record_once(self):
        batch = manifest()
        self.assertEqual(batch["batch_id"], BATCH_ID)
        rows = batch["outcomes"]
        self.assertEqual(batch["counts"]["inputs"], len(rows))
        counts = Counter(row["outcome"] for row in rows)
        for outcome in ("ACCEPTED", "DEFERRED", "CONVERSION_FAILED"):
            self.assertEqual(batch["counts"][outcome.lower()], counts[outcome])
        accepted = [row["record_id"] for row in rows if row["outcome"] == "ACCEPTED"]
        self.assertTrue(accepted, "batch sigma-ff-1 must accept records for its checks to run")
        self.assertEqual(len(accepted), len(set(accepted)))
        self.assertCountEqual(accepted, batch["accepted_record_ids"])
        for record_id in accepted:
            with self.subTest(record=record_id):
                self.assertTrue((COLLECTION / record_id / "record.json").is_file())
                record = json.loads((COLLECTION / record_id / "record.json").read_text(encoding="utf-8"))
                self.assertEqual(record["record_id"], record_id)

    def test_record_and_project_hashes_recompute(self):
        for folder, record in records():
            with self.subTest(record=folder.name):
                self.assertEqual(record["record_hash"], record_hash(record))
                self.assertEqual(record["native_project"]["sha256"],
                                 sha256_lf((folder / "project.json").read_bytes()))

    def test_image_plane_is_at_the_paraxial_back_focus(self):
        for folder, record in records():
            with self.subTest(record=folder.name):
                project = project_of(folder)
                bfl = record["first_order"]["back_focal_length_mm"]
                self.assertEqual(bfl["basis"], "ENGINE_COMPUTED")
                last_vertex = max(z for z, _ in optical_surfaces(project))
                focus = last_vertex + bfl["value"]
                self.assertLessEqual(abs(image_plane_z(project) - focus), IMAGE_PLANE_TO_FOCUS_TOLERANCE_MM)
                self.assertEqual(record["conversion"]["image_plane_z_mm"],
                                 record["first_order"]["total_track_mm"]["engine_value_mm"])
                self.assertAlmostEqual(float(record["conversion"]["image_plane_z_mm"]), image_plane_z(project),
                                       places=9)

    def test_aspheric_tag_matches_the_project(self):
        for folder, record in records():
            with self.subTest(record=folder.name):
                aspheric = any(surface.get("aspheric_coefficients")
                               for _, surface in optical_surfaces(project_of(folder)))
                self.assertEqual("aspheric" in record["design"]["structure_tags"], aspheric)

    def test_unit_display_name_carries_the_imported_table_digest(self):
        for folder, record in records():
            with self.subTest(record=folder.name):
                (unit,) = [m for m in project_of(folder)["optical_models"] if m["model_id"] == "LENS"]
                self.assertIn(f"source SHA-256 {record['conversion']['source_sha256']}", unit["display_name"])


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "the on-axis trace requires os-optics")
class SigmaFullFrameImagingTest(unittest.TestCase):
    def test_every_project_images_an_axial_point(self):
        from os_optics.local import EvaluationSession

        session = EvaluationSession()
        for folder, _ in records():
            with self.subTest(record=folder.name):
                evaluation = session.evaluate(project_of(folder), outputs=["readings"])
                reading = evaluation.results().monitor("image_plane")
                (arrival,) = reading["arrivals"]
                self.assertGreater(arrival["pupil_rays_arrived"], 0)
                self.assertLessEqual(arrival["pupil_rms_radius_mm"], ON_AXIS_RMS_SPOT_LIMIT_MM)


if __name__ == "__main__":
    unittest.main()
