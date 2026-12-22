"""Check the image-circle estimate for full-frame reference designs."""

import math
import unittest

from os_optics_lens.canonical import record_hash, sha256_lf
from corpus_samples import ROOT, corpus_records, sample_ids, samples

SAMPLES = (30, 31)
# The air F, d and C lines the glasses' nd and vd are defined at, and their vacuum wavelengths by the
# engine's air model at the default 20 C and 101325 Pa (issue #154).
AIR_LINES = [486.1327, 587.5618, 656.2725]
VACUUM_LINES = [486.266176, 587.721865, 656.450687]


# Configuration focal lengths differing from the nominal system label.
CONFIGURATION_FOCAL_LENGTH_MM = {
    "lens-0266d1360a97": 183.59,
    "lens-036a3b079ba9": 587.8,
    "lens-05f756a8fd1c": 71.5,
    "lens-0b7386b81511": 35.0,
    "lens-0f86cfda2da2": 28.6,
    "lens-10bfa35aa5f0": 132.3,
    "lens-1d1b0782d987": 51.6,
    "lens-240b58a35283": 71.4,
    "lens-2449810c8b3d": 28.8,
    "lens-2b84ad2b14d4": 36.0,
    "lens-2e4e1d1cfd18": 35.79,
    "lens-2f1de46ef7a9": 28.000000000000004,
    "lens-2fb3290d0487": 71.4,
    "lens-2fe6cadb8dd6": 100.0,
    "lens-322b45d9f4dd": 51.6,
    "lens-39259fbb3376": 76.5,
    "lens-39f5b691d95d": 51.6,
    "lens-3a1fd10d5e4d": 51.29,
    "lens-3ac60732ec08": 102.15,
    "lens-465b5912d064": 26.78,
    "lens-4893fac38a5f": 28.61,
    "lens-4e48b5202bf4": 392.0,
    "lens-4fd9f3c195c6": 28.9,
    "lens-53b95d848c07": 489.78,
    "lens-598dc9552236": 36.0,
    "lens-5ac989881742": 490.0,
    "lens-5b68c9be55b5": 71.4,
    "lens-5c69888b2872": 25.5,
    "lens-5ffec3b53e88": 780.0,
    "lens-634a76ea188e": 28.8,
    "lens-63c2b0be9d44": 392.0,
    "lens-671231c349e1": 104.0,
    "lens-671bc7e5ae9f": 392.0,
    "lens-6af0bd0cce6c": 85.02,
    "lens-6fb4cd4e774e": 58.0,
    "lens-7cc50821dde7": 392.0,
    "lens-7e9c549f5f93": 81.55,
    "lens-808261ccab69": 102.86,
    "lens-80a580aa0363": 28.6,
    "lens-86aa37e74635": 51.6,
    "lens-8caaf0fd2579": 81.98,
    "lens-8ed00acaeddb": 72.1,
    "lens-96a48936e441": 28.9,
    "lens-989ae04e7d13": 123.6,
    "lens-98c5c76c3430": 41.2,
    "lens-9f2ea2cd5bc9": 51.6,
    "lens-a133ef05e069": 51.6,
    "lens-ab3911ff1f90": 204.0,
    "lens-ae1ab42d8ec3": 36.0,
    "lens-ae741e6a3488": 71.5,
    "lens-aed24dcdefca": 84.81,
    "lens-b03438b7b9df": 46.0,
    "lens-ba4c3c787b44": 51.6,
    "lens-baeba378b882": 50.0,
    "lens-c1855d926d82": 36.0,
    "lens-cbf86352e2af": 28.6,
    "lens-d405f606adfc": 51.6,
    "lens-d4d873a02ac3": 59.62,
    "lens-d51274eee7ff": 81.59,
    "lens-e125db996c53": 71.4,
    "lens-eb55568b8b09": 28.62,
    "lens-f14d70617761": 257.22,
    "lens-f6574c95f350": 58.02,
    "lens-fd931279eccc": 28.6,
    "lens-fe4a8c8dea8c": 35.33,
}


class FullFrameImageDiameter(unittest.TestCase):
    def test_record_hash_recomputes(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                self.assertEqual(body["record_hash"], record_hash(body))

    def test_project_is_unique_and_matches_the_record(self):
        projects = {}
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                project = folder / "project.json"
                self.assertTrue(project.exists())
                digest = sha256_lf(project.read_bytes())
                self.assertEqual(body["native_project"]["sha256"], digest)
                self.assertEqual(body["native_project"]["path"],
                                 project.relative_to(ROOT).as_posix())
                self.assertNotIn(digest, projects, f"duplicate Project of {projects.get(digest)}")
                projects[digest] = folder.name

    def test_validation_states_are_accepted(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                validation = body["validation"]
                self.assertEqual(validation["project_check"], "ACCEPTED")
                self.assertEqual(validation["optical_solids"], "VALID")
                self.assertEqual(validation["paraxial"], "MATCHED")

    def test_facts_are_stated_at_the_vacuum_lines(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                spectrum = body["spectrum"]
                self.assertEqual(spectrum["sampling_wavelengths_nm"], VACUUM_LINES)
                self.assertEqual(spectrum["sampling_wavelengths_air_nm"], AIR_LINES)
                primary = spectrum["primary_wavelength_nm"]
                self.assertEqual(primary, VACUUM_LINES[1])
                self.assertEqual([spectrum["sampling_span_nm"]["min_nm"], spectrum["sampling_span_nm"]["max_nm"]],
                                 [VACUUM_LINES[0], VACUUM_LINES[-1]])
                first_order = body["first_order"]
                self.assertEqual(first_order["back_focal_length_mm"]["conditions"]["wavelength_nm"], primary)
                self.assertEqual(first_order["engine_check"]["wavelength_nm"], primary)
                self.assertIn(f"{primary} nm (vacuum)", first_order["effective_focal_length_mm"]["conditions"])
                self.assertEqual(body["aperture"]["entrance_pupil_f_number"]["conditions"]["wavelength_nm"], primary)
                verification = body["field"]["verification"]
                self.assertEqual(verification["wavelength_nm"], VACUUM_LINES)
                self.assertEqual(verification["wavelength_medium"], "vacuum")
                self.assertGreater(body["record_revision"], 1)

    def test_paraxial_focal_length_matches_the_nominal_design(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                nominal = CONFIGURATION_FOCAL_LENGTH_MM.get(folder.name, body["design"]["nominal_focal_length_mm"])
                actual = body["first_order"]["engine_check"]["effective_focal_length_mm"]
                relative = 0.0005 if folder.name == "lens-2f1de46ef7a9" else 0.005
                self.assertAlmostEqual(actual, nominal, delta=0.00001 + relative * abs(nominal))

    def test_recorded_efl_and_image_circle_estimate_are_consistent(self):
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                first_order = body["first_order"]
                efl = first_order["effective_focal_length_mm"]["value"]
                self.assertEqual(efl, first_order["engine_check"]["effective_focal_length_mm"])
                estimate = body["image_format"]["image_circle_diameter_mm"]
                self.assertEqual(estimate["basis"], "ESTIMATED")
                self.assertEqual(estimate["eligible_for"], "DISCOVERY_ONLY")
                self.assertAlmostEqual(estimate["value"], self._image_circle(body), delta=1e-3)

    def test_image_circle_estimates_stay_out_of_project_facts(self):
        indexed = corpus_records()
        for rid in sample_ids(*SAMPLES):
            record = indexed[rid]
            with self.subTest(record=record.record_id):
                for view in record.views:
                    image_format = view.view["image_format"]
                    self.assertEqual(image_format["format_facets"], ["full_frame"])
                    for member in ("image_circle_diameter_mm", "width_mm", "height_mm",
                                   "fx_diagonal_mm", "fx_diagonal_coverage_ratio"):
                        self.assertNotIn(member, image_format)

    @staticmethod
    def _image_circle(body):
        efl = abs(body["first_order"]["effective_focal_length_mm"]["value"])
        half = body["field"]["half_field_deg"]
        if body["field"]["projection"] == "EQUIDISTANT":
            return 2.0 * efl * math.radians(half)
        return 2.0 * efl * math.tan(math.radians(half))

    def test_every_basis_is_in_the_vocabulary(self):
        vocabulary = {"SOURCE_STATED", "DERIVED", "ENGINE_COMPUTED"}
        for folder, body in samples(*SAMPLES):
            with self.subTest(record=folder.name):
                self.assertIn(body["first_order"]["effective_focal_length_mm"]["basis"],
                              vocabulary)
                self.assertIn(body["first_order"]["back_focal_length_mm"]["basis"], vocabulary)
                for glass in body["materials"]["model_glasses"]:
                    self.assertTrue(glass["basis"].startswith("SOURCE_STATED"))
                for approximation in body["approximations"]:
                    self.assertTrue(approximation["code"])
                    self.assertTrue(approximation["description"])


if __name__ == "__main__":
    unittest.main()
