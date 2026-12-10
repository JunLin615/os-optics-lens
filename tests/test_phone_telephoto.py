"""Verify first-order properties, field evidence and native prescription identity."""

import hashlib
import json
import unittest

from corpus_samples import ROOT, samples


NOMINAL_FOCAL_LENGTH_MM = {
    "lens-3022f63d4022": 10.06,
    "lens-4c8e7cb2ec53": 8.64,
    "lens-a660f404d199": 5.84,
    "lens-ac3cf8954643": 5.7,
    "lens-c84ff2324a69": 9.0,
    "lens-e24cf973f935": 6.33,
    "lens-fdc228475b85": 7.01,
}

def sha256(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def record_hash(record):
    body = {key: value for key, value in record.items() if key not in ("record_hash", "record_hash_method")}
    return sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8"))


class PhoneTelephoto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {folder.name: body for folder, body in samples(34)}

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

    def test_paraxial_focal_length_matches_the_nominal_design(self):
        self.assertEqual(set(self.records), set(NOMINAL_FOCAL_LENGTH_MM))
        for name, record in self.records.items():
            with self.subTest(record=name):
                nominal = NOMINAL_FOCAL_LENGTH_MM[name]
                focal = record["first_order"]["effective_focal_length_mm"]
                self.assertEqual(focal["basis"], "ENGINE_COMPUTED")
                self.assertAlmostEqual(focal["value"], nominal, delta=0.75 * (0.005 + 0.005 * abs(nominal)))
                back_focus = record["first_order"]["back_focal_length_mm"]
                self.assertEqual(back_focus["basis"], "ENGINE_COMPUTED")
                self.assertGreater(back_focus["value"], 0)

    def test_telephoto_traits_and_derived_quantities(self):
        for name, record in self.records.items():
            with self.subTest(record=name):
                design = record["design"]
                self.assertEqual(design["module_role"], "telephoto")
                self.assertIs(design["folded"], False)
                self.assertEqual(design["focus"], "FIXED_AT_INFINITY")
                self.assertNotIn("folded", design["structure_tags"])
                self.assertEqual(record["validation"]["optical_solids"], "VALID")

                first = record["first_order"]
                efl = first["effective_focal_length_mm"]["value"]
                track = first["total_track_mm"]["value"]
                self.assertLess(track / efl, 1.1, "a telephoto record must keep its track below 1.1 x EFL")

                aperture = record["aperture"]
                self.assertNotIn("entrance_pupil_diameter_mm", aperture)
                self.assertEqual(aperture["stop_opening_diameter_mm"]["basis"], "DERIVED")
                self.assertEqual(aperture["f_number"]["system_aperture"], True)

                swept = record["field"]["traced_chief_rays"]
                self.assertTrue(swept)
                self.assertEqual(record["spectrum"]["continuous_coverage_nm"]["state"], "UNCONFIRMED")
                self.assertEqual(record["spectrum"]["sampling_wavelengths_air_nm"], [587.56])
                self.assertGreater(record["spectrum"]["sampling_wavelengths_nm"][0], 587.56)
                self.assertEqual(record["field"]["verification"]["state"], "TRACED")
                self.assertEqual(design["aperture_validity"]["satisfies_stop_dependent_constraints"], False)
                codes = {entry["code"] for entry in record["approximations"]}
                self.assertIn("ND_VD_DISPERSION_MODEL", codes)
                self.assertIn("CLEAR_APERTURES_DERIVED", codes)

    def test_batch_covers_both_telephoto_classes(self):
        focal = sorted(record["first_order"]["effective_focal_length_mm"]["value"]
                       for record in self.records.values())
        self.assertLess(min(focal), 6.5)
        self.assertGreater(max(focal), 8.5)


if __name__ == "__main__":
    unittest.main()
