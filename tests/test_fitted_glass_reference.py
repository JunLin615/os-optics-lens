"""Regression checks for fitted glass indices, source lines and rear-focus endpoints."""
import importlib.util
import math
import unittest

from corpus_samples import read_json, record_dir, samples


def law_index(material, vacuum_nm):
    law = material["dispersion"]
    squared = (vacuum_nm / 1000) ** 2
    return math.sqrt(1 + sum(float(b) * squared / (squared - float(c))
                             for b, c in zip(law["b"], law["c_um2"])))


class FittedGlassReference(unittest.TestCase):
    def test_zoom_last_element_dispersion(self):
        project = read_json(record_dir("lens-41c581732a51") / "project.json")
        last = next(m["model"] for m in project["optical_models"] if m["model_id"] == "LENS-L8")
        material_id, = last["media"]
        glass = next(m for m in project["model_materials"] if m["material_id"] == material_id)
        self.assertEqual(material_id, "MODEL_ND1P49171_VD57P4")
        self.assertEqual(glass["index_reference"]["index"], "RELATIVE_TO_AIR")
        self.assertEqual(glass["index_reference"]["wavelength"], "VACUUM")
        n_f, n_d, n_c = (law_index(glass, nm) for nm in (486.266176, 587.721865, 656.450687))
        gap = (1.49171 - 1) / 57.4
        self.assertAlmostEqual(n_d, 1.49171, places=10)
        self.assertAlmostEqual(n_f - n_c, gap, places=10)
        self.assertAlmostEqual(n_f - n_d, 0.60 * gap, places=10)

    def test_relative_fits_keep_vacuum_coordinates(self):
        # Sample both Cauchy families and both generations of three-line fits.
        for folder, _ in samples(2, 11, 14, 15, 19, 22, 26, 33, 34):
            project = read_json(folder / "project.json")
            for glass in project["model_materials"]:
                basis = glass.get("basis", "")
                if not ("solved to the vacuum" in basis or "fit to printed nd=" in basis
                        or "fitted to the two-term Cauchy curve through the source nd/Vd" in basis):
                    continue
                with self.subTest(record=folder.name, material=glass["material_id"]):
                    ref = glass["index_reference"]
                    self.assertEqual(ref["index"], "RELATIVE_TO_AIR")
                    self.assertEqual(ref["wavelength"], "VACUUM")
                    self.assertEqual(ref["stated_by"], "PUBLISHER")
                    self.assertEqual(float(ref["reference_air"]["temperature_c"]), 20)
                    self.assertEqual(float(ref["reference_air"]["pressure_pa"]), 101325)
                    band = glass["valid_band_nm"]
                    self.assertEqual(ref["source_band_nm"], [band["min_nm"], band["max_nm"]])

    def test_mixed_project_keeps_catalogue_wavelength_in_air(self):
        project = read_json(record_dir("lens-4670603fb1a1") / "project.json")
        glasses = {m["material_id"]: m for m in project["model_materials"]}
        model = glasses["MODEL_PSK2_ND1P56873_VD63P083"]
        self.assertEqual(glasses["PSK2"]["index_reference"]["wavelength"], "AIR")
        self.assertEqual(model["index_reference"]["wavelength"], "VACUUM")
        self.assertAlmostEqual(law_index(model, 587.721865), 1.568730036286, places=8)

    def test_preconverted_law_does_not_get_a_second_air_factor(self):
        project = read_json(record_dir("lens-00219ae7141e") / "project.json")
        glass = next(m for m in project["model_materials"] if m["material_id"] == "SIG-1.43700-95.10")
        self.assertNotEqual(glass.get("index_reference", {}).get("index"), "RELATIVE_TO_AIR")
        self.assertAlmostEqual(law_index(glass, 587.721865), 1.437 * 1.0002724216, places=7)

    @unittest.skipUnless(importlib.util.find_spec("os_optics"), "requires native paraxial analysis")
    def test_focal_lengths_and_receiver_placement(self):
        from os_optics.local.json_api import paraxial_analysis

        for rid, expected_efl in (("lens-0f9379753ff6", 84.999932), ("lens-1c4c3897e246", 79.999999),
                                  ("lens-0f065b6148a3", 300.000672)):
            with self.subTest(record=rid):
                folder = record_dir(rid)
                project = read_json(folder / "project.json")
                first = read_json(folder / "record.json")["first_order"]
                system = paraxial_analysis(project, {"components": ["LENS"], "wavelength_nm": 587.721865})["system"]
                self.assertAlmostEqual(system["efl_mm"], expected_efl, delta=1e-6)
                self.assertAlmostEqual(system["efl_mm"], first["effective_focal_length_mm"]["value"], places=9)
                self.assertAlmostEqual(system["bfl_mm"], first["back_focal_length_mm"]["value"], places=9)
                receiver = project["observations"][0]["pose"]["position_mm"][2]
                self.assertAlmostEqual(receiver, system["rear_focal_point_mm"][2], places=9)
                self.assertAlmostEqual(receiver, first["total_track_mm"]["value"], places=9)

    def test_fixed_receiver_is_independent_of_back_focus(self):
        folder = record_dir("lens-ec244ea2b8bb")
        project = read_json(folder / "project.json")
        first = read_json(folder / "record.json")["first_order"]
        self.assertEqual(project["observations"][0]["pose"]["position_mm"][2], 5.924497853)
        self.assertEqual(first["total_track_mm"]["value"], 5.924497853)
        self.assertNotAlmostEqual(first["back_focal_length_mm"]["value"], 0.524497853)

    def test_rear_focus_before_last_vertex_preserves_downstream_observation(self):
        folder = record_dir("lens-088ef64c0863")
        first = read_json(folder / "record.json")["first_order"]
        self.assertAlmostEqual(first["back_focal_length_mm"]["value"], -199.298383888, places=8)
        self.assertAlmostEqual(first["total_track_mm"]["value"], 46.61, places=8)

    def test_track_excludes_stop_standoff_at_fixed_phone_receiver(self):
        folder = record_dir("lens-3022f63d4022")
        project = read_json(folder / "project.json")
        first = read_json(folder / "record.json")["first_order"]
        self.assertEqual(project["observations"][0]["pose"]["position_mm"], [9.57, 0, 0])
        self.assertEqual(first["total_track_mm"]["value"], 9.52)

    def test_telephoto_span_uses_transmitted_chief_ray(self):
        for folder, record in samples(34):
            with self.subTest(record=folder.name):
                field = record["field"]
                self.assertEqual(field["verification"]["project_revision"], record["record_revision"])
                outer = max(field["traced_chief_rays"], key=lambda item: item["field_deg"])
                self.assertAlmostEqual(outer["field_deg"], 0.7 * field["half_field_deg"])
                image = record["image_format"]
                self.assertEqual(image["field_fraction_of_stated_half_field"], outer["field_fraction"])
                self.assertEqual(image["image_circle_diameter_mm"], round(2 * outer["image_height_mm"], 4))
