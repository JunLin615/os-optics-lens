"""The native launch aperture and a physical iris are distinct retrieval facts."""

import tempfile
import unittest
from pathlib import Path

from os_optics_lens import query
from os_optics_lens.build import build_index
from os_optics_lens.normalize import system_aperture_names
from os_optics_lens.project_facts import project_view
from os_optics_lens.store import Index
from test_build_foundation import copy_optical_fixture


class SystemApertureTest(unittest.TestCase):
    def test_entrance_pupil_is_the_only_system_aperture_in_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_optical_fixture(root, "lens-09725ec90206")
            path = root / "index.sqlite"
            build_index(root, path)
            with Index.open(path) as index:
                (config,) = index.iter_configurations()
                aperture = config["view"]["aperture"]
                stop = aperture["stop_opening_diameter_mm"]
                self.assertEqual(stop["basis"], "PROJECT_DECLARED")
                self.assertAlmostEqual(stop["value"], 4.778181525254)
                self.assertIs(stop["system_aperture"], False)
                pupil = aperture["entrance_pupil_diameter_mm"]
                self.assertAlmostEqual(pupil["value"], 7.585727630032258)
                self.assertIs(pupil["system_aperture"], True)
                result = query.facets(index, facets=["system_aperture"])["result"]
                self.assertEqual(result["facets"]["system_aperture"]["values"],
                                 [["entrance_pupil_diameter_mm", 1]])

    def test_configuration_override_and_independently_measured_cone(self):
        project = {
            "system_aperture": {"kind": "IMAGE_F_NUMBER", "value": 4},
            "configurations": [
                {"configuration_id": "Far"},
                {"configuration_id": "Near", "system_aperture": {"kind": "OBJECT_NA", "value": 0.12,
                                                                     "primary_wavelength_nm": 550}},
                {"configuration_id": "Clipped", "system_aperture": {"kind": "OBJECT_NA", "value": 0.2,
                                                                     "primary_wavelength_nm": 550}},
                {"configuration_id": "Red", "system_aperture": {"kind": "OBJECT_NA", "value": 0.12,
                                                                    "primary_wavelength_nm": 650}},
                {"configuration_id": "Iris", "system_aperture": {"kind": "FLOAT_BY_STOP",
                                                                   "stop_surface_id": "Iris/stop"}},
            ],
        }
        aperture = {
            "f_number": {"basis": "PROJECT_DECLARED", "value": 4},
            "object_numerical_aperture": {"basis": "PROJECT_DERIVED", "value": 0.12, "system_aperture": True,
                                          "conditions": {"wavelength_nm": 550}},
            "stop_opening_diameter_mm": {"basis": "PROJECT_DECLARED", "value": 8, "system_aperture": True},
        }
        for cid, names in (("Far", ["f_number"]), ("Near", ["object_numerical_aperture"]),
                           ("Clipped", []), ("Red", []), ("Iris", ["stop_opening_diameter_mm"])):
            with self.subTest(configuration=cid):
                record = {"configuration": {"configuration_id": cid}, "aperture": aperture}
                view = project_view(record, project, as_written=False, applies=lambda ref: True, camera_evidence=False)
                self.assertEqual(system_aperture_names(view), names)
                self.assertEqual(view["aperture"]["object_numerical_aperture"]["value"], 0.12)

    def test_native_setting_supplies_a_missing_record_quantity(self):
        for kind, name, value in (("ENTRANCE_PUPIL_DIAMETER", "entrance_pupil_diameter_mm", 8),
                                  ("OBJECT_NA", "object_numerical_aperture", 0.12),
                                  ("IMAGE_F_NUMBER", "f_number", 4)):
            with self.subTest(kind=kind):
                project = {"system_aperture": {"kind": kind, "value": value, "object_conjugate": "FINITE",
                                               "primary_wavelength_nm": 532, "entrance_pupil_z_mm": 0}}
                record = {"aperture": {"stop_opening_diameter_mm": {
                    "basis": "PROJECT_DECLARED", "value": 8, "system_aperture": True,
                }}}
                view = project_view(record, project, as_written=True, applies=lambda ref: True, camera_evidence=False)
                self.assertEqual(system_aperture_names(view), [name])
                fact = view["aperture"][name]
                self.assertEqual((fact["basis"], fact["value"]), ("PROJECT_DECLARED", value))
                self.assertEqual(fact["conditions"], {"wavelength_nm": 532, "object_conjugate": "FINITE",
                                                      "entrance_pupil_z_mm": 0})
                self.assertEqual(view["aperture"]["stop_opening_diameter_mm"]["value"], 8)

    def test_single_stop_fallback_without_system_aperture(self):
        project = {
            "components": [{"optical_role": "lens", "optical_model_id": "stop"}],
            "optical_models": [{"model_id": "stop", "model": {"model_kind": "APERTURE_STOP",
                                                              "opening_radius_mm": "4", "edge_radius_mm": "8"}}],
        }
        view = project_view({}, project, as_written=True, applies=lambda ref: True, camera_evidence=False)
        self.assertEqual(system_aperture_names(view), ["stop_opening_diameter_mm"])
