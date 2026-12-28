"""Check the launch and focal geometry against the saved paired-conic prescriptions."""

import math
import unittest

from corpus_samples import read_json, record_dir


class FiniteConjugateRelays(unittest.TestCase):
    def test_axial_cone_reaches_the_diaphragm(self):
        for record_id in ("lens-1926b7e1ad87", "lens-c236855eb63f", "lens-a6e7f831a250"):
            with self.subTest(record_id=record_id):
                folder = record_dir(record_id)
                project = read_json(folder / "project.json")
                record = read_json(folder / "record.json")
                evidence = read_json(folder / "evidence.json")["sections"]["finite_conjugate"]
                _, front, stop, _ = [entry["model"] for entry in project["optical_models"]]
                source = project["components"][1]
                index = evidence["air_index"]
                if "medium" in source:
                    bath = next(m for m in project["model_materials"] if m["material_id"] == source["medium"])
                    index = float(bath["dispersion"]["refractive_index"])
                self.assertAlmostEqual(index, evidence["object_index"])
                face = front["surfaces"][-2]
                radius = float(face["radius_mm"])
                opening = float(stop["opening_radius_mm"])
                sag = opening**2 / (radius + math.sqrt(radius**2 - (1 + float(face["conic"])) * opening**2))
                distance = record["first_order"]["working_distance_mm"]["value"]
                sine = opening / math.hypot(distance + sag, opening)
                self.assertAlmostEqual(source["source_model"]["point_pupil_sine"], sine)
                self.assertAlmostEqual(project["system_aperture"]["value"], sine * index)
                self.assertAlmostEqual(record["aperture"]["object_numerical_aperture"]["value"], sine * index)
                self.assertEqual(evidence["fields"][0]["arrivals_per_ring"], [16, 16, 16, 16, 16, 0])

    def test_common_focal_stop_in_inspection_relay(self):
        folder = record_dir("lens-1926b7e1ad87")
        project = read_json(folder / "project.json")
        evidence = read_json(folder / "evidence.json")["sections"]["finite_conjugate"]
        group, front, _, back = [entry["model"] for entry in project["optical_models"]]
        first_z, stop_z, last_z = [m["pose"]["position_mm"][2] for m in group["members"]]
        n = evidence["glass_index"] / evidence["air_index"]
        for optic, gap, face in ((front, stop_z - first_z, 0), (back, last_z - stop_z, 1)):
            thickness = float(optic["surfaces"][1]["vertex_z_mm"])
            radius = abs(float(optic["surfaces"][face]["radius_mm"]))
            air_gap = gap - thickness if face == 0 else gap
            self.assertAlmostEqual(air_gap + thickness / n, radius / (n - 1))
