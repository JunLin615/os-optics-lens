"""Every committed Project's source wavelengths lie inside its own declared optical-model bands (issue #144).

`os-optics` reports light outside an optical model's `valid_band_nm` as `OUT_OF_MODEL_SCOPE`
(`MODEL_WAVELENGTH_OUTSIDE_BAND`): a run's numbers at that wavelength are no longer within the model's
characterization. A Project that configures its sampling wavelengths outside its own declared bands
therefore marks its own F/C results out of scope. The ZEISS batch did that through inward rounding of the
converted band limits (486.267-656.45 nm against sources at 486.266178 and 656.450688 nm).

`StaticScan` reads the JSON only and runs in seconds. `EngineImaging` repeats the user-visible check with
`os-optics` on one ZEISS and one FlareSim record and keeps genuinely out-of-band controls.

The FlareSim collections used to configure the air F/d/C values (486.1327, 587.5618, 656.2725 nm) in a field
the engine reads as a vacuum wavelength, so the F source lay 0.13 nm below the vacuum band of every fitted
material and the engine stopped F light (issue #154). They now carry the vacuum lines, and the scan requires
every Project in the corpus to be free of violations.

Collection checks are keyed by committed batch manifests, not by live collection sizes: a valid new record or
collection passes, while any out-of-band source anywhere fails. The converted FlareSim records are the ones the
original FlareSim batch manifests accepted, keyed by collection and record ID.
"""

import collections
import copy
import importlib.util
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RECORDS = REPO / "records"

# The engine's default relative tolerance for a single-wavelength (min == max) band
# (os_optics.local.validity, design_point_wavelength_rel).
DEFAULT_POINT_REL = Decimal("0.005")

# The committed manifests of the FlareSim batches converted to the vacuum lines in issue #154.
FLARESIM_BATCH_MANIFESTS = (
    "flaresim-canon/batch-canon-1.json",
    "flaresim-fujifilm-gfx/batch-fujifilm-gfx-1.json",
    "flaresim-fujifilm-x/batch-fujifilm-x-1.json",
    "flaresim-mft/batch-flaresim-mft-1.json",
    "flaresim-sigma/batch-sigma-1.json",
    "flaresim-sony/batch-sony-1.json",
    "flaresim-tamron/batch-tamron-1.json",
)
# Records the conversion covered, per collection, as those manifests accept them.
FLARESIM_CONVERTED_COUNTS = {
    "flaresim-canon": 83, "flaresim-fujifilm-gfx": 14, "flaresim-fujifilm-x": 24, "flaresim-mft": 36,
    "flaresim-sigma": 22, "flaresim-sony": 16, "flaresim-tamron": 13,
}
# The batch whose model bands #144 corrected.
ZEISS_BATCH_MANIFEST = "zeiss/batch-zeiss-1.json"
# The air F, d and C lines converted to vacuum by the engine's air model at 20 C and 101325 Pa (issue #154).
FLARESIM_VACUUM_LINES = [Decimal("486.266176"), Decimal("587.721865"), Decimal("656.450687")]
# The air F line the FlareSim Projects carried before #154, read by the engine as a vacuum wavelength.
FLARESIM_AIR_F = Decimal("486.1327")



def manifest_keys(*manifests):
    """`collection/record_id` for every record a committed batch manifest accepted."""
    keys = set()
    for manifest in manifests:
        path = RECORDS / manifest
        collection = path.parent.name
        keys.update(f"{collection}/{record_id}"
                    for record_id in json.loads(path.read_text(encoding="utf-8"))["accepted_record_ids"])
    return frozenset(keys)


FLARESIM_CONVERTED = manifest_keys(*FLARESIM_BATCH_MANIFESTS)

ZEISS_RECORD = "zeiss/zeiss-100mm-f2-8-sonnar"
FLARESIM_RECORD = "flaresim-canon/flaresim-canon-canon-100mm-f2-if"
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


def in_band(band, wavelength, point_rel):
    low, high = Decimal(band["min_nm"]), Decimal(band["max_nm"])
    if low <= wavelength <= high:
        return True
    return low == high and abs(wavelength - low) <= point_rel * low


def band_violations(project):
    """(model_id, source instance_id, wavelength, band min, band max) for each source line outside a
    declared optical-model band (any status: the engine checks every declared band)."""
    rel = ((project.get("numerical_settings") or {}).get("design_point") or {}).get("single_wavelength_rel")
    point_rel = DEFAULT_POINT_REL if rel is None else Decimal(str(rel))
    sources = source_wavelengths(project)
    violations = []
    for entry in project.get("optical_models", []):
        band = entry["model"].get("valid_band_nm")
        if band is None:
            continue
        for instance_id, wavelength in sources:
            if not in_band(band, wavelength, point_rel):
                violations.append((entry["model_id"], instance_id, wavelength,
                                   Decimal(band["min_nm"]), Decimal(band["max_nm"])))
    return violations


class StaticScan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.violations = {}
        cls.keys = set()
        for path in sorted(RECORDS.glob("*/*/project.json")):
            project = json.loads(path.read_text(encoding="utf-8"))
            key = path.parent.relative_to(RECORDS).as_posix()
            cls.keys.add(key)
            found = band_violations(project)
            if found:
                cls.violations[key] = found

    def test_scan_reads_the_corpus(self):
        self.assertLessEqual(manifest_keys(ZEISS_BATCH_MANIFEST), self.keys, "a ZEISS batch record was not scanned")
        self.assertLessEqual(FLARESIM_CONVERTED, self.keys, "a converted FlareSim record was not scanned")

    def test_sources_inside_declared_model_bands(self):
        """Every Project in the corpus, whatever its collection, keeps its sources inside its model bands."""
        outside = {key: found[:3] for key, found in self.violations.items()}
        self.assertEqual(outside, {}, "source wavelengths outside the Project's own optical-model bands")

    def test_zeiss_sources_inside_bands(self):
        zeiss = {key for key in self.keys if key.startswith("zeiss/")}
        self.assertTrue(zeiss)
        self.assertEqual(sorted(zeiss & set(self.violations)), [])

    def test_flaresim_converted_records_are_the_original_batches(self):
        """The conversion covers exactly the records the original FlareSim manifests accepted (#154)."""
        counts = collections.Counter(key.split("/")[0] for key in FLARESIM_CONVERTED)
        self.assertEqual(dict(counts), FLARESIM_CONVERTED_COUNTS)
        self.assertEqual(sum(counts.values()), 208)

    def test_flaresim_sources_are_the_vacuum_f_d_c_lines(self):
        """Every converted FlareSim Project emits exactly the vacuum F, d and C lines (issue #154)."""
        found = {}
        for key in sorted(FLARESIM_CONVERTED):
            project = json.loads((RECORDS / key / "project.json").read_text(encoding="utf-8"))
            found[key] = sorted({wavelength for _, wavelength in source_wavelengths(project)})
        self.assertEqual({key: lines for key, lines in found.items() if lines != FLARESIM_VACUUM_LINES}, {})

    def test_scan_rules(self):
        band = {"min_nm": "486.266", "max_nm": "656.451", "status": "SPECIFIED"}
        project = {
            "components": [
                {"instance_id": "A", "source_model": {"wavelength_nm": 486.266178}},
                {"instance_id": "B", "source_model": {"spectral_lines": [
                    {"wavelength_nm": 656.451}, {"wavelength_nm": 656.4510001}]}},
                {"instance_id": "LENS"},
            ],
            "optical_models": [{"model_id": "M", "model": {"valid_band_nm": band}},
                               {"model_id": "STOP", "model": {}}],
        }
        self.assertEqual(band_violations(project),
                         [("M", "B", Decimal("656.4510001"), Decimal("486.266"), Decimal("656.451"))])
        point = copy.deepcopy(project)
        point["optical_models"][0]["model"]["valid_band_nm"] = {"min_nm": "600", "max_nm": "600"}
        point["components"] = [{"instance_id": "P", "source_model": {"wavelength_nm": 602.9}},
                               {"instance_id": "Q", "source_model": {"wavelength_nm": 603.1}}]
        self.assertEqual([v[1] for v in band_violations(point)], ["Q"])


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

    def test_zeiss_f_d_c_in_model_scope(self):
        project = self.load(ZEISS_RECORD)
        sources = dict(source_wavelengths(project))
        self.assertEqual(sorted(sources.values()),
                         [Decimal("486.266178"), Decimal("587.721866"), Decimal("656.450688")])
        status, scope, states = self.evaluate(project)
        self.assertEqual(self.observed(scope, OUT_OF_BAND), set())
        self.assertNotEqual(status, "OUT_OF_MODEL_SCOPE")
        for wavelength in sources.values():
            self.assert_in_scope(states, wavelength)

    def test_zeiss_out_of_band_control(self):
        """Light 0.001 nm beyond each band edge is still reported outside the model."""
        project = self.load(ZEISS_RECORD)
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
        self.assert_in_scope(states, Decimal("587.721866"))

    def test_flaresim_f_d_c_in_model_scope(self):
        """The vacuum F, d and C lines pass every fitted material and give KNOWN imaging quantities (#154)."""
        project = self.load(FLARESIM_RECORD)
        sources = sorted(set(dict(source_wavelengths(project)).values()))
        self.assertEqual(sources, FLARESIM_VACUUM_LINES)
        status, scope, states = self.evaluate(project)
        self.assertEqual(scope, [], "the converted Project has no model-scope issue")
        for wavelength in FLARESIM_VACUUM_LINES:
            self.assert_in_scope(states, wavelength)

    def test_flaresim_air_f_line_control(self):
        """The air F value read as a vacuum wavelength is still refused: it lies below the band of every
        fitted material and of every surface-sequence model."""
        project = self.load(FLARESIM_RECORD)
        for component in project["components"]:
            model = component.get("source_model") or {}
            wavelength = model.get("wavelength_nm")
            if wavelength is not None and engine_decimal(wavelength) == FLARESIM_VACUUM_LINES[0]:
                model["wavelength_nm"] = float(FLARESIM_AIR_F)
        status, scope, states = self.evaluate(project)
        self.assertEqual(status, "OUT_OF_MODEL_SCOPE")
        self.assertIn(FLARESIM_AIR_F, self.observed(scope, "MATERIAL_DATA_OUTSIDE_RANGE"))
        self.assertEqual(states[FLARESIM_AIR_F][("KNOWN", None)], 0)
        for wavelength in FLARESIM_VACUUM_LINES[1:]:
            self.assert_in_scope(states, wavelength)


if __name__ == "__main__":
    unittest.main()
