"""Reconcile the declared pupil and angular fields with the data for the same revision."""

import json
import unittest

from corpus_samples import read_json, record_dir


class SampledEntranceFields(unittest.TestCase):
    def test_refracting_camera_and_telescope(self):
        for record_id in ("lens-ca37db93b426", "lens-6021a10bb155"):
            with self.subTest(record_id=record_id):
                directory = record_dir(record_id)
                record = read_json(directory / "record.json")
                project = read_json(directory / "project.json")
                self.assertNotIn("_ND1P5_VD40P0", json.dumps(project))
                self.assertEqual(record["materials"]["model_glasses"], [])
                pupil = project["system_aperture"]
                primary = record["spectrum"]["primary_wavelength_nm"]
                self.assertEqual(pupil["primary_wavelength_nm"], primary)
                self.assertEqual(pupil["kind"], "ENTRANCE_PUPIL_DIAMETER")
                aperture = record["aperture"]
                self.assertEqual(pupil["value"], aperture["entrance_pupil_diameter_mm"]["value"])
                efl = record["first_order"]["effective_focal_length_mm"]
                self.assertEqual(efl["conditions"]["wavelength_nm"], primary)
                if "entrance_pupil_f_number" in aperture:
                    f_number = aperture["entrance_pupil_f_number"]
                    self.assertEqual(f_number["conditions"]["wavelength_nm"], primary)
                    self.assertAlmostEqual(f_number["value"], abs(efl["value"]) / pupil["value"])

                field = record["field"]
                check = field["verification"]
                self.assertEqual(check["project_revision"], record["record_revision"])
                waves = sorted(c["source_model"]["wavelength_nm"] for c in project["components"]
                               if "source_model" in c)
                self.assertEqual(check["wavelength_nm"], waves)
                verified = []
                for row in check["fields"]:
                    for key in ("arrivals", "center_height_mm", "sample_rms_radius_mm"):
                        self.assertEqual(len(row[key]), len(waves))
                    if min(row["arrivals"]) < 5 or None in row["center_height_mm"]:
                        break
                    verified.append(row["field_deg"])
                if len(verified) > 1:
                    self.assertEqual(field["basis"], "PROJECT_DERIVED")
                    self.assertEqual(field["field_points_deg"], verified)
                    self.assertEqual(field["half_field_deg"], verified[-1])
                    self.assertEqual(field["full_field_deg"], 2 * verified[-1])
                else:
                    self.assertEqual(field["basis"], "SOURCE_STATED")
