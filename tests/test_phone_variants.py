"""The phone variants use a second stop or a real folded path."""

import math
import unittest

from corpus_samples import read_json, record_dir
from os_optics_lens.canonical import record_hash, sha256_lf
from os_optics_lens.normalize import configuration_views
from os_optics_lens.project_facts import project_view


class PhoneVariants(unittest.TestCase):
    def load(self, record_id):
        folder = record_dir(record_id)
        record = read_json(folder / "record.json")
        path = folder / "project.json"
        self.assertEqual(record["record_hash"], record_hash(record))
        self.assertEqual(record["native_project"]["sha256"], sha256_lf(path.read_bytes()))
        project = read_json(path)
        spectrum = record["spectrum"]
        for bound in ("min_nm", "max_nm"):
            self.assertEqual(spectrum["sampling_span_nm"][bound], spectrum["primary_wavelength_nm"])
        infinity = configuration_views(record, project)[0].view
        view = project_view(infinity, project, as_written=True, applies=lambda _: True, camera_evidence=False)
        outer = infinity["field"]["traced_chief_rays"]["samples"][-1]
        self.assertEqual(view["field"]["half_field_deg"], outer["field_deg"])
        self.assertEqual(view["field"]["max_image_height_mm"], outer["image_height_mm"])
        return project, view

    def test_fold_precedes_the_front_stop(self):
        project, view = self.load("lens-74269c6d381e")
        self.assertEqual(view["design"]["module_role"], "telephoto")
        self.assertIn("folded", view["design"]["structure_tags"])
        source, mirror, lens = project["components"]
        model = next(m["model"] for m in project["optical_models"] if m["model_id"] == mirror["optical_model_id"])
        self.assertEqual(model["surfaces"][0]["traced"], "REFLECTED")
        w, x, y, z = mirror["nominal_pose"]["quaternion_wxyz"]
        self.assertEqual((x, z), (0, 0))
        # The mirror normal bisects +X and -Z. A ray arriving along +Z exits along +X.
        self.assertAlmostEqual(2 * w * y, math.sqrt(0.5))
        self.assertAlmostEqual(1 - 2 * y * y, -math.sqrt(0.5))
        sx, sy, sz = source["nominal_pose"]["position_mm"]
        mx, my, mz = mirror["nominal_pose"]["position_mm"]
        self.assertEqual((sx, sy), (mx, my))
        self.assertLess(sz, mz)
        self.assertEqual((my, mz), tuple(lens["nominal_pose"]["position_mm"][1:]))
        self.assertLess(mx, lens["nominal_pose"]["position_mm"][0])

    def test_folded_unit_focus_keeps_the_mirror_and_receiver_fixed(self):
        folder = record_dir("lens-74269c6d381e")
        project = read_json(folder / "project.json")
        far, near = configuration_views(read_json(folder / "record.json"), project)
        self.assertEqual(far.view["field"]["kind"], "ANGULAR")
        self.assertEqual(near.view["design"]["conjugate"], "FINITE_TO_FINITE")
        self.assertEqual(near.view["field"]["kind"], "OBJECT_HEIGHT")
        self.assertNotIn("nominal_f_number", near.view["aperture"])
        state = next(c for c in project["configurations"] if c["configuration_id"] == near.configuration_id)
        positions = {p["instance_id"]: p["nominal_pose"]["position_mm"] for p in state["component_poses"]}
        self.assertEqual(set(positions), {"SRC", "LENS"})
        self.assertFalse(state.get("observation_poses"))
        evidence = read_json(folder / "evidence.json")["sections"]["near_focus"]
        self.assertEqual(positions["SRC"][2], evidence["object_z_mm"])
        self.assertEqual(positions["LENS"][0], state["system_aperture"]["entrance_pupil_z_mm"])
        self.assertAlmostEqual(positions["LENS"][0] - project["components"][2]["nominal_pose"]["position_mm"][0],
                               evidence["lens_shift_from_infinity_mm"])
        self.assertLess(evidence["lens_shift_from_infinity_mm"], 0)

    def test_two_stop_telephotos_retain_signed_air_spacings(self):
        for record_id, offsets, openings in (
            ("lens-d5a68f70bf17", (0.507, 3.114), (9.59 / 5.60, 1.309)),
            ("lens-8bd7db36f4c2", (0.515, 4.710), (11.20 / 6.10, 1.462)),
        ):
            with self.subTest(record_id=record_id):
                project, view = self.load(record_id)
                self.assertEqual(view["design"]["module_role"], "telephoto")
                models = {row["model_id"]: row["model"] for row in project["optical_models"]}
                assembly = [c for c in project["components"] if c["optical_role"] in ("lens", "filter")]
                self.assertEqual(len(assembly), 6)
                plates = [c for c in project["components"] if c["optical_role"] == "aperture"]
                self.assertEqual(len(plates), 2)
                for plate, position, radius in zip(plates, offsets, openings, strict=True):
                    model = models[plate["optical_model_id"]]
                    self.assertEqual(model["model_kind"], "APERTURE_STOP")
                    self.assertEqual(plate["nominal_pose"]["position_mm"], [position, 0, 0])
                    self.assertEqual(float(model["plane_z_mm"]), 0)
                    self.assertAlmostEqual(float(model["opening_radius_mm"]), radius)
                    self.assertGreater(float(model["edge_radius_mm"]), radius)

    def test_two_physical_openings(self):
        project, view = self.load("lens-ff187c3d0062")
        self.assertEqual(view["design"]["module_role"], "main_camera")
        stops = [entry["model"] for entry in project["optical_models"]
                 if entry["model"]["model_kind"] == "APERTURE_STOP"]
        self.assertEqual(len(stops), 2)
        self.assertEqual(float(stops[1]["opening_radius_mm"]), 2.818)
        for stop in stops:
            self.assertLess(float(stop["opening_radius_mm"]), float(stop["edge_radius_mm"]))
        self.assertIn("entrance_pupil_f_number", view["aperture"])
