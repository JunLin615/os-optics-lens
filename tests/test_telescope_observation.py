"""Verify the spectra, aperture, geometry, family membership and native evaluation of observation optics."""

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from corpus_samples import record_dir, samples

ROOT = Path(__file__).resolve().parents[1]
RECORDS = {folder.name: record for folder, record in samples(38)}

BASES = {"SOURCE_STATED", "DERIVED", "ENGINE_COMPUTED", "PROJECT_DERIVED"}
OUTCOMES = {"ACCEPTED", "DEFERRED", "CONVERSION_FAILED"}
PARAXIAL_STATES = {"MATCHED", "DIFFERS", "NOT_CHECKED"}
APERTURE_STATES = {"STOP_BLOCKING", "STOP_NOT_BLOCKING", "NO_STOP"}
SEVERITIES = {"ERROR", "WARNING", "INFO"}
BAND_FACETS = {
    "extreme_ultraviolet": (0.1, 10.0),
    "ultraviolet": (10.0, 380.0),
    "visible": (380.0, 780.0),
    "near_infrared": (780.0, 3000.0),
    "mid_wave_infrared": (3000.0, 8000.0),
    "long_wave_infrared": (8000.0, 15000.0),
}
# the seed batch's comparison rule, restated here so a record cannot widen it silently
ATOL_MM = 0.005
RTOL = 0.003


def sha256(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def record_hash(body):
    payload = {k: v for k, v in body.items() if k not in ("record_hash", "record_hash_method")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def engine_binary():
    candidate = os.environ.get("OS_OPTICS_BIN")
    if candidate and Path(candidate).is_file():
        return candidate
    # The command of this Python environment first: PATH may hold another version of the engine.
    found = shutil.which("os-optics", path=str(Path(sys.executable).parent)) or shutil.which("os-optics")
    if found:
        return found
    for path in ("/opt/venv-os/bin/os-optics",):
        if Path(path).is_file():
            return path
    return None


ENGINE = engine_binary()


def run_engine(*args):
    result = subprocess.run([ENGINE, *args], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


class RecordIntegrityTest(unittest.TestCase):
    def test_record_hash_recomputes(self):
        for name, record in RECORDS.items():
            self.assertEqual(record["record_hash"], record_hash(record), name)

    def test_committed_files_match_their_recorded_hashes(self):
        for name, record in RECORDS.items():
            project = ROOT / record["native_project"]["path"]
            self.assertEqual(project, record_dir(name) / "project.json")
            self.assertEqual(sha256(project), record["native_project"]["sha256"], name)
            evidence = ROOT / record["evidence_extract"]["path"]
            self.assertEqual(sha256(evidence), record["evidence_extract"]["sha256"], name)

    def test_native_project_identity(self):
        for name, record in RECORDS.items():
            self.assertEqual(record["schema"], "opensci.lens.record")
            self.assertEqual(record["record_id"], name)
            self.assertIsInstance(record["record_revision"], int)
            self.assertTrue(record["title"])
            # 0.14.0 checked the collection at intake; a later Project revision names the release that checked it.
            checked_by = record["native_project"]["engine_version"]
            self.assertRegex(checked_by, r"^\d+\.\d+\.\d+$", name)
            self.assertGreaterEqual(tuple(map(int, checked_by.split("."))), (0, 14, 0), name)
            self.assertEqual(record["native_project"]["opening_outcome"], "ACCEPTED")

    def test_every_value_states_a_basis_from_the_vocabulary(self):
        for name, record in RECORDS.items():
            for quantity, fact in record["first_order"].items():
                if quantity == "engine_check":
                    continue
                self.assertIn(fact["basis"], BASES, f"{name}: first_order.{quantity}")
            for field_name, fact in record["aperture"].items():
                self.assertIn(fact["basis"], BASES, f"{name}: aperture.{field_name}")
            self.assertIn(record["field"]["basis"], BASES, name)
            for entry in record["approximations"]:
                self.assertTrue(entry["code"], name)
                self.assertTrue(entry["statement"], name)


class SpectrumTest(unittest.TestCase):
    def test_samples_span_and_primary_agree(self):
        for name, record in RECORDS.items():
            spectrum = record["spectrum"]
            samples = spectrum["sampling_wavelengths_nm"]
            self.assertTrue(samples, name)
            self.assertIn(spectrum["primary_wavelength_nm"], samples, name)
            self.assertEqual(len(spectrum["incident_weights"]), len(samples), name)
            span = spectrum["sampling_span_nm"]
            self.assertAlmostEqual(span["min_nm"], min(samples), places=6, msg=name)
            self.assertAlmostEqual(span["max_nm"], max(samples), places=6, msg=name)
            self.assertEqual(span["eligible_for"], "DISCOVERY_ONLY", name)
            expected = "SINGLE_WAVELENGTH_BAND" if len(samples) == 1 else "SPAN_OF_STATED_SAMPLING_WAVELENGTHS"
            self.assertEqual(span["basis"], expected, name)

    def test_air_values_are_kept_beside_the_vacuum_values(self):
        for name, record in RECORDS.items():
            air = record["spectrum"]["sampling_wavelengths_air_nm"]
            vacuum = record["spectrum"]["sampling_wavelengths_nm"]
            self.assertEqual(len(air), len(vacuum), name)
            for a, v in zip(air, vacuum):
                # air to vacuum is a small redshift, never a large one
                self.assertGreater(v, a, name)
                self.assertLess(v - a, 1.0, name)

    def test_coverage_is_never_claimed_from_sampling(self):
        for name, record in RECORDS.items():
            coverage = record["spectrum"]["continuous_coverage_nm"]
            self.assertEqual(coverage["state"], "UNCONFIRMED", name)
            self.assertIsNone(coverage["min_nm"], name)
            self.assertIsNone(coverage["max_nm"], name)

    def test_band_facet_contains_the_sampling_span(self):
        for name, record in RECORDS.items():
            spectrum = record["spectrum"]
            span = spectrum["sampling_span_nm"]
            facets = spectrum["band_facets"]
            self.assertTrue(facets, name)
            for facet in facets:
                low, high = BAND_FACETS[facet]
                self.assertGreaterEqual(span["min_nm"], low, f"{name}: {facet}")
                self.assertLessEqual(span["max_nm"], high, f"{name}: {facet}")


class FieldAndApertureTest(unittest.TestCase):
    def test_field_is_angular_and_the_full_field_is_twice_the_half_field(self):
        for name, record in RECORDS.items():
            field = record["field"]
            self.assertEqual(field["kind"], "ANGULAR", name)
            self.assertAlmostEqual(field["full_field_deg"], 2 * field["half_field_deg"], places=9, msg=name)
            for point in field.get("field_points_deg") or []:
                self.assertLessEqual(abs(point), field["half_field_deg"] + 1e-9, name)
            self.assertGreater(field["half_field_deg"], 0.0, name)

    def test_exactly_one_system_aperture(self):
        for name, record in RECORDS.items():
            marked = [k for k, v in record["aperture"].items() if v.get("system_aperture")]
            self.assertEqual(len(marked), 1, f"{name}: {marked}")

    def test_aperture_validity_is_consistent_with_the_project(self):
        for name, record in RECORDS.items():
            validity = record["design"]["aperture_validity"]
            self.assertIn(validity["state"], APERTURE_STATES, name)
            project = json.loads((ROOT / record["native_project"]["path"]).read_text(encoding="utf-8"))
            plates = [m for m in project["optical_models"]
                      if m["model"].get("model_kind") == "APERTURE_STOP"]
            if validity["state"] == "STOP_BLOCKING":
                self.assertTrue(plates, name)
                for plate in plates:
                    self.assertGreater(float(plate["model"]["edge_radius_mm"]),
                                       float(plate["model"]["opening_radius_mm"]), name)
                self.assertTrue(validity["stop_blocks_light"], name)
            else:
                self.assertFalse(validity["stop_blocks_light"], name)
            # no record in this batch claims a stop-dependent match
            self.assertFalse(validity["satisfies_stop_dependent_constraints"], name)


class ValidationTest(unittest.TestCase):
    def test_native_first_order_matches_the_design(self):
        # Nominal effective focal and back focal lengths in mm, in the design configuration.
        expected = {
            "lens-05004c16e7b0": (None, 47.3562),
            "lens-1876620c3706": (25.4, 6.733),
            "lens-21cd1e71eb33": (None, 32.685),
            "lens-23948afff1ba": (25.4, -7.18),
            "lens-2db290b07ed3": (25.4, 18.81),
            "lens-3969e2cc9571": (25.4, 7.61),
            "lens-4a4a8d04205e": (25.79, None),
            "lens-51e8207c50a0": (None, 1126.49508),
            "lens-9158e4f26476": (25.4, 24.58),
            "lens-949886a438c4": (25.4, 7.062),
            "lens-aa05d8c2909b": (25.4, 5.251),
            "lens-b5ea1b328a0a": (25.4, 9.973),
            "lens-b64405b34c75": (None, 75.132),
            "lens-de8ac3ac2a55": (25.4, 12.58),
        }
        self.assertEqual(set(RECORDS), set(expected))
        for name, (focal, back_focus) in expected.items():
            check = RECORDS[name]["first_order"]["engine_check"]
            for target, key in ((focal, "effective_focal_length_mm"), (back_focus, "back_focal_length_mm")):
                if target is not None:
                    scale = focal if key == "effective_focal_length_mm" else check["effective_focal_length_mm"]
                    self.assertAlmostEqual(check[key], target, delta=ATOL_MM + RTOL * abs(scale), msg=name)

    def test_the_four_outcomes_use_the_documented_vocabulary(self):
        for name, record in RECORDS.items():
            validation = record["validation"]
            self.assertEqual(validation["project_check"], "ACCEPTED", name)
            self.assertEqual(validation["optical_solids"], "VALID", name)
            self.assertIn(validation["paraxial"], PARAXIAL_STATES, name)
            for finding in validation["solids_findings"]:
                self.assertIn(finding["severity"], SEVERITIES, name)
                self.assertTrue(finding["code"], name)
                self.assertTrue(finding["message"], name)

    def test_no_error_finding_survives_an_accepted_record(self):
        for name, record in RECORDS.items():
            errors = [f for f in record["validation"]["solids_findings"] if f["severity"] == "ERROR"]
            self.assertEqual(errors, [], name)

    def test_engine_check_repeats_the_first_order_values(self):
        for name, record in RECORDS.items():
            check = record["first_order"]["engine_check"]
            self.assertRegex(check["engine_version"], r"^\d+\.\d+\.\d+$", name)
            self.assertEqual(check["wavelength_nm"], record["spectrum"]["primary_wavelength_nm"], name)
            self.assertAlmostEqual(check["effective_focal_length_mm"],
                                   record["first_order"]["effective_focal_length_mm"]["engine_value_mm"],
                                   places=9, msg=name)
            self.assertAlmostEqual(check["back_focal_length_mm"],
                                   record["first_order"]["back_focal_length_mm"]["value"], places=9, msg=name)


class ProjectGeometryTest(unittest.TestCase):
    """The Project has to look like a lens, not like a beam tube."""

    @staticmethod
    def sag(radius, height):
        if radius is None:
            return 0.0
        radius = float(radius)
        if abs(radius) <= abs(height):
            raise AssertionError(f"the outline {height} mm lies outside a sphere of radius {radius} mm")
        return radius - math.copysign(1.0, radius) * math.sqrt(radius * radius - height * height)

    def test_each_element_has_one_clear_diameter(self):
        for name, record in RECORDS.items():
            project = json.loads((ROOT / record["native_project"]["path"]).read_text(encoding="utf-8"))
            for model in project["optical_models"]:
                body = model["model"]
                if body.get("model_kind") != "SURFACE_SEQUENCE":
                    continue
                clears = {round(float(s["clear_radius_mm"]), 9) for s in body["surfaces"]}
                self.assertEqual(len(clears), 1, f"{name}: {model['model_id']} has clear radii {clears}")
                self.assertAlmostEqual(float(body["edge_radius_mm"]), clears.pop(), places=9, msg=name)

    def test_every_glass_gap_has_positive_edge_thickness(self):
        for name, record in RECORDS.items():
            project = json.loads((ROOT / record["native_project"]["path"]).read_text(encoding="utf-8"))
            for model in project["optical_models"]:
                body = model["model"]
                if body.get("model_kind") != "SURFACE_SEQUENCE":
                    continue
                surfaces = body["surfaces"]
                for front, back in zip(surfaces, surfaces[1:]):
                    centre = float(back["vertex_z_mm"]) - float(front["vertex_z_mm"])
                    height = float(body["edge_radius_mm"])
                    edge = centre + self.sag(back.get("radius_mm"), height) - self.sag(front.get("radius_mm"), height)
                    self.assertGreater(centre, 0.0, f"{name}: {model['model_id']} {front['surface_id']}")
                    self.assertGreater(edge, 0.0,
                                       f"{name}: {model['model_id']} {front['surface_id']}->{back['surface_id']}")

    def test_every_element_is_inside_the_compound_envelope(self):
        for name, record in RECORDS.items():
            project = json.loads((ROOT / record["native_project"]["path"]).read_text(encoding="utf-8"))
            envelope = next(m["model"]["envelope"] for m in project["optical_models"]
                            if m["model"].get("model_kind") == "COMPOUND")
            self.assertGreater(float(envelope["diameter_mm"]), 0.0, name)
            for model in project["optical_models"]:
                body = model["model"]
                if body.get("model_kind") == "SURFACE_SEQUENCE":
                    self.assertLessEqual(2 * float(body["edge_radius_mm"]),
                                         float(envelope["diameter_mm"]) + 1e-6, name)
                elif body.get("model_kind") == "APERTURE_STOP":
                    self.assertLessEqual(2 * float(body["edge_radius_mm"]),
                                         float(envelope["diameter_mm"]) + 1e-6, name)


class FamilyTest(unittest.TestCase):
    def test_the_eyepieces_share_one_scale_and_one_pupil(self):
        eyepieces = ('lens-23948afff1ba', 'lens-1876620c3706', 'lens-aa05d8c2909b', 'lens-de8ac3ac2a55', 'lens-2db290b07ed3', 'lens-9158e4f26476', 'lens-949886a438c4', 'lens-b5ea1b328a0a', 'lens-3969e2cc9571')
        fields = []
        for name in eyepieces:
            record = RECORDS[name]
            self.assertEqual(record["first_order"]["nominal_effective_focal_length_mm"]["value"], 25.4, name)
            self.assertEqual(record["aperture"]["entrance_pupil_diameter_mm"]["value"], 5.0, name)
            self.assertEqual(record["design"]["design_type"], "eyepiece", name)
            fields.append(record["field"]["full_field_deg"])
        self.assertEqual(fields, sorted(fields), "the family is ordered by field")

    def test_family_ids_group_without_merging(self):
        by_family = {}
        for name, record in RECORDS.items():
            by_family.setdefault(record["design"]["design_family_id"], []).append(name)
        for family, members in by_family.items():
            self.assertTrue(family, members)
            for member in members:
                self.assertEqual(RECORDS[member]["record_id"], member)


@unittest.skipUnless(ENGINE, "no os-optics executable: set OS_OPTICS_BIN to verify the optics")
class EngineTest(unittest.TestCase):
    def test_the_engine_accepts_every_project(self):
        for name, record in RECORDS.items():
            project = str(ROOT / record["native_project"]["path"])
            self.assertEqual(run_engine("project", "check", project)["status"], "ACCEPTED", name)
            solids = run_engine("project", "solids", project)
            self.assertEqual(solids["status"], "VALID", name)
            self.assertEqual([i for i in solids["issues"] if i["severity"] == "ERROR"], [], name)

    def test_the_engine_reproduces_the_recorded_first_order_values(self):
        for name, record in RECORDS.items():
            check = record["first_order"]["engine_check"]
            paraxial = run_engine("project", "paraxial", str(ROOT / record["native_project"]["path"]),
                                  "--components", record["native_project"]["instance_id"],
                                  "--wavelength-nm", repr(check["wavelength_nm"]))
            system = paraxial["system"]
            self.assertAlmostEqual(system["efl_mm"], check["effective_focal_length_mm"], places=6, msg=name)
            self.assertAlmostEqual(system["bfl_mm"], check["back_focal_length_mm"], places=6, msg=name)

    def test_the_recorded_solids_findings_are_the_engine_s(self):
        for name, record in RECORDS.items():
            solids = run_engine("project", "solids", str(ROOT / record["native_project"]["path"]))
            recorded = [(f["code"], f["severity"]) for f in record["validation"]["solids_findings"]]
            reported = [(i["code"], i["severity"]) for i in solids["issues"]]
            self.assertEqual(sorted(recorded), sorted(reported), name)


if __name__ == "__main__":
    unittest.main()
