"""Compare sampled axial cones with native rays, including true and paraxial-only rim limits."""

import importlib.util
import math
import unittest

from corpus_samples import read_json, record_dir


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "pupil tracing requires os-optics")
class GeometricAperture(unittest.TestCase):
    def test_saved_launch_and_first_failure(self):
        from os_optics.local import trace_system_pupil

        for rid in ("84669c99a4a3", "2fd04ee9c066", "a30b625d7a66", "2c6e0c7cfe95", "4eb621ec1779",
                    "06e20626839b", "fb6bf8b53b60", "7378eefea5f9", "87dcf6662291", "a47c3c455333"):
            with self.subTest(record=rid):
                folder = record_dir("lens-" + rid)
                record = read_json(folder / "record.json")
                project = read_json(folder / "project.json")
                aperture = record["aperture"]
                check = aperture["verification"]
                self.assertEqual(check["project_revision"], record["record_revision"])
                launch = project["system_aperture"]
                finite = launch["object_conjugate"] == "FINITE"
                if finite:
                    source = next(c["source_model"] for c in project["components"] if "source_model" in c)
                    self.assertAlmostEqual(source["point_pupil_sine"] * check["air_index"], launch["value"])
                    self.assertEqual(source["waist_position_mm"], 0)
                    outer = aperture["sampled_object_numerical_aperture"]["value"]
                    outside = check["first_failure_object_na"]
                else:
                    outer = aperture["sampled_entrance_pupil_diameter_mm"]["value"]
                    outside = check["first_failure_entrance_diameter_mm"]
                    self.assertAlmostEqual(aperture["sampled_entrance_pupil_f_number"]["value"] * outer,
                                           record["first_order"]["effective_focal_length_mm"]["value"])

                def pupil(value):
                    return math.tan(math.asin(value / check["air_index"])) if finite else value

                samples = [(0, 0), (0, pupil(outer) / pupil(launch["value"])),
                           (0, pupil(outside) / pupil(launch["value"]))]
                trace = trace_system_pupil(project, source_id="SRC", pupil_coordinates=samples)
                axial, marginal, failed = trace["rays"]
                self.assertEqual(axial["paths"][0]["lineage"], marginal["paths"][0]["lineage"])
                self.assertTrue(marginal["observations"][0]["counted"])
                self.assertEqual(marginal["observations"][0]["observation_id"], "image_plane")
                self.assertAlmostEqual(0.5 / marginal["observations"][0]["numerical_aperture"],
                                       aperture["sampled_working_f_number"]["value"])
                self.assertEqual(failed["paths"][0]["termination_surface_id"], check["first_failure_surface"])
                self.assertFalse(any(obs["counted"] for obs in failed["observations"]))
