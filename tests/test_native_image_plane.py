"""Compare the native image plane with paraxial back focus and trace the on-axis RMS spot."""

import importlib.util
import json
import unittest

from corpus_samples import samples
from os_optics_lens.canonical import record_hash, sha256_lf

# The paraxial focus of every healthy record lies within 0.012 mm of its image plane. The defect
# in #129 put one image plane 23.06 mm past the focus.
IMAGE_PLANE_TO_FOCUS_TOLERANCE_MM = 0.05
# Before the fix, on-axis RMS spots were 239 to 4470 um. After it they are 0.15 to 6.2 um.
# The bound is below a full-frame circle of confusion of about 30 um.
ON_AXIS_RMS_SPOT_LIMIT_MM = 0.020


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


class ImagePlanePosition(unittest.TestCase):
    def test_record_and_project_hashes_recompute(self):
        for folder, record in samples(35):
            with self.subTest(record=folder.name):
                self.assertEqual(record["record_hash"], record_hash(record))
                self.assertEqual(record["native_project"]["sha256"],
                                 sha256_lf((folder / "project.json").read_bytes()))

    def test_image_plane_is_at_the_paraxial_back_focus(self):
        for folder, record in samples(35):
            with self.subTest(record=folder.name):
                project = project_of(folder)
                bfl = record["first_order"]["back_focal_length_mm"]
                self.assertEqual(bfl["basis"], "ENGINE_COMPUTED")
                last_vertex = max(z for z, _ in optical_surfaces(project))
                focus = last_vertex + bfl["value"]
                self.assertLessEqual(abs(image_plane_z(project) - focus), IMAGE_PLANE_TO_FOCUS_TOLERANCE_MM)
                self.assertAlmostEqual(image_plane_z(project),
                                       float(record["first_order"]["total_track_mm"]["engine_value_mm"]), places=9)

    def test_aspheric_tag_matches_the_project(self):
        for folder, record in samples(35):
            with self.subTest(record=folder.name):
                aspheric = any(surface.get("aspheric_coefficients")
                               for _, surface in optical_surfaces(project_of(folder)))
                self.assertEqual("aspheric" in record["design"]["structure_tags"], aspheric)


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "the on-axis trace requires os-optics")
class OnAxisImaging(unittest.TestCase):
    def test_every_project_images_an_axial_point(self):
        from os_optics.local import EvaluationSession

        session = EvaluationSession()
        for folder, _ in samples(35):
            with self.subTest(record=folder.name):
                evaluation = session.evaluate(project_of(folder), outputs=["readings"])
                reading = evaluation.results().monitor("image_plane")
                (arrival,) = reading["arrivals"]
                self.assertGreater(arrival["pupil_rays_arrived"], 0)
                self.assertLessEqual(arrival["pupil_rms_radius_mm"], ON_AXIS_RMS_SPOT_LIMIT_MM)


if __name__ == "__main__":
    unittest.main()
