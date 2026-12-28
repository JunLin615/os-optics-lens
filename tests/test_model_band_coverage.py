"""Optical regression samples keep their source lines, and the engine checks include out-of-band controls.

The intake check (`scripts/check_intake.py`, `SOURCE_OUTSIDE_MODEL_BAND`) checks each changed Project's sources
against its model bands, and (`SOURCE_AIR_LINE`) that no source emits an air F, d or C value.
"""

import collections
from corpus_samples import record_dir, sample_ids
import importlib.util
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RECORDS = REPO / "records"

VACUUM_LINE_SAMPLES = (4, 5, 6, 7, 8, 9, 10)
# The full-frame catalog-glass batches, converted from the air lines in their second revision (issue #154).
CATALOG_GLASS_VACUUM_LINE_SAMPLES = (30, 31)
ROUNDED_BAND_SAMPLE = 39
# The air F, d and C lines converted to vacuum by the engine's air model at 20 C and 101325 Pa (issue #154).
VACUUM_LINES = [Decimal("486.266176"), Decimal("587.721865"), Decimal("656.450687")]
# The air F line used as a negative control.
AIR_F = Decimal("486.1327")


def manifest_keys(*numbers):
    return frozenset(f"{rid[5:7]}/{rid}" for rid in sample_ids(*numbers))


CONVERTED = manifest_keys(*VACUUM_LINE_SAMPLES)
CATALOG_GLASS_CONVERTED = manifest_keys(*CATALOG_GLASS_VACUUM_LINE_SAMPLES)
ROUNDED_BAND_RECORD = "c4/lens-c4e10931420a"
VACUUM_LINE_RECORD = "1b/lens-1b05cf46221b"
IMAGING_REQUEST = {"launch_grid": 32, "convergence": False}
OUT_OF_BAND = "MODEL_WAVELENGTH_OUTSIDE_BAND"


def engine_decimal(value):
    """A wavelength as the engine compares it: the decimal of the float's shortest repr."""
    return Decimal(repr(float(value)))


def source_wavelengths(project):
    """(instance_id, wavelength) for every line every source of the Project emits."""
    found = []
    for component in project.get("components", []):
        model = component.get("source_model") or {}
        if model.get("wavelength_nm") is not None:
            found.append((component["instance_id"], engine_decimal(model["wavelength_nm"])))
        for line in model.get("spectral_lines") or []:
            found.append((component["instance_id"], engine_decimal(line["wavelength_nm"])))
    return found


class Samples(unittest.TestCase):
    def test_converted_catalog_and_configured_lines(self):
        for key in (ROUNDED_BAND_RECORD, "24/lens-2405343a9036"):
            with self.subTest(record=key):
                record = json.loads((RECORDS / key / "record.json").read_bytes())
                spectrum = record["spectrum"]
                self.assertEqual(spectrum["sampling_wavelengths_air_nm"], [486.1327, 587.5618, 656.2725])
                self.assertEqual(list(map(engine_decimal, spectrum["sampling_wavelengths_nm"])), VACUUM_LINES)
                project = json.loads((RECORDS / key / "project.json").read_bytes())
                self.assertEqual(sorted({line for _, line in source_wavelengths(project)}), VACUUM_LINES)
                for view in record.get("configurations", [record]):
                    efl = view["first_order"]["effective_focal_length_mm"]
                    conditions = efl["conditions"]
                    if isinstance(conditions, dict):
                        self.assertEqual(engine_decimal(conditions["wavelength_nm"]), VACUUM_LINES[1])
                    else:
                        self.assertIn(str(VACUUM_LINES[1]), conditions)

    def test_manifest_counts_and_membership(self):
        seen = set()
        for path in sorted((REPO / "maintenance" / "manifests").glob("*.json")):
            with self.subTest(manifest=path.name):
                manifest = json.loads(path.read_bytes())
                accepted = manifest["accepted_record_ids"]
                counts = manifest["counts"]
                self.assertEqual(counts["accepted"], len(accepted))
                self.assertEqual(counts["inputs"], sum(counts[key] for key in ("accepted", "deferred", "conversion_failed")))
                self.assertEqual(len(set(accepted)), len(accepted))
                self.assertFalse(seen.intersection(accepted))
                for record_id in accepted:
                    self.assertTrue((record_dir(record_id) / "record.json").is_file(), record_id)
                seen.update(accepted)

    def test_regression_samples_are_complete(self):
        self.assertEqual([len(sample_ids(number)) for number in VACUUM_LINE_SAMPLES],
                         [83, 14, 24, 36, 22, 16, 13])
        self.assertEqual(len(CONVERTED), 208)
        self.assertEqual([len(sample_ids(number)) for number in CATALOG_GLASS_VACUUM_LINE_SAMPLES], [1, 101])
        self.assertTrue(manifest_keys(ROUNDED_BAND_SAMPLE))

    def test_sources_are_the_vacuum_f_d_c_lines(self):
        """Every converted Project emits exactly the vacuum F, d and C lines (issue #154)."""
        found = {}
        for key in sorted(CONVERTED | CATALOG_GLASS_CONVERTED):
            project = json.loads((RECORDS / key / "project.json").read_text(encoding="utf-8"))
            found[key] = sorted({wavelength for _, wavelength in source_wavelengths(project)})
        self.assertEqual({key: lines for key, lines in found.items() if lines != VACUUM_LINES}, {})


ENGINE = importlib.util.find_spec("os_optics") is not None


@unittest.skipUnless(ENGINE, "the imaging regression requires os-optics")
class EngineImaging(unittest.TestCase):
    """`os-optics` imaging on committed Projects: in-band F/d/C are in model scope; out-of-band light is not."""

    @staticmethod
    def evaluate(project):
        from os_optics.local import load_project, run_optical_project
        from os_optics.local.json_api import check_project
        from os_optics.results import load_run

        checked = check_project(json.dumps(project).encode("utf-8"))
        if not checked["ok"]:
            raise AssertionError(f"project check refused the Project: {checked.get('error')}")
        with tempfile.TemporaryDirectory() as scratch:
            run = run_optical_project(load_project(checked["project"]), output_dir=f"{scratch}/run")
            doc = load_run(f"{scratch}/run").imaging("image_plane", dict(IMAGING_REQUEST))
        doc = doc.model_dump(mode="json") if hasattr(doc, "model_dump") else doc
        states = collections.defaultdict(collections.Counter)
        for quantity in doc["quantities"]:
            states[engine_decimal(quantity["scope"]["wavelength_nm"])][(quantity["state"], quantity["reason"])] += 1
        scope = [issue.as_dict() for issue in run.model_scope_issues or ()]
        return run.status, scope, states

    @staticmethod
    def load(record):
        return json.loads((RECORDS / record / "project.json").read_text(encoding="utf-8"))

    @staticmethod
    def observed(scope, code):
        return {engine_decimal(v["observed"]) for issue in scope if issue["code"] == code
                for v in issue.get("validity", ()) if v.get("code") == code}

    def assert_in_scope(self, states, wavelength):
        self.assertIn(wavelength, states)
        reasons = {reason for _, reason in states[wavelength]}
        self.assertNotIn(OUT_OF_BAND, reasons, wavelength)
        self.assertGreater(states[wavelength][("KNOWN", None)], 0, wavelength)

    def test_rounded_band_f_d_c_in_model_scope(self):
        project = self.load(ROUNDED_BAND_RECORD)
        sources = dict(source_wavelengths(project))
        self.assertEqual(sorted(sources.values()), VACUUM_LINES)
        status, scope, states = self.evaluate(project)
        self.assertEqual(self.observed(scope, OUT_OF_BAND), set())
        self.assertNotEqual(status, "OUT_OF_MODEL_SCOPE")
        for wavelength in sources.values():
            self.assert_in_scope(states, wavelength)

    def test_rounded_band_out_of_band_control(self):
        """Light 0.001 nm beyond each band edge is still reported outside the model."""
        project = self.load(ROUNDED_BAND_RECORD)
        band = {json.dumps(m["model"]["valid_band_nm"], sort_keys=True)
                for m in project["optical_models"] if m["model"].get("valid_band_nm")}
        self.assertEqual(len(band), 1)
        band = json.loads(band.pop())
        below = Decimal(band["min_nm"]) - Decimal("0.001")
        above = Decimal(band["max_nm"]) + Decimal("0.001")
        moved = {"SRC1": below, "SRC3": above}
        for component in project["components"]:
            if component["instance_id"] in moved:
                component["source_model"]["wavelength_nm"] = float(moved[component["instance_id"]])
        status, scope, states = self.evaluate(project)
        self.assertEqual(status, "OUT_OF_MODEL_SCOPE")
        self.assertEqual(self.observed(scope, OUT_OF_BAND), {below, above})
        for wavelength in (below, above):
            self.assertGreater(states[wavelength][("OUT_OF_MODEL_SCOPE", OUT_OF_BAND)], 0, wavelength)
            self.assertEqual(states[wavelength][("KNOWN", None)], 0, wavelength)
        self.assert_in_scope(states, VACUUM_LINES[1])

    def test_vacuum_line_f_d_c_in_model_scope(self):
        """The vacuum F, d and C lines pass every fitted material and give KNOWN imaging quantities (#154)."""
        project = self.load(VACUUM_LINE_RECORD)
        sources = sorted(set(dict(source_wavelengths(project)).values()))
        self.assertEqual(sources, VACUUM_LINES)
        status, scope, states = self.evaluate(project)
        self.assertEqual(scope, [], "the converted Project has no model-scope issue")
        for wavelength in VACUUM_LINES:
            self.assert_in_scope(states, wavelength)

    def test_vacuum_line_air_f_line_control(self):
        """The air F value read as a vacuum wavelength is still refused: it lies below the band of every
        fitted material and of every surface-sequence model."""
        project = self.load(VACUUM_LINE_RECORD)
        for component in project["components"]:
            model = component.get("source_model") or {}
            wavelength = model.get("wavelength_nm")
            if wavelength is not None and engine_decimal(wavelength) == VACUUM_LINES[0]:
                model["wavelength_nm"] = float(AIR_F)
        status, scope, states = self.evaluate(project)
        self.assertEqual(status, "OUT_OF_MODEL_SCOPE")
        self.assertIn(AIR_F, self.observed(scope, "MATERIAL_DATA_OUTSIDE_RANGE"))
        self.assertEqual(states[AIR_F][("KNOWN", None)], 0)
        for wavelength in VACUUM_LINES[1:]:
            self.assert_in_scope(states, wavelength)


if __name__ == "__main__":
    unittest.main()
