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


def all_model_surfaces(project):
    """Every surface of every SURFACE_SEQUENCE model the Project declares."""
    return [surface for m in project["optical_models"] if m["model"]["model_kind"] == "SURFACE_SEQUENCE"
            for surface in m["model"]["surfaces"]]


def configured_payload(project, configuration_id):
    from os_optics.local import load_project

    return load_project(project).configured(configuration_id).payload()


def last_vertex_x(payload):
    """The design-frame position of the last optical surface vertex of a Project whose components lie along +X."""
    models = {m["model_id"]: m["model"] for m in payload["optical_models"]}
    vertices = []
    for component in payload["components"]:
        model = models.get(component.get("optical_model_id"))
        if model is None or model["model_kind"] != "SURFACE_SEQUENCE":
            continue
        if component["nominal_pose"]["quaternion_wxyz"] != [0.5, 0.5, 0.5, 0.5]:
            raise AssertionError("unexpected component orientation")
        x0 = component["nominal_pose"]["position_mm"][0]
        vertices.extend(x0 + float(surface["vertex_z_mm"]) for surface in model["surfaces"])
    return max(vertices)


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
                if record.get("configurations"):
                    self.check_configurations(project, record)
                    continue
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
                project = project_of(folder)
                surfaces = (all_model_surfaces(project) if record.get("configurations")
                            else [surface for _, surface in optical_surfaces(project)])
                aspheric = any(surface.get("aspheric_coefficients") for surface in surfaces)
                self.assertEqual("aspheric" in record["design"]["structure_tags"], aspheric)

    def check_configurations(self, project, record):
        """A multi-configuration record: in each infinite-conjugate configuration the fixed image plane lies at that
        configuration's paraxial back focus, and every configuration states the Project's total track."""
        if not importlib.util.find_spec("os_optics"):
            self.skipTest("configuring a Project requires os-optics")
        (image,) = [o for o in project["observations"] if o["observation_id"] == "image_plane"]
        image_x = image["pose"]["position_mm"][0]
        for view in record["configurations"]:
            with self.subTest(configuration=view["configuration_id"]):
                payload = configured_payload(project, view["configuration_id"])
                (configured_image,) = [o for o in payload["observations"] if o["observation_id"] == "image_plane"]
                self.assertEqual(configured_image["pose"]["position_mm"][0], image_x)
                first_order = view["first_order"]
                self.assertAlmostEqual(first_order["total_track_mm"]["value"], image_x, places=6)
                if view["conjugate"] != "INFINITE_TO_FINITE":
                    continue
                bfl = first_order["back_focal_length_mm"]
                self.assertEqual(bfl["basis"], "ENGINE_COMPUTED")
                focus = last_vertex_x(payload) + bfl["value"]
                self.assertLessEqual(abs(image_x - focus), IMAGE_PLANE_TO_FOCUS_TOLERANCE_MM)


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "the on-axis trace requires os-optics")
class OnAxisImaging(unittest.TestCase):
    def test_every_project_images_an_axial_point(self):
        from os_optics.local import EvaluationSession

        session = EvaluationSession()
        for folder, record in samples(35):
            project = project_of(folder)
            states = ([(view["configuration_id"], configured_payload(project, view["configuration_id"]))
                       for view in record["configurations"]] if record.get("configurations") else [(None, project)])
            for configuration_id, payload in states:
                with self.subTest(record=folder.name, configuration=configuration_id):
                    evaluation = session.evaluate(payload, outputs=["readings"])
                    reading = evaluation.results().monitor("image_plane")
                    arrivals = reading["arrivals"]
                    self.assertTrue(arrivals)
                    if configuration_id is None:
                        self.assertEqual(len(arrivals), 1)
                    for arrival in arrivals:
                        self.assertGreater(arrival["pupil_rays_arrived"], 0)
                        self.assertLessEqual(arrival["pupil_rms_radius_mm"], ON_AXIS_RMS_SPOT_LIMIT_MM)


if __name__ == "__main__":
    unittest.main()
