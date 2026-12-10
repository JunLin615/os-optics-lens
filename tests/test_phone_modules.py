"""Verify first-order properties, field evidence and native prescription identity."""

import hashlib
import json
import unittest

from corpus_samples import ROOT, samples


NOMINAL_FOCAL_LENGTH_MM = {
    "lens-052536c4ee7f": 5.04,
    "lens-1145ed4c2d49": 3.93,
    "lens-1688c988dd32": 1.54,
    "lens-39ba4140945f": 5.18,
    "lens-448351ea482b": 1.33,
    "lens-462bbeaaaccd": 2.46,
    "lens-6f28fc99bba0": 3.89,
    "lens-84080affda31": 5.59,
    "lens-9fcb19283c80": 1.53,
    "lens-a6be6a749993": 1.73,
    "lens-ddadceaa1b5e": 3.66,
}

def sha256(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def record_hash(record):
    body = {key: value for key, value in record.items() if key not in ("record_hash", "record_hash_method")}
    return sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8"))


class PhoneModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {folder.name: body for folder, body in samples(33)}

    def test_record_hash_and_evidence(self):
        for name, record in self.records.items():
            with self.subTest(record=name):
                self.assertEqual(record["record_hash"], record_hash(record))
                self.assertEqual(record["record_id"], name)
                self.assertEqual(record["schema"], "opensci.lens.record")
                evidence_path = ROOT / record["evidence_extract"]["path"]
                evidence_bytes = evidence_path.read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(sha256(evidence_bytes), record["evidence_extract"]["sha256"])
                project_path = ROOT / record["native_project"]["path"]
                project_bytes = project_path.read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(sha256(project_bytes), record["native_project"]["sha256"])

    def test_evidence_extract_follows_the_shared_contract(self):
        for name, record in self.records.items():
            with self.subTest(record=name):
                extract = load(ROOT / record["evidence_extract"]["path"])
                sections = extract.get("sections")
                self.assertTrue(
                    extract.get("schema") == "opensci.lens.evidence_extract"
                    and extract.get("record_id") == name
                    and isinstance(sections, dict) and bool(sections)
                    and all(value is not None for value in sections.values()),
                    "not the shared evidence-extract layout")

    def test_evidence_matches_the_record(self):
        for name, record in self.records.items():
            with self.subTest(record=name):
                sections = load(ROOT / record["evidence_extract"]["path"])["sections"]
                self.assertEqual(sections["engine"]["effective_focal_length_mm"],
                                 record["first_order"]["engine_check"]["effective_focal_length_mm"])
                self.assertEqual(sections["field_trace"]["samples"], record["field"]["traced_chief_rays"])
                self.assertEqual(record["image_format"]["image_circle_diameter_mm"],
                                 round(2 * sections["field_trace"]["samples"][0]["image_height_mm"], 4))
                project = load(ROOT / record["native_project"]["path"])
                self.assertEqual(project["schema"], "opensci.project")
                self.assertTrue(any(component.get("optical_role") == "source" for component in project["components"]))
                self.assertTrue(project["observations"][0]["observation_id"] == "image_plane")

    def test_paraxial_focal_length_matches_the_nominal_design(self):
        self.assertEqual(set(self.records), set(NOMINAL_FOCAL_LENGTH_MM))
        for name, record in self.records.items():
            with self.subTest(record=name):
                nominal = NOMINAL_FOCAL_LENGTH_MM[name]
                focal = record["first_order"]["effective_focal_length_mm"]
                self.assertEqual(focal["basis"], "ENGINE_COMPUTED")
                self.assertAlmostEqual(focal["value"], nominal, delta=0.75 * (0.005 + 0.003 * abs(nominal)))
                back_focus = record["first_order"]["back_focal_length_mm"]
                self.assertEqual(back_focus["basis"], "ENGINE_COMPUTED")
                self.assertGreater(back_focus["value"], 0)

    def test_derived_quantities_are_consistent(self):
        for name, record in self.records.items():
            with self.subTest(record=name):
                aperture = record["aperture"]
                self.assertNotIn("entrance_pupil_diameter_mm", aperture)
                self.assertEqual(aperture["stop_opening_diameter_mm"]["basis"], "DERIVED")
                self.assertEqual(aperture["f_number"]["system_aperture"], True)
                swept = record["field"]["traced_chief_rays"]
                self.assertTrue(swept)
                fraction = record["image_format"]["field_fraction_of_stated_half_field"]
                self.assertEqual(swept[0]["field_fraction"], fraction)
                self.assertAlmostEqual(record["image_format"]["image_circle_diameter_mm"],
                                       2 * swept[0]["image_height_mm"], places=4)
                self.assertEqual(record["spectrum"]["continuous_coverage_nm"]["state"], "UNCONFIRMED")
                self.assertEqual(record["spectrum"]["sampling_wavelengths_air_nm"], [587.56])
                self.assertGreater(record["spectrum"]["sampling_wavelengths_nm"][0], 587.56)
                self.assertIn("air model", record["spectrum"]["sampling_wavelengths_basis"])
                self.assertEqual(record["field"]["verification"]["state"], "TRACED")
                self.assertIsNone(record["field"]["field_points_deg"])
                self.assertEqual(record["design"]["aperture_validity"]["satisfies_stop_dependent_constraints"], False)
                codes = {entry["code"] for entry in record["approximations"]}
                self.assertIn("ND_VD_DISPERSION_MODEL", codes)
                self.assertIn("CLEAR_APERTURES_DERIVED", codes)

    def test_batch_spans_both_module_roles(self):
        roles = {record["design"]["module_role"] for record in self.records.values()}
        self.assertEqual(roles, {"main_camera", "ultrawide"})
        for record in self.records.values():
            self.assertEqual(record["design"]["design_scope"], "COMPLETE_SYSTEM")
            self.assertIn("mobile_imaging", record["design"]["application_tags"])
            self.assertGreaterEqual(record["design"]["aspheric_element_count"], 5)


if __name__ == "__main__":
    unittest.main()
