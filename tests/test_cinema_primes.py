"""Keep the cinema format facet separate from the sampled geometric coverage."""

import math
import unittest

from corpus_samples import corpus_records


class CinemaPrimes(unittest.TestCase):
    def test_format_and_coverage_on_the_same_configuration(self):
        for record_id, format_name, diagonal in (
            ("lens-99117f41dc82", "super_35", 31.14),
            ("lens-17165b830ca4", "full_frame", 46.3),
        ):
            with self.subTest(record=record_id):
                record = corpus_records()[record_id]
                view, = record.views
                tags = record.record_facets + record.config_facets[view.configuration_key]
                facets = {(tag.facet, tag.value) for tag in tags}
                self.assertIn(("application", "cinematography"), facets)
                self.assertIn(("image_format", format_name), facets)
                facts = view.view
                circle = facts["image_format"]["image_circle_diameter_mm"]
                self.assertEqual(circle["eligible_for"], "DISCOVERY_ONLY")
                self.assertGreaterEqual(circle["value"], diagonal)
                primary = facts["aperture"]["entrance_pupil_f_number"]["conditions"]["wavelength_nm"]
                self.assertEqual(circle["conditions"]["wavelength_nm"], primary)
                trace = record.record["field"]["verification"]
                self.assertEqual(trace["project_revision"], record.revision)
                self.assertEqual(trace["state"], "MATCHED")
                edge = trace["fields"][-1]
                self.assertEqual(edge["field_deg"], facts["field"]["half_field_deg"])
                efl = facts["first_order"]["effective_focal_length_mm"]["value"]
                reference = efl * math.tan(math.radians(edge["field_deg"]))
                self.assertAlmostEqual(edge["paraxial_image_height_mm"], reference)
                rays = {r["wavelength_nm"]: r for r in edge["chief_rays"]}
                self.assertEqual(set(rays), set(facts["spectrum"]["sampling_wavelengths_nm"]))
                for ray in rays.values():
                    self.assertEqual(ray["outcome"], "TRANSMITTED")
                    self.assertGreaterEqual(2 * ray["image_height_mm"], diagonal)
                self.assertAlmostEqual(circle["value"], 2 * rays[primary]["image_height_mm"])
