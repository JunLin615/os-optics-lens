"""Air line conversion and native source selection in dry objectives and observation optics."""
import importlib.util
import unittest
from decimal import Decimal

from corpus_samples import read_json, samples


class AirSamples(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("os_optics"), "requires the native air model")
    def test_air_conversion_and_primary_only_launch(self):
        from os_optics.prescription.ir import air_to_vacuum_nm, rounded_vacuum_nm

        for folder, record in samples(2, 38):
            with self.subTest(record=folder.name):
                spectrum = record["spectrum"]
                vacuum = [
                    float(rounded_vacuum_nm(air_to_vacuum_nm(Decimal(str(air)), Decimal(20), Decimal(101325))))
                    for air in spectrum["sampling_wavelengths_air_nm"]
                ]
                self.assertEqual(spectrum["sampling_wavelengths_nm"], vacuum)
                primary = spectrum["primary_wavelength_nm"]
                self.assertIn(primary, vacuum)
                if len(vacuum) > 1:
                    self.assertEqual(spectrum["engine_evaluation_nm"], [primary])
                project = read_json(folder / "project.json")
                sources = [c["source_model"] for c in project["components"] if "source_model" in c]
                self.assertEqual([s["wavelength_nm"] for s in sources], [primary])
                self.assertEqual(record["first_order"]["engine_check"]["wavelength_nm"], primary)
                for fact in record["aperture"].values():
                    conditions = fact.get("conditions", {})
                    if "wavelength_nm" in conditions:
                        self.assertEqual(conditions["wavelength_nm"], primary)

    def test_dry_objective_trace_matches_the_current_source(self):
        for folder, record in samples(2):
            with self.subTest(record=folder.name):
                trace = read_json(folder / "evidence.json")["sections"]["point_pupil"]
                self.assertEqual(trace["project_sha256"], record["native_project"]["sha256"])
                sample, = trace["samples"]
                scan, = sample["axial_scan"]
                arrival, = sample["arrivals"]
                primary = record["spectrum"]["primary_wavelength_nm"]
                self.assertEqual(scan["wavelength_nm"], primary)
                self.assertEqual(arrival["wavelength_nm"], primary)
                na = record["aperture"]["object_numerical_aperture"]
                self.assertEqual(scan["sampled_numerical_aperture"], na["value"])
                self.assertEqual(sample["point_pupil_sine"], na["conditions"]["point_pupil_sine"])
