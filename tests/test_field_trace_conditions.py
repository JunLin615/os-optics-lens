"""Check the conditions of chief-ray field evidence: current stop-centred traces and evidence carried over."""

import json
import math
import unittest

from corpus_samples import samples

VACUUM_LINE_SAMPLES = (4, 5, 6, 7, 8, 9, 10)
CARRIED_OVER_SAMPLES = (31,)
AIR_LINES = [486.1327, 587.5618, 656.2725]
TRANSMITTED = "TRANSMITTED"


def distortion_samples(record):
    return [entry for entry in record["performance"] if entry["metric"] == "distortion"]


def primary_index(record):
    spectrum = record["spectrum"]
    return spectrum["sampling_wavelengths_nm"].index(spectrum["primary_wavelength_nm"])


def _beam_axis(quaternion):
    w, x, y, z = quaternion
    return (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))


def traced_angle_deg(folder, field_deg):
    """The angle the Project's field source for `field_deg` sets: its beam axis against the lens axis
    (RECORD_FORMAT, the reference of a traced point). A Project with no field source of its own is traced at the
    declared angle."""
    project = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    [lens] = [c for c in project["components"] if c.get("optical_role") == "lens"]
    lens_axis = _beam_axis(lens["nominal_pose"]["quaternion_wxyz"])
    angles = set()
    for component in project["components"]:
        if "source_model" in component:
            axis = _beam_axis(component["nominal_pose"]["quaternion_wxyz"])
            cosine = sum(a * b for a, b in zip(axis, lens_axis)) / math.sqrt(
                sum(a * a for a in axis) * sum(b * b for b in lens_axis))
            angles.add(math.degrees(math.acos(max(-1.0, min(1.0, cosine)))))
    near = [angle for angle in angles if abs(angle - field_deg) <= 5e-5]
    return near[0] if len(near) == 1 else field_deg


def stop_centred(record):
    """A current stop-centred check gives each field's chief rays (RECORD_FORMAT, inline form)."""
    fields = record["field"].get("verification", {}).get("fields") or []
    return bool(fields) and all("chief_rays" in entry for entry in fields)


class StopCentredFieldTrace(unittest.TestCase):
    """The FlareSim records, and carried-over records that were retraced, trace each field's stop-centred chief ray
    at the Project's vacuum lines."""

    @classmethod
    def setUpClass(cls):
        cls.records = list(samples(*VACUUM_LINE_SAMPLES)) + [
            (folder, record) for folder, record in samples(*CARRIED_OVER_SAMPLES) if stop_centred(record)]

    def test_batches_are_nonempty(self):
        self.assertTrue(self.records)

    def test_check_describes_the_current_revision(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                verification = record["field"]["verification"]
                self.assertNotIn("historical", verification)
                self.assertEqual(verification["wavelength_nm"], record["spectrum"]["sampling_wavelengths_nm"])
                self.assertEqual(verification["wavelength_medium"], "vacuum")
                self.assertEqual(verification["project_revision"], record["record_revision"])
                fields = verification["fields"]
                self.assertEqual([entry["field_deg"] for entry in fields], record["field"]["field_points_deg"])
                for entry in fields:
                    self.assertEqual([ray["wavelength_nm"] for ray in entry["chief_rays"]],
                                     verification["wavelength_nm"])

    def test_state_follows_the_traced_chief_rays(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                verification = record["field"]["verification"]
                fields = sorted(verification["fields"], key=lambda entry: entry["field_deg"])
                passed = [all(ray["outcome"] == TRANSMITTED for ray in entry["chief_rays"]) for entry in fields]
                if all(passed):
                    self.assertEqual(verification["state"], "MATCHED")
                    self.assertNotIn("verified_half_field_deg", verification)
                else:
                    self.assertEqual(verification["state"], "CLIPPED")
                    verified = 0.0
                    for entry, ok in zip(fields, passed):
                        if not ok:
                            break
                        verified = entry["field_deg"]
                    self.assertEqual(verification["verified_half_field_deg"], verified)
                for entry in fields:
                    for ray in entry["chief_rays"]:
                        if ray["outcome"] == TRANSMITTED:
                            self.assertGreaterEqual(ray["image_height_mm"], 0)
                        else:
                            self.assertNotIn("image_height_mm", ray)
                            self.assertTrue(ray["surface_id"])

    def test_distortion_comes_from_the_transmitted_d_line_chief_ray(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                efl = record["first_order"]["effective_focal_length_mm"]["value"]
                index = primary_index(record)
                fields = {entry["field_deg"]: entry for entry in record["field"]["verification"]["fields"]}
                sampled = set()
                for entry in distortion_samples(record):
                    field = fields[entry["field_deg"]]
                    ray = field["chief_rays"][index]
                    self.assertEqual(ray["outcome"], TRANSMITTED)
                    paraxial = efl * math.tan(math.radians(traced_angle_deg(folder, entry["field_deg"])))
                    self.assertAlmostEqual(field["paraxial_image_height_mm"], paraxial, delta=1e-6)
                    expected = (ray["image_height_mm"] - paraxial) / paraxial * 100
                    self.assertAlmostEqual(entry["value_percent"], expected, delta=1e-3)
                    self.assertEqual(entry["value_percent"], field["distortion_percent"])
                    self.assert_current_trace(entry, record)
                    sampled.add(entry["field_deg"])
                for theta, field in fields.items():
                    if theta and theta not in sampled:
                        self.assertNotEqual(field["chief_rays"][index]["outcome"], TRANSMITTED)
                        self.assertIsNone(field["distortion_percent"])

    def assert_current_trace(self, value, record):
        conditions = value["trace_conditions"]
        self.assertEqual(conditions["method_basis"], "TRACED")
        self.assertEqual(conditions["project_revision"], record["record_revision"])
        self.assertEqual(conditions["wavelength_nm"], record["spectrum"]["primary_wavelength_nm"])
        self.assertEqual(conditions["wavelength_medium"], "vacuum")
        self.assertEqual(conditions["paraxial_reference_efl_mm"],
                         record["first_order"]["effective_focal_length_mm"]["value"])
        self.assertEqual(conditions["traced_by"], record["field"]["verification"]["traced_by"])

    def test_image_circle_is_labelled_by_how_it_was_obtained(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                circle = record["image_format"]["image_circle_diameter_mm"]
                efl = record["first_order"]["effective_focal_length_mm"]["value"]
                half = record["field"]["half_field_deg"]
                if circle["definition"].startswith("Twice the paraxial image height"):
                    self.assertNotIn("trace_conditions", circle)
                    conditions = circle["calculation_conditions"]
                    self.assertEqual(conditions["method_basis"], "PARAXIAL")
                    self.assertEqual(conditions["efl_mm"], efl)
                    self.assertEqual(conditions["wavelength_nm"], record["spectrum"]["primary_wavelength_nm"])
                    self.assertEqual(conditions["project_revision"], record["record_revision"])
                    self.assertAlmostEqual(circle["value"], 2 * efl * math.tan(math.radians(half)), delta=1.5e-4)
                else:
                    self.assertIn("traced", circle["definition"])
                    self.assertNotIn("calculation_conditions", circle)
                    self.assert_current_trace(circle, record)
                    outer = next(entry for entry in record["field"]["verification"]["fields"]
                                 if entry["field_deg"] == half)
                    ray = outer["chief_rays"][primary_index(record)]
                    self.assertEqual(ray["outcome"], TRANSMITTED)
                    self.assertAlmostEqual(circle["value"], 2 * ray["image_height_mm"], delta=1e-4)

    def test_estimates_are_for_discovery_only(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                diameter = record["image_format"]["image_circle_diameter_mm"]
                self.assertEqual(diameter["eligible_for"], "DISCOVERY_ONLY")


class CarriedOverFieldTrace(unittest.TestCase):
    """Records that keep a chief-ray trace of an earlier revision label it as such."""

    @classmethod
    def setUpClass(cls):
        cls.records = [(folder, record) for folder, record in samples(*CARRIED_OVER_SAMPLES)
                       if "historical" in record["field"].get("verification", {})]

    def test_batches_are_nonempty(self):
        if not self.records:
            self.skipTest("no record in these batches keeps an earlier revision's trace")

    def test_current_field_check_is_not_claimed(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                verification = record["field"]["verification"]
                self.assertEqual(verification["state"], "NOT_CHECKED")
                self.assertEqual(verification["wavelength_nm"], record["spectrum"]["sampling_wavelengths_nm"])
                self.assertEqual(verification["wavelength_medium"], "vacuum")
                self.assertEqual(verification["project_revision"], record["record_revision"])

    def test_historical_field_check_keeps_its_conditions(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                historical = record["field"]["verification"]["historical"]
                self.assertEqual(historical["state"], "MATCHED")
                self.assertEqual(historical["wavelength_nm"], AIR_LINES)
                self.assertEqual(historical["wavelength_nm"], record["spectrum"]["sampling_wavelengths_air_nm"])
                # os-optics read the air-line numbers as vacuum wavelengths (#218).
                self.assertEqual(historical["wavelength_medium"], "vacuum")
                self.assertLess(historical["project_revision"], record["record_revision"])
                self.assertNotEqual(historical["project_sha256"], record["native_project"]["sha256"])
                self.assertTrue(historical["traced_by"])

    def test_distortion_samples_are_labelled_historical(self):
        for folder, record in self.records:
            with self.subTest(record=folder.name):
                entries = distortion_samples(record)
                self.assertTrue(entries)
                historical = record["field"]["verification"]["historical"]
                for entry in entries:
                    conditions = entry["trace_conditions"]
                    self.assertEqual(conditions["method_basis"], "HISTORICAL")
                    self.assertEqual(conditions["project_revision"], historical["project_revision"])
                    self.assertEqual(conditions["project_sha256"], historical["project_sha256"])
                    self.assertEqual(conditions["wavelength_nm"], historical["wavelength_nm"])
                    self.assertEqual(conditions["wavelength_medium"], historical["wavelength_medium"])
                    self.assertIs(conditions["retraced_at_project_wavelengths"], False)
                    self.assertGreater(conditions["paraxial_reference_efl_mm"], 0)


if __name__ == "__main__":
    unittest.main()
