"""Regression tests for the contribution gate's record selection and metric checks."""

import argparse
import copy
import importlib.util
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import textwrap
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from test_build_foundation import SynthCorpus, minimal_project

from os_optics_lens import query
from os_optics_lens.build import build_index
from os_optics_lens.corpus import load_corpus
from os_optics_lens.store import open_index
from scripts import check_intake


WAVELENGTH_NM = 587.6


class ContributionCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        root = Path(scratch.name)
        corpus = SynthCorpus(root)

        def prepare(record):
            record["first_order"]["back_focal_length_mm"] = {
                "value": 8.0, "basis": "ENGINE_COMPUTED", "conditions": {"wavelength_nm": WAVELENGTH_NM},
            }

        corpus.add("lens-ab0000000001", with_evidence=False, mutate=prepare)
        corpus.add("lens-ab0000000002", with_evidence=False)
        cls.records = load_corpus(root).records
        cls.seed = next(record for record in cls.records if record.record_id == "lens-ab0000000001")

    def test_change_selects_record_and_detection_changes_select_all(self):
        select = check_intake.selected_records
        self.assertEqual(select(self.records, {self.seed.project_path}), [self.seed])
        self.assertEqual(select(self.records, {self.seed.file}), [self.seed])
        self.assertEqual(select(self.records, {"CONTRIBUTING.md"}), [])
        self.assertEqual(select(self.records, None), self.records)
        for path in ("scripts/check_intake.py", ".github/workflows/intake.yml", "maintenance/solids.json"):
            self.assertEqual(select(self.records, {path}), self.records, path)

    def test_package_changes_select_all_only_when_the_check_can_load_them(self):
        select = check_intake.selected_records
        executed = [f"src/os_optics_lens/{name}" for name in (
            "__init__.py", "canonical.py", "corpus.py", "errors.py", "normalize.py", "paraxial_aperture.py",
            "project_facts.py", "vocabulary.py", "vocabulary.json", "new-package-data.json",
        )]
        for path in executed:
            self.assertEqual(select(self.records, {path}), self.records, path)
            self.assertIsNotNone(check_intake.full_sweep_reason({path}), path)
        retrieval_only = [f"src/os_optics_lens/{name}" for name in (
            "query.py", "evaluate.py", "cli.py", "build.py", "store.py", "output.py", "semantics.py",
            "__main__.py", "help/request.md", "help/new-topic.md", "_data/index.sqlite", "new_module.py",
        )]
        for path in retrieval_only:
            self.assertIsNone(check_intake.full_sweep_reason({path}), path)
            self.assertEqual(select(self.records, {path}), [], path)
            self.assertEqual(select(self.records, {path, self.seed.project_path}), [self.seed], path)

    def test_unknown_closure_keeps_the_full_sweep(self):
        with mock.patch.object(check_intake, "intake_closure", return_value=None):
            self.assertEqual(check_intake.selected_records(self.records, {"src/os_optics_lens/query.py"}),
                             self.records)

    def test_tampered_numeric_value_and_air_wavelength_are_rejected(self):
        record = copy.deepcopy(self.seed)
        entries = {fact["fact_key"]: fact for fact in record.facts[""]}
        efl = entries["first_order.effective_focal_length_mm"]
        bfl = entries["first_order.back_focal_length_mm"]
        native = [{"wavelength_nm": WAVELENGTH_NM, "effective_focal_length_mm": efl["value_num"],
                   "back_focal_length_mm": bfl["value_num"]}]
        self.assertEqual(check_intake.compare_first_order(record, None, native), [])

        efl.update(value_num=999.0, basis="ENGINE_COMPUTED at the primary wavelength", json_path=efl["fact_key"])
        bfl["conditions_json"] = '{"wavelength_nm":587.56}'
        diagnostics = check_intake.compare_first_order(record, None, native)
        self.assertEqual({item.code for item in diagnostics}, {"FIRST_ORDER_MISMATCH", "FIRST_ORDER_UNCONFIRMED"})
        mismatch = next(item for item in diagnostics if item.code == "FIRST_ORDER_MISMATCH")
        self.assertEqual(mismatch.actual, 999.0)
        self.assertEqual(mismatch.expected, native[0]["effective_focal_length_mm"])

    def test_missing_optional_fact_and_source_value_do_not_gate(self):
        record = copy.deepcopy(self.seed)
        native = [{"wavelength_nm": WAVELENGTH_NM}]
        unconfirmed = check_intake.compare_first_order(record, None, [])
        self.assertEqual([item.code for item in unconfirmed], ["FIRST_ORDER_UNCONFIRMED"] * 2)
        record.facts[""] = [fact for fact in record.facts[""]
                             if fact["fact_key"] == "first_order.effective_focal_length_mm"]
        record.facts[""][0].update(value_num=999.0, basis_class="SOURCE_STATED")
        self.assertEqual(check_intake.compare_first_order(record, None, native), [])

    def test_duplicate_detection_includes_unchanged_records(self):
        record = copy.deepcopy(self.seed)
        record.record_id = "copied-design"
        findings = check_intake.duplicate_projects([self.seed, record], {record.record_id})
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].code, "DUPLICATE_PROJECT")
        self.assertIn(self.seed.record_id, findings[0].message)

    def test_projects_outside_the_record_layout_are_detected(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            folder = root / "records" / "ab"
            folder.mkdir(parents=True)
            (folder / "record.json").write_text("{}", encoding="utf-8")
            (folder / "project.json").write_text("{}", encoding="utf-8")
            orphans = folder / "lens-abfffffffffe"
            orphans.mkdir()
            (orphans / "project.json").write_text("{}", encoding="utf-8")
            codes = [item.code for item in load_corpus(root).errors
                     if item.code in {"INVALID_RECORD_LAYOUT", "ORPHAN_PROJECT"}]
            self.assertCountEqual(codes, ["INVALID_RECORD_LAYOUT", "INVALID_RECORD_LAYOUT", "ORPHAN_PROJECT"])


class OriginalSourceValidation(unittest.TestCase):
    record_id = "lens-ab0000000001"

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.corpus = SynthCorpus(self.root)
        self.corpus.add(self.record_id)
        self.sidecar = self.root / "maintenance" / "provenance" / "ab" / f"{self.record_id}.json"

    def set_source(self, **members):
        self.sidecar.write_text(json.dumps(members), encoding="utf-8")

    def errors(self):
        return [f for f in load_corpus(self.root).findings if f.severity == "error"]

    def test_only_the_four_original_sources_are_accepted(self):
        for source_type, reference in (("self_built", "Optical designer"),
                                       ("patent", "US11067782B2"),
                                       ("paper", "Paper title"),
                                       ("textbook", "Textbook title")):
            with self.subTest(source_type=source_type):
                self.set_source(type=source_type, reference=reference)
                self.assertEqual(self.errors(), [])
        for members in ({"type": "archive", "reference": "Mirror"},
                        {"type": "paper", "reference": "Paper", "download_site": "Mirror"},
                        {"type": "patent", "reference": ""},
                        {"type": "other"}):
            with self.subTest(members=members):
                self.set_source(**members)
                self.assertTrue(any(f.file.endswith(self.sidecar.name) for f in self.errors()))

    def test_missing_and_recovered_sources(self):
        self.sidecar.unlink()
        self.assertTrue(any(f.code == "MISSING_SOURCE" for f in self.errors()))
        self.set_source(type="textbook", reference="Textbook", locator="Table 2")
        self.assertEqual(self.errors(), [])


def axial_project(clear_radius: str = "10") -> dict:
    def pose(z):
        return {"position_mm": [0, 0, z], "quaternion_wxyz": [1, 0, 0, 0]}

    def component(key, role, z, **extra):
        return {"instance_id": key, "optical_role": role, "nominal_pose": pose(z),
                "custom_part": {"custom_part_key": key, "description": key}, **extra}

    band = {"min_nm": "400", "max_nm": "700", "status": "SPECIFIED"}
    source = {"model_kind": "GAUSSIAN_BEAM", "wavelength_nm": WAVELENGTH_NM, "power_w": 0.001,
              "waist_radius_mm": 2.0, "waist_position_mm": 0.0, "m2": 1.0,
              "polarization": {"kind": "LINEAR", "angle_deg": 0}}
    return {
        "schema": "opensci.project", "project_schema_version": "2.0", "design_intent": "OPTICAL_SYSTEM",
        "environment": {"pressure_pa": "0"},
        "components": [
            component("SRC", "source", -200, source_model=source),
            component("LENS", "lens", 0, optical_model_id="LENS"),
            component("STOP", "aperture", 25, optical_model_id="STOP"),
        ],
        "observations": [{"observation_id": "image", "pose": pose(90),
                          "aperture": {"shape": "circle", "radius_mm": 20}, "absorbing": True, "medium": "air"}],
        "targets": [], "materials": [],
        "model_materials": [{"material_id": "GLASS", "display_name": "Example glass", "valid_band_nm": band,
                             "dispersion": {"kind": "CONSTANT_INDEX", "refractive_index": "1.5"}}],
        "optical_models": [
            {"model_id": "LENS", "display_name": "Plano-convex", "model": {
                "model_kind": "SURFACE_SEQUENCE", "model_version": "2", "fidelity": "SURFACE_PRESCRIPTION",
                "surfaces": [
                    {"surface_id": "S1", "vertex_z_mm": "0", "radius_mm": "25", "clear_radius_mm": clear_radius,
                     "traced": "TRANSMITTED", "status": "SPECIFIED"},
                    {"surface_id": "S2", "vertex_z_mm": "5", "clear_radius_mm": "10",
                     "traced": "TRANSMITTED", "status": "SPECIFIED"},
                ],
                "media": ["GLASS"], "edge_radius_mm": "10", "status": "SPECIFIED",
                "approximations": ["NOMINAL_PRESCRIPTION"], "valid_band_nm": band}},
            {"model_id": "STOP", "display_name": "Stop", "model": {
                "model_kind": "APERTURE_STOP", "model_version": "1", "opening_radius_mm": "2",
                "edge_radius_mm": "12", "plane_z_mm": "0", "status": "SPECIFIED"}},
        ],
    }


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "native contribution tests require os-optics")
class ParaxialApertureCheck(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.corpus = SynthCorpus(self.root)

    def add(self, project, mutate=None):
        def prepare(record):
            record["aperture"] = {"nominal_f_number": {"value": 4, "basis": "SOURCE_STATED"}}
            record["design"].pop("aperture_validity")
            if mutate is not None:
                mutate(record)

        return self.corpus.add("lens-ab000000000e", project=project, with_evidence=False, mutate=prepare)

    def search(self, fact, value, **conditions):
        index_path = self.root / "search.sqlite"
        build_index(self.root, index_path)
        with open_index(index_path) as index:
            response = query.search(index, {
                "mode": "specification", "include": ["MATCH", "UNCONFIRMED", "DOES_NOT_MATCH"],
                "constraints": [{"id": "fno", "fact": f"aperture.{fact}", "op": "lte", "value": value, **conditions}],
            })
        return response["result"]["candidates"][0]

    def test_configured_train_includes_rear_filter_and_rejects_bad_focal_lengths(self):
        project = axial_project()
        # A 5 mm plate (n=1.5) inserted at z=10 reduces the BFL to the new exit
        # vertex by the air gap and the reduced thickness of the plate.
        plate = copy.deepcopy(project["optical_models"][0])
        plate["model_id"] = "PLATE"
        del plate["model"]["surfaces"][0]["radius_mm"]
        project["optical_models"].append(plate)
        rear = dict(project["components"][1], instance_id="REAR", optical_role="filter", optical_model_id="PLATE")
        rear["nominal_pose"] = dict(rear["nominal_pose"], position_mm=[0, 0, 30])
        project["components"].insert(0, rear)
        project["configurations"] = [{"configuration_id": "Near", "component_poses": [
            {"instance_id": "REAR", "nominal_pose": dict(rear["nominal_pose"], position_mm=[0, 0, 10])}]}]

        def configure(record):
            record["record_schema_version"] = "1.1"
            record["design"].pop("conjugate")
            record.pop("field")
            record["configurations"] = [{
                "configuration_id": "Near", "conjugate": "INFINITE_TO_FINITE",
                "first_order": record.pop("first_order"), "aperture": record.pop("aperture"),
            }]
            record["configurations"][0]["first_order"]["back_focal_length_mm"] = {
                "value": 40, "basis": "ENGINE_COMPUTED", "conditions": {"wavelength_nm": WAVELENGTH_NM},
            }

        self.add(project, configure)
        audit = check_intake.run(self.root, None)
        [row] = audit["projects"][0]["configurations"]
        [sample] = row["first_order"]
        self.assertAlmostEqual(sample["effective_focal_length_mm"], 50)
        self.assertAlmostEqual(sample["back_focal_length_mm"], 50 - 5 / 1.5 - 5 - 5 / 1.5)
        [finding] = [item for item in audit["findings"] if item["severity"] == "error"]
        self.assertEqual(finding["code"], "FIRST_ORDER_MISMATCH")
        self.assertIn("configuration Near", finding["field"])

    def test_train_follows_source_on_a_rotated_axis_and_keeps_engine_refusal(self):
        project = axial_project()
        front = project["components"][1]
        rear = dict(front, instance_id="REAR")
        project["components"].insert(0, rear)
        for component, x in zip(project["components"], (-30, 200, 0, -25)):
            component["nominal_pose"] = {"position_mm": [x, 0, 0],
                                         "quaternion_wxyz": [0.5, 0.5, 0.5, 0.5]}
        project["components"][1]["nominal_pose"]["quaternion_wxyz"] = [0.5, 0.5, -0.5, -0.5]
        refusal = {"code": "PARAXIAL_NOT_COAXIAL"}
        analyze = mock.Mock(return_value={"ok": False, "error": refusal})
        [row] = check_intake.native_first_order(project, project, "Wide", analyze)
        analyze.assert_called_once_with(project, {"configuration_id": "Wide", "components": ["LENS", "REAR"],
                                                  "wavelength_nm": WAVELENGTH_NM})
        self.assertEqual(row["unconfirmed"], refusal)

    def test_intake_requires_reproducible_f_number_and_search_uses_it(self):
        record = self.add(axial_project())
        project_path = record["native_project"]["path"]
        # The stop at z=25 reads a marginal height of 8/15 at unit incident height.
        audit = check_intake.run(self.root, None)
        self.assertTrue(audit["ok"], audit["findings"])
        report = audit["projects"][0]["configurations"][0]["paraxial_aperture"]
        [sample] = report["samples"]
        self.assertEqual((sample["fact"], sample["limiting_aperture"]), ("entrance_pupil_f_number", "STOP"))
        self.assertAlmostEqual(sample["data"]["value"], 50 / 7.5)
        self.assertEqual(self.search(sample["fact"], 7)["outcome"], "UNCONFIRMED")
        added = check_intake.run(self.root, {project_path})
        self.assertIn("PARAXIAL_F_NUMBER_REQUIRED", {f["code"] for f in added["findings"]})

        record["aperture"][sample["fact"]] = sample["data"]
        record["aperture"]["nominal_f_number"]["conditions"] = {
            key: value for key, value in sample["data"]["conditions"].items() if key != "method"
        }
        self.corpus.rewrite("lens-ab000000000e", record)
        checked = check_intake.run(self.root, {project_path})
        self.assertTrue(checked["ok"], checked["findings"])
        [comparison] = checked["projects"][0]["configurations"][0]["paraxial_aperture"]["nominal_comparisons"]
        self.assertEqual((comparison["nominal"], comparison["computed"]), (4, sample["data"]["value"]))
        self.assertEqual(self.search(sample["fact"], 7)["outcome"], "MATCH")
        self.assertEqual(self.search(sample["fact"], 6)["outcome"], "DOES_NOT_MATCH")

        record["aperture"][sample["fact"]]["value"] = 4
        self.corpus.rewrite("lens-ab000000000e", record)
        findings = check_intake.run(self.root, {project_path})["findings"]
        self.assertIn("PARAXIAL_F_NUMBER_MISMATCH", {f["code"] for f in findings})

    def test_intake_checks_the_project_sources_against_its_model_bands(self):
        project = axial_project()
        project["configurations"] = [{"configuration_id": "Red", "source_models": [
            {"instance_id": "SRC", "source_model": dict(project["components"][0]["source_model"], wavelength_nm=720.0)},
        ]}]
        self.add(project)
        findings = [f for f in check_intake.run(self.root, None)["findings"] if f["code"] == "SOURCE_OUTSIDE_MODEL_BAND"]
        self.assertEqual([(f["file"], f["field"]) for f in findings],
                         [("records/ab/lens-ab000000000e/project.json",
                           "configurations[0].source_models[0].source_model.wavelength_nm")])

    def test_refractive_clear_aperture_can_be_the_limiting_opening(self):
        project = axial_project(clear_radius="2")
        project["components"].pop()
        project["optical_models"].pop()
        record = self.add(project)
        result = check_intake.run(self.root, None)
        self.assertTrue(result["ok"], result["findings"])
        [sample] = result["projects"][0]["configurations"][0]["paraxial_aperture"]["samples"]
        self.assertEqual(sample["limiting_aperture"], "LENS/S1")
        self.assertAlmostEqual(sample["data"]["value"], 50 / 4)
        record["aperture"][sample["fact"]] = sample["data"]
        self.corpus.rewrite("lens-ab000000000e", record)
        self.assertEqual(self.search(sample["fact"], 13)["outcome"], "MATCH")
        self.assertEqual(self.search(sample["fact"], 13, requires_blocking_stop=True)["outcome"], "UNCONFIRMED")

    def test_flush_stop_plate_is_left_out_and_reported_where_the_engine_would_stop_rays(self):
        project = axial_project()
        stop = project["optical_models"][1]["model"]
        stop["edge_radius_mm"] = stop["opening_radius_mm"]
        record = self.add(project)
        result = check_intake.run(self.root, None)
        [sample] = result["projects"][0]["configurations"][0]["paraxial_aperture"]["samples"]
        self.assertEqual(sample["limiting_aperture"], "LENS/S1")
        self.assertAlmostEqual(sample["data"]["value"], 50 / 20)
        self.assertEqual(sample["flush_stop_limit"]["limiting_aperture"], "STOP")
        self.assertAlmostEqual(sample["flush_stop_limit"]["value"], 50 / 7.5)
        record["aperture"][sample["fact"]] = sample["data"]
        self.corpus.rewrite("lens-ab000000000e", record)
        checked = check_intake.run(self.root, None)
        self.assertTrue(checked["ok"], checked["findings"])
        [warning] = [f for f in checked["findings"] if f["code"] == "FLUSH_STOP_LIMITS_ENGINE_CONE"]
        self.assertEqual((warning["severity"], warning["field"]), ("warning", "aperture.entrance_pupil_f_number"))

        stop["edge_radius_mm"] = "12"
        self.add(project)
        blocking = check_intake.run(self.root, None)
        [sample] = blocking["projects"][0]["configurations"][0]["paraxial_aperture"]["samples"]
        self.assertNotIn("flush_stop_limit", sample)
        self.assertNotIn("FLUSH_STOP_LIMITS_ENGINE_CONE", {f["code"] for f in blocking["findings"]})

    def test_flush_stop_warning_is_one_per_fact_and_plate_and_skips_small_changes(self):
        # One warning per configuration fact and plate, naming every wavelength; under 1 % none (#302).
        record = SimpleNamespace(record_id="lens-ab000000000e", file="records/ab/lens-ab000000000e/record.json")

        def sample(wavelength, value, flush):
            return {"fact": "entrance_pupil_f_number", "limiting_aperture": "LENS/S1",
                    "data": {"value": value, "conditions": {"wavelength_nm": wavelength}},
                    "flush_stop_limit": {"limiting_aperture": "STOP", "value": flush}}

        report = {"samples": [sample(486.3, 5.0, 5.2), sample(587.7, 5.0, 5.3), sample(656.5, 5.0, 5.25),
                              {"fact": "entrance_pupil_f_number", "limiting_aperture": "STOP",
                               "data": {"value": 5.0, "conditions": {"wavelength_nm": 700.0}}}]}
        [warning] = check_intake.flush_stop_warnings(record, "wide", report)
        self.assertEqual((warning.code, warning.field), ("FLUSH_STOP_LIMITS_ENGINE_CONE",
                                                         "configuration wide: aperture.entrance_pupil_f_number"))
        self.assertIn("At 486.3, 587.7, 656.5 nm stop STOP", warning.message)
        self.assertIn("largest change is at 587.7 nm", warning.message)
        self.assertIn("(6.0%)", warning.message)
        small = {"samples": [sample(587.7, 5.634, 5.636), sample(656.5, 5.634, 5.6345)]}
        self.assertEqual(check_intake.flush_stop_warnings(record, None, small), [])

    def test_geometric_point_origin_ignores_gaussian_waist_offset(self):
        from os_optics_lens.paraxial_aperture import object_position

        source = {"model_kind": "GAUSSIAN_BEAM", "wavelength_nm": 550, "waist_position_mm": -1.0}
        self.assertEqual(object_position([(-9, source)], 550), -10)
        source["point_pupil_sine"] = 0.4
        self.assertEqual(object_position([(-9, source)], 550), -9)

    def test_working_f_number_tracks_configured_object_and_leaves_unknown_open(self):
        project = axial_project()
        source = project["components"][0]["source_model"]
        project["configurations"] = [
            {"configuration_id": cid, "source_models": [
                {"instance_id": "SRC", "source_model": dict(source, waist_position_mm=offset)},
            ]}
            for cid, offset in (("Far", 0), ("Near", 100), ("Unknown", 200))
        ]

        def configure(record):
            record["record_schema_version"] = "1.1"
            record["design"].pop("conjugate")
            record["design"]["configuration_count"] = 3
            record.pop("field")
            aperture, first_order = record.pop("aperture"), record.pop("first_order")
            record["configurations"] = [
                {"configuration_id": cid, "conjugate": "FINITE_TO_FINITE",
                 "aperture": copy.deepcopy(aperture), "first_order": copy.deepcopy(first_order)}
                for cid in ("Far", "Near", "Unknown")
            ]

        record = self.add(project, configure)
        audit = check_intake.run(self.root, None)
        self.assertTrue(audit["ok"], audit["findings"])
        configurations = {row["configuration_id"]: row["paraxial_aperture"]
                          for row in audit["projects"][0]["configurations"]}
        name = "paraxial_working_f_number"
        for entry, expected, distance in zip(record["configurations"], (65 / 6, 115 / 6), (200, 100)):
            [sample] = configurations[entry["configuration_id"]]["samples"]
            self.assertEqual(sample["fact"], name)
            self.assertAlmostEqual(sample["data"]["value"], expected)
            self.assertEqual(sample["data"]["conditions"]["object_distance_mm"], distance)
            entry["aperture"][name] = sample["data"]
        self.assertEqual(configurations["Unknown"]["state"], "UNCONFIRMED")
        self.corpus.rewrite("lens-ab000000000e", record)
        self.assertTrue(check_intake.run(self.root, {record["native_project"]["path"]})["ok"])
        result = self.search(name, 15)
        self.assertEqual((result["configuration_id"], result["outcome"]), ("Far", "MATCH"))
        self.assertEqual({row["configuration_id"]: row["outcome"] for row in result["other_configurations"]},
                         {"Near": "DOES_NOT_MATCH", "Unknown": "UNCONFIRMED"})

        record["configurations"][0]["aperture"][name]["conditions"]["object_distance_mm"] = 100
        self.corpus.rewrite("lens-ab000000000e", record)
        findings = check_intake.run(self.root, None)["findings"]
        self.assertIn("PARAXIAL_F_NUMBER_UNCONFIRMED", {f["code"] for f in findings})


CHECK_SCRIPT = Path(check_intake.__file__).resolve()
REPOSITORY = CHECK_SCRIPT.parents[1]
COMMAND_ENGINE = check_intake.engine_problem(check_intake.installed_engine())
"""Why the intake command would refuse the installed os-optics, or None: its tests need a Git build of the engine."""

PYPROJECT = textwrap.dedent("""\
    [build-system]
    requires = ["hatchling>=1.27"]
    build-backend = "hatchling.build"

    [project]
    name = "os-optics-lens"
    version = "0.1.0"
    description = "Local retrieval."
    readme = "README.md"
    requires-python = ">=3.10"
    dependencies = []
    classifiers = ["Programming Language :: Python :: 3"]

    [project.scripts]
    os-optics-lens = "os_optics_lens.cli:main"

    [tool.hatch.build.targets.wheel.hooks.custom]
    path = "hatch_build.py"
    """)


def edit(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


class PyprojectTrigger(unittest.TestCase):
    METADATA_ONLY = {
        "urls": PYPROJECT + '\n[project.urls]\nHomepage = "https://example.org"\n',
        "classifiers": edit(PYPROJECT, 'classifiers = ["Programming Language :: Python :: 3"]',
                            'classifiers = ["Programming Language :: Python :: 3", "Typing :: Typed"]'),
        "version": edit(PYPROJECT, 'version = "0.1.0"', 'version = "0.2.0"'),
        "description": edit(PYPROJECT, '"Local retrieval."', '"Offline retrieval."'),
        "readme": edit(PYPROJECT, 'readme = "README.md"', 'readme = "docs/README.md"'),
        "keywords, authors and maintainers": edit(
            PYPROJECT, 'dependencies = []',
            'dependencies = []\nkeywords = ["optics"]\nauthors = [{name = "A"}]\nmaintainers = [{name = "B"}]'),
        "comment and layout": "# packaging\n" + PYPROJECT.replace(" = ", "="),
    }
    INTERPRETING = {
        "dependencies": edit(PYPROJECT, "dependencies = []", 'dependencies = ["numpy"]'),
        "requires-python": edit(PYPROJECT, '">=3.10"', '">=3.11"'),
        "name": edit(PYPROJECT, 'name = "os-optics-lens"', 'name = "lens"'),
        "scripts": edit(PYPROJECT, '"os_optics_lens.cli:main"', '"os_optics_lens.query:main"'),
        "build system": edit(PYPROJECT, '"hatchling>=1.27"', '"hatchling>=1.28"'),
        "build hook": edit(PYPROJECT, 'path = "hatch_build.py"', 'path = "build_hook.py"'),
        "dynamic": edit(PYPROJECT, 'version = "0.1.0"', 'dynamic = ["version"]'),
        "metadata with a dependency": edit(
            PYPROJECT.replace('version = "0.1.0"', 'version = "0.2.0"'), "dependencies = []", 'dependencies = ["x"]'),
    }

    def test_metadata_only_diffs_do_not_require_the_sweep(self):
        for label, text in self.METADATA_ONLY.items():
            self.assertTrue(check_intake.pyproject_metadata_only(PYPROJECT, text), label)
            self.assertTrue(check_intake.pyproject_metadata_only(text, PYPROJECT), label)

    def test_other_diffs_parse_failures_and_missing_sides_keep_the_sweep(self):
        for label, text in self.INTERPRETING.items():
            self.assertFalse(check_intake.pyproject_metadata_only(PYPROJECT, text), label)
        self.assertFalse(check_intake.pyproject_metadata_only(PYPROJECT, PYPROJECT + "[project\n"))
        self.assertFalse(check_intake.pyproject_metadata_only(None, PYPROJECT))
        self.assertFalse(check_intake.pyproject_metadata_only(PYPROJECT, None))
        with mock.patch.dict(sys.modules, {"tomllib": None}):
            self.assertFalse(check_intake.pyproject_metadata_only(PYPROJECT, self.METADATA_ONLY["urls"]))

    def test_base_commit_decides_the_pyproject_trigger(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)

            def git(*args):
                subprocess.run(["git", "-C", str(root), "-c", "user.name=Lens", "-c", "user.email=lens@example.org",
                                *args], check=True, capture_output=True)

            git("init", "-q")
            (root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
            git("add", "pyproject.toml")
            git("commit", "-q", "-m", "base")
            changed = {"pyproject.toml"}
            (root / "pyproject.toml").write_text(self.METADATA_ONLY["urls"], encoding="utf-8")
            self.assertEqual(check_intake.changed_paths(root, "HEAD"), changed)
            self.assertIsNone(check_intake.full_sweep_reason(changed, root, "HEAD"))
            self.assertIsNotNone(check_intake.full_sweep_reason(changed, root, None))
            (root / "pyproject.toml").write_text(self.INTERPRETING["dependencies"], encoding="utf-8")
            self.assertIn("pyproject.toml", check_intake.full_sweep_reason(changed, root, "HEAD"))
            (root / "pyproject.toml").unlink()
            self.assertIsNotNone(check_intake.full_sweep_reason(changed, root, "HEAD"))


class ImportClosure(unittest.TestCase):
    def test_closure_follows_imports_inside_functions_and_skips_unused_modules(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            files = {
                "pkg/__init__.py": "",
                "pkg/top.py": "def run():\n    from .lazy import helper\n    return helper()\n",
                "pkg/lazy.py": "from . import leaf\nfrom pkg.leaf import VALUE as helper\n",
                "pkg/leaf.py": "VALUE = 1\n",
                "pkg/unused.py": "raise RuntimeError('never imported')\n",
                "pkg/sub/__init__.py": "",
                "check.py": "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\n"
                            "from pkg.top import run\n",
            }
            for name, text in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text, encoding="utf-8")
            closure = check_intake.import_closure(root / "check.py", "pkg", root)
            self.assertEqual(closure, {"pkg/__init__.py", "pkg/top.py", "pkg/lazy.py", "pkg/leaf.py"})
            (root / "pkg/leaf.py").write_text("raise SyntaxError\n(", encoding="utf-8")
            self.assertIsNone(check_intake.import_closure(root / "check.py", "pkg", root))

    @unittest.skipUnless(importlib.util.find_spec("os_optics"), "native contribution tests require os-optics")
    def test_closure_contains_every_module_a_native_check_loads(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            SynthCorpus(root).add("lens-ab000000000e", project=axial_project(), with_evidence=False)
            probe = ("import json, sys\n"
                     f"sys.path[:0] = [{str(REPOSITORY)!r}, {str(REPOSITORY / 'src')!r}]\n"
                     "from scripts import check_intake\n"
                     f"report = check_intake.run(check_intake.Path({scratch!r}), None)\n"
                     "assert report['projects_checked'] == 1 and report['projects'][0]['configurations']\n"
                     "print(json.dumps(sorted(m.__file__ for n, m in sys.modules.items()\n"
                     "    if n.split('.')[0] == 'os_optics_lens' and getattr(m, '__file__', None))))\n")
            output = subprocess.run([sys.executable, "-I", "-c", probe], check=True, capture_output=True, text=True)
        loaded = {Path(name).resolve().relative_to(REPOSITORY).as_posix() for name in json.loads(output.stdout)}
        self.assertIn("src/os_optics_lens/paraxial_aperture.py", loaded)
        self.assertLessEqual(loaded, check_intake.intake_closure())
        self.assertFalse({"src/os_optics_lens/query.py", "src/os_optics_lens/cli.py"} & check_intake.intake_closure())


class EngineBuild(unittest.TestCase):
    COMMIT = "0123456789abcdef0123456789abcdef01234567"

    def installed(self, direct_url):
        dist = mock.Mock(version="0.18.0")
        dist.read_text.return_value = None if direct_url is None else json.dumps(direct_url)
        with mock.patch.object(check_intake, "distribution", return_value=dist):
            return check_intake.installed_engine()

    def test_a_git_build_of_the_engine_repository_names_its_commit(self):
        for url in ("https://github.com/JunLin615/os-optics", "https://github.com/JunLin615/os-optics.git"):
            engine = self.installed({"url": url, "vcs_info": {"vcs": "git", "commit_id": self.COMMIT,
                                                              "requested_revision": "main"}})
            self.assertEqual(engine, {"version": "0.18.0", "commit": self.COMMIT, "source": url})
            self.assertIsNone(check_intake.engine_problem(engine), url)

    def test_other_installs_are_refused_with_the_install_command(self):
        cases = {
            "package index": None,
            "local directory": {"url": "file:///src/os-optics", "dir_info": {}},
            "other repository": {"url": "https://github.com/someone/os-optics",
                                 "vcs_info": {"vcs": "git", "commit_id": self.COMMIT}},
            "no commit": {"url": check_intake.ENGINE_REPOSITORY, "vcs_info": {"vcs": "git", "commit_id": "main"}},
        }
        for label, direct_url in cases.items():
            engine = self.installed(direct_url)
            self.assertEqual(engine["version"], "0.18.0", label)
            problem = check_intake.engine_problem(engine)
            self.assertIn(f'pip install "os-optics @ git+{check_intake.ENGINE_REPOSITORY}@{check_intake.ENGINE_REF}"',
                          problem, label)
        with mock.patch.object(check_intake, "distribution", side_effect=check_intake.PackageNotFoundError):
            self.assertIsNone(check_intake.installed_engine())
        self.assertIn("Install os-optics", check_intake.engine_problem(None))

    def test_the_report_names_the_engine_build(self):
        engine = {"version": "0.18.0", "commit": self.COMMIT, "source": check_intake.ENGINE_REPOSITORY}
        with tempfile.TemporaryDirectory() as scratch, \
                mock.patch.object(check_intake, "installed_engine", return_value=engine):
            SynthCorpus(Path(scratch))
            report = check_intake.run(Path(scratch), {"CONTRIBUTING.md"})
        self.assertEqual((report["engine_version"], report["engine_commit"]), ("0.18.0", self.COMMIT))

    def test_requirement_installs_a_branch_or_commit_from_git(self):
        self.assertEqual(check_intake.engine_requirement(),
                         f"os-optics @ git+{check_intake.ENGINE_REPOSITORY}@{check_intake.ENGINE_REF}")
        self.assertTrue(check_intake.engine_requirement(self.COMMIT).endswith("@" + self.COMMIT))


class Sharding(unittest.TestCase):
    def test_shards_are_disjoint_complete_balanced_and_stable(self):
        rng = random.Random(151)
        for size in (0, 1, 2, 7, 25, 64):
            records = [SimpleNamespace(record_id=f"record-{rng.randrange(10**6):06d}-{n}") for n in range(size)]
            for count in (1, 2, 3, 8, 30):
                shards = [check_intake.shard_records(records, index, count) for index in range(1, count + 1)]
                ids = [record.record_id for shard in shards for record in shard]
                self.assertEqual(len(ids), size)
                self.assertEqual(set(ids), {record.record_id for record in records})
                sizes = [len(shard) for shard in shards]
                self.assertLessEqual(max(sizes) - min(sizes), 1, (size, count))
                shuffled = rng.sample(records, len(records))
                self.assertEqual([check_intake.shard_records(shuffled, index, count) for index in range(1, count + 1)],
                                 shards)
        ordered = [SimpleNamespace(record_id=name) for name in ("e", "a", "d", "b", "c")]
        self.assertEqual([r.record_id for r in check_intake.shard_records(ordered, 2, 2)], ["b", "d"])

    def test_shard_argument(self):
        self.assertEqual(check_intake.parse_shard("3/8"), (3, 8))
        self.assertEqual(check_intake.parse_shard("1/1"), (1, 1))
        for text in ("0/8", "9/8", "8", "a/b", "1/0", "-1/2", ""):
            with self.assertRaises(argparse.ArgumentTypeError, msg=text):
                check_intake.parse_shard(text)

    def test_merge_refuses_incomplete_or_inconsistent_shards(self):
        def shard(index, count=2, records=("a",), selection=None, **extra):
            projects = [{"record_id": record_id} for record_id in records]
            return {"engine_version": "0.18.0", "engine_commit": "a" * 40, "corpus_records": 2,
                    "selection": selection or {"full_sweep": None, "records": 2},
                    "shard": {"index": index, "count": count, "records": list(records)},
                    "findings": [], "projects": projects, **extra}

        merged = check_intake.merge_reports([shard(2, records=("b",)), shard(1)])
        self.assertEqual([p["record_id"] for p in merged["projects"]], ["a", "b"])
        self.assertEqual((merged["engine_version"], merged["engine_commit"]), ("0.18.0", "a" * 40))
        self.assertNotIn("shard", merged)
        bad = {
            "missing shard": [shard(1)],
            "repeated shard": [shard(1), shard(1, records=("b",))],
            "count disagreement": [shard(1), shard(2, count=3, records=("b",))],
            "selection disagreement": [shard(1), shard(2, records=("b",), selection={"full_sweep": "x", "records": 2})],
            "engine version disagreement": [shard(1), shard(2, records=("b",), engine_version="0.19.0")],
            "engine commit disagreement": [shard(1), shard(2, records=("b",), engine_commit="b" * 40)],
            "record in two shards": [shard(1), shard(2)],
            "record not reported": [shard(1), shard(2, records=())],
            "unsharded report": [{**shard(1), "shard": None}],
            "nothing": [],
        }
        for label, shards in bad.items():
            with self.assertRaises(check_intake.MergeError, msg=label):
                check_intake.merge_reports(shards)


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "native contribution tests require os-optics")
class ModelBands(unittest.TestCase):
    """Each checked Project keeps every source line, in its base and in each configuration, inside its model bands."""

    BAND = {"min_nm": "486.266", "max_nm": "656.451", "status": "SPECIFIED"}

    def project(self):
        return {
            "components": [
                {"instance_id": "A", "source_model": {"wavelength_nm": 486.266178}},
                {"instance_id": "B", "source_model": {"spectral_lines": [
                    {"wavelength_nm": 656.451}, {"wavelength_nm": 656.4510001}]}},
                {"instance_id": "LENS"},
            ],
            "optical_models": [{"model_id": "M", "model": {"valid_band_nm": dict(self.BAND)}},
                               {"model_id": "STOP", "model": {}}],
        }

    @staticmethod
    def fields(project):
        return [(v["field"], v["instance_id"], v["model_id"]) for v in check_intake.band_violations(project)]

    def test_lines_outside_a_band_are_violations(self):
        self.assertEqual(self.fields(self.project()),
                         [("components[1].source_model.spectral_lines[1].wavelength_nm", "B", "M")])
        violation = check_intake.band_violations(self.project())[0]
        self.assertEqual((violation["wavelength_nm"], violation["min_nm"], violation["max_nm"]),
                         (Decimal("656.4510001"), Decimal("486.266"), Decimal("656.451")))

    def test_a_single_wavelength_band_has_the_design_point_tolerance(self):
        project = self.project()
        project["optical_models"][0]["model"]["valid_band_nm"] = {"min_nm": "600", "max_nm": "600"}
        project["components"] = [{"instance_id": "P", "source_model": {"wavelength_nm": 602.9}},
                                 {"instance_id": "Q", "source_model": {"wavelength_nm": 603.1}}]
        self.assertEqual([v[1] for v in self.fields(project)], ["Q"])
        project["numerical_settings"] = {"design_point": {"single_wavelength_rel": 0.001}}
        self.assertEqual([v[1] for v in self.fields(project)], ["P", "Q"])

    def test_a_configuration_checks_under_its_own_design_point(self):
        # The engine merges a configuration's numerical_settings over the Project's (#297).
        project = self.project()
        project["optical_models"][0]["model"]["valid_band_nm"] = {"min_nm": "600", "max_nm": "600"}
        project["components"] = [{"instance_id": "P", "source_model": {"wavelength_nm": 601.8}}]
        project["numerical_settings"] = {"design_point": {"single_wavelength_rel": 0.005, "multi_order_retarder_rel": 0.1}}
        project["configurations"] = [
            {"configuration_id": "loose"},
            {"configuration_id": "tight", "numerical_settings": {"design_point": {"single_wavelength_rel": 1e-4}}},
            {"configuration_id": "unstated", "numerical_settings": {"design_point": {"single_wavelength_rel": None}}},
        ]
        self.assertEqual(self.fields(project), [("components[0].source_model.wavelength_nm", "P", "M")])
        project["configurations"].pop(1)
        self.assertEqual(self.fields(project), [])
        self.assertEqual(check_intake.design_point_of({"numerical_settings": {"design_point": "x"}}), {})

    def test_configuration_source_models_replace_the_base_sources(self):
        project = self.project()
        project["components"][1]["source_model"]["spectral_lines"].pop()
        project["configurations"] = [
            {"configuration_id": "near", "source_models": [
                {"instance_id": "A", "source_model": {"wavelength_nm": 700.0}}]},
            {"configuration_id": "far", "source_models": []},
        ]
        self.assertEqual(self.fields(project),
                         [("configurations[0].source_models[0].source_model.wavelength_nm", "A", "M")])

    def test_a_configured_project_checks_only_its_configured_states(self):
        project = self.project()
        project["components"][1]["source_model"]["spectral_lines"].pop()
        project["components"][0]["source_model"]["wavelength_nm"] = 700.0
        self.assertEqual([v[1] for v in self.fields(project)], ["A"])
        # Every configuration replaces A, so the engine never runs the base source of A.
        project["configurations"] = [
            {"configuration_id": c, "source_models": [{"instance_id": "A", "source_model": {"wavelength_nm": 600.0}}]}
            for c in ("near", "far")]
        self.assertEqual(self.fields(project), [])
        project["configurations"][1]["source_models"] = []
        self.assertEqual(self.fields(project), [("components[0].source_model.wavelength_nm", "A", "M")])

    def test_a_multi_order_retarder_band_has_the_retarder_tolerance(self):
        project = self.project()
        retarder = {"model_kind": "POLARIZATION_ELEMENT", "retardance_waves": "10.5", "approximations": ["IDEAL"],
                    "valid_band_nm": {"min_nm": "600", "max_nm": "600"}}
        project["optical_models"] = [{"model_id": "W", "model": retarder}]
        project["components"] = [{"instance_id": "P", "source_model": {"wavelength_nm": 600.2}},  # 3.3e-4
                                 {"instance_id": "Q", "source_model": {"wavelength_nm": 600.4}}]  # 6.7e-4
        self.assertEqual([v[1] for v in self.fields(project)], ["Q"])
        project["numerical_settings"] = {"design_point": {"multi_order_retarder_rel": 0.001}}
        self.assertEqual(self.fields(project), [])
        project["numerical_settings"] = {"design_point": {"single_wavelength_rel": 0.0001}}
        self.assertEqual([v[1] for v in self.fields(project)], ["Q"])
        retarder["approximations"] = ["RETARDANCE_INVERSE_WAVELENGTH"]  # zero order: the ordinary tolerance
        self.assertEqual([v[1] for v in self.fields(project)], ["P", "Q"])
        del project["numerical_settings"]
        self.assertEqual(self.fields(project), [])
        retarder["approximations"], retarder["retardance_waves"] = ["IDEAL"], None  # a polarizer
        self.assertEqual(self.fields(project), [])

    def test_design_point_tolerances_the_engine_refuses_match_exactly(self):
        project = self.project()
        project["optical_models"][0]["model"]["valid_band_nm"] = {"min_nm": "600", "max_nm": "600"}
        project["components"] = [{"instance_id": "P", "source_model": {"wavelength_nm": 600.0}},
                                 {"instance_id": "Q", "source_model": {"wavelength_nm": 600.3}}]
        for value, outside in (("0.001", []), (None, []), ("0.0001", ["Q"]), (True, ["Q"]), (1, ["Q"]),
                               (-0.01, ["Q"]), ("wide", ["Q"]), ([0.01], ["Q"]), (float("nan"), ["Q"])):
            with self.subTest(value=value):
                project["numerical_settings"] = {"design_point": {"single_wavelength_rel": value}}
                self.assertEqual([v[1] for v in self.fields(project)], outside)

    def test_check_reports_each_violation_against_the_project_file(self):
        record = SimpleNamespace(record_id="lens-ab0000000009", project_path="records/ab/lens-ab0000000009/project.json",
                                 project_bytes=json.dumps(self.project()).encode())
        found = [item.to_dict() for item in check_intake.check_model_bands(record)]
        self.assertEqual([(item["severity"], item["code"], item["file"], item["field"]) for item in found],
                         [("error", "SOURCE_OUTSIDE_MODEL_BAND", record.project_path,
                           "components[1].source_model.spectral_lines[1].wavelength_nm")])
        self.assertIn("656.4510001 nm", found[0]["message"])
        record.project_bytes = b"[]"
        self.assertEqual(check_intake.check_model_bands(record), [])

    def test_an_air_f_d_or_c_line_is_reported(self):
        """A source wavelength is a vacuum wavelength, so the air F, d and C values are refused (issue #154)."""
        project = self.project()
        project["components"][0]["source_model"]["wavelength_nm"] = 587.5618
        project["components"][1]["source_model"]["spectral_lines"] = [{"wavelength_nm": 486.1327},
                                                                       {"wavelength_nm": 486.266176}]
        project["optical_models"] = []
        project["configurations"] = [{"configuration_id": "red", "source_models": [
            {"instance_id": "A", "source_model": {"wavelength_nm": 656.2725}}]}]
        self.assertEqual([(v["field"], v["line"]) for v in check_intake.air_line_sources(project)],
                         [("components[0].source_model.wavelength_nm", "d"),
                          ("components[1].source_model.spectral_lines[0].wavelength_nm", "F"),
                          ("configurations[0].source_models[0].source_model.wavelength_nm", "C")])
        record = SimpleNamespace(record_id="lens-ab0000000009", project_path="records/ab/lens-ab0000000009/project.json",
                                 project_bytes=json.dumps(project).encode())
        found = [item.to_dict() for item in check_intake.check_model_bands(record)]
        self.assertEqual({(item["severity"], item["code"]) for item in found}, {("error", "SOURCE_AIR_LINE")})
        self.assertEqual(len(found), 3)
        self.assertIn("587.5618 nm, the air d line", found[0]["message"])
        self.assertEqual(check_intake.air_line_sources(self.project()), [])


class SurfaceGeometry(unittest.TestCase):
    """Engine-free checks of declared surfaces: likely conic column slips (#210) and member sag beyond a unit's
    envelope planes (#248)."""

    @staticmethod
    def lens(*surfaces, edge="5"):
        return {"model_kind": "SURFACE_SEQUENCE", "edge_radius_mm": edge, "surfaces": list(surfaces)}

    def test_a_conic_equal_to_an_aspheric_term_or_near_zero_is_suspect(self):
        terms = ["1.5e-5", "-2.25e-8", "3e-11"]
        cases = {"3E-11": "equals aspheric coefficient A8", "-0.0000000225": "equals aspheric coefficient A6",
                 "4e-7": "is nonzero but smaller in magnitude than 0.000001", "-1": None, "0": None, "0.0": None,
                 "0.000001": None, "-2.5e-8": "is nonzero but smaller in magnitude than 0.000001"}
        for conic, reason in cases.items():
            with self.subTest(conic=conic):
                surface = {"surface_id": "S1", "radius_mm": "20", "conic": conic, "aspheric_coefficients": terms}
                project = {"optical_models": [{"model_id": "STOP", "model": {}},
                                              {"model_id": "L1", "model": self.lens(surface)}]}
                found = check_intake.conic_slips(project)
                self.assertEqual([item["reason"] for item in found], [reason] if reason else [])
                if reason:
                    self.assertEqual(found[0]["field"], "optical_models[1].model.surfaces[0].conic")
        self.assertEqual(check_intake.conic_slips({"optical_models": [{"model": self.lens(
            {"surface_id": "S1", "conic": None}, {"surface_id": "S2"}, "text")}]}), [])

    def unit(self, z_min="0", z_max="10", position=4.0, quaternion=(1.0, 0.0, 0.0, 0.0)):
        # A biconcave singlet: S1 at z = position, sag down to -0.25 mm at its edge radius r = 3 mm; S2 2 mm behind it,
        # sag up to +0.25 mm. Its extremes lie at the edges, beyond the 2.5 mm clear radius.
        singlet = self.lens({"surface_id": "S1", "vertex_z_mm": "0", "radius_mm": "-18.125", "clear_radius_mm": "2.5",
                             "edge_radius_mm": "3"},
                            {"surface_id": "S2", "vertex_z_mm": "2", "radius_mm": "18.125", "clear_radius_mm": "2.5",
                             "edge_radius_mm": "3"})
        return {"optical_models": [
            {"model_id": "UNIT", "model": {"model_kind": "COMPOUND", "envelope": {
                "kind": "CYLINDER", "diameter_mm": "8", "z_min_mm": z_min, "z_max_mm": z_max},
                "members": [{"member_id": "L1", "model_id": "SINGLET", "pose": {
                    "position_mm": [0.0, 0.0, position], "quaternion_wxyz": list(quaternion)}}]}},
            {"model_id": "SINGLET", "model": singlet}]}

    def test_member_sag_beyond_an_envelope_plane(self):
        sag = 18.125 - math.sqrt(18.125 ** 2 - 9)  # 0.25 mm, either face at r = 3 mm
        self.assertEqual(check_intake.envelope_overshoots(self.unit()), [])
        # S1 reaches forward to z = 4 - sag at its edge, S2 back to z = 6 + sag.
        front = check_intake.envelope_overshoots(self.unit(z_min=f"{4 - sag + 2e-6:.9f}"))
        self.assertEqual([(i["member_id"], i["surface_id"], i["plane"]) for i in front], [("L1", "S1", "z_min_mm")])
        self.assertAlmostEqual(front[0]["reached_mm"], 4 - sag, places=9)
        self.assertAlmostEqual(front[0]["beyond_mm"], 2e-6, delta=1e-9)
        self.assertEqual(front[0]["field"], "optical_models[0].model.envelope.z_min_mm")
        back = check_intake.envelope_overshoots(self.unit(z_max=f"{6 + sag - 5e-6:.9f}"))
        self.assertEqual([(i["surface_id"], i["plane"]) for i in back], [("S2", "z_max_mm")])
        within = self.unit(z_min=f"{4 - sag + 5e-7:.9f}", z_max=f"{6 + sag - 5e-7:.9f}")
        self.assertEqual(check_intake.envelope_overshoots(within), [])  # inside the engine's 1e-6 mm tolerance
        tilted = self.unit(z_min="4", quaternion=(0.9998477, 0.0, 0.0174524, 0.0))
        self.assertEqual(check_intake.envelope_overshoots(tilted), [])  # not read: a rotated member

    def test_a_rectangular_outline_reaches_its_corner(self):
        # A surface without its own edge reaches the element outline; a rectangle's reaches its corner (#298).
        sag = 18.125 - math.sqrt(18.125 ** 2 - 9)  # 0.25 mm at r = 3 mm, the corner of 2.4 x 1.8 mm half widths
        project = self.unit(z_min=f"{4 - sag + 2e-6:.9f}")
        singlet = project["optical_models"][1]["model"]
        del singlet["edge_radius_mm"]
        singlet["edge_half_widths_mm"] = ["2.4", "1.8"]
        for surface in singlet["surfaces"]:
            del surface["edge_radius_mm"]
        [found] = check_intake.envelope_overshoots(project)
        self.assertEqual((found["surface_id"], found["plane"]), ("S1", "z_min_mm"))
        self.assertAlmostEqual(found["reached_mm"], 4 - sag, places=9)
        self.assertEqual(check_intake.outline_corner({"edge_half_widths_mm": ["3", "4"]}), 5.0)
        self.assertIsNone(check_intake.outline_corner({"edge_half_widths_mm": ["3"]}))
        self.assertIsNone(check_intake.outline_corner({}))

    def test_an_interior_asphere_extreme_is_found(self):
        # z(r) = 1e-3 r^4 - 1e-4 r^6 (A4, A6) peaks at r^2 = 20/3, inside the 3 mm reach; its least value is z(0) = 0.
        surface = {"surface_id": "S1", "vertex_z_mm": "0", "aspheric_coefficients": ["1e-3", "-1e-4"],
                   "clear_radius_mm": "3"}
        low, high = check_intake._sag_extremes(surface, 3.0)
        self.assertAlmostEqual(high, 1e-3 * (20 / 3) ** 2 - 1e-4 * (20 / 3) ** 3, places=14)
        self.assertEqual(low, 0.0)

    def test_findings_name_the_project_file(self):
        project = self.unit(z_min="3.8")
        project["optical_models"][1]["model"]["surfaces"][0]["conic"] = "5e-9"
        record = SimpleNamespace(record_id="lens-ab0000000009", project_path="records/ab/lens-ab0000000009/project.json",
                                 project_bytes=json.dumps(project).encode())
        found = [item.to_dict() for item in check_intake.check_surface_geometry(record)]
        self.assertEqual([(item["severity"], item["code"], item["field"]) for item in found], [
            ("warning", "CONIC_SUSPECT", "optical_models[1].model.surfaces[0].conic"),
            ("error", "MEMBER_SAG_OUTSIDE_ENVELOPE", "optical_models[0].model.envelope.z_min_mm")])
        record.project_bytes = b"[]"
        self.assertEqual(check_intake.check_surface_geometry(record), [])


class StopState(unittest.TestCase):
    """A record may not state a stop that its Project does not declare (#243)."""

    @staticmethod
    def record(state, blocks=False, eligible=False):
        return SimpleNamespace(
            record_id="lens-ab0000000009", file="records/ab/lens-ab0000000009/record.json",
            record={"design": {"aperture_validity": {"state": state, "stop_blocks_light": blocks,
                                                     "eligible_for_stop_dependent_evaluation": eligible}}},
            project_bytes=b"")

    def check(self, record, models):
        record.project_bytes = json.dumps({"optical_models": models}).encode()
        return [item.to_dict() for item in check_intake.check_stop_state(record)]

    def test_a_stop_state_without_a_stop_model_is_an_error(self):
        lens = [{"model_id": "L1", "model": {"model_kind": "SURFACE_SEQUENCE"}}]
        for state, blocks, eligible in (("STOP_BLOCKING", True, True), ("STOP_NOT_BLOCKING", False, False),
                                        ("stop_blocking", True, True), ("NO_STOP", True, False),
                                        ("NO_STOP", False, True)):
            with self.subTest(state=state, blocks=blocks, eligible=eligible):
                found = self.check(self.record(state, blocks, eligible), lens)
                self.assertEqual([(i["severity"], i["code"], i["file"], i["field"]) for i in found],
                                 [("error", "STOP_STATE_WITHOUT_STOP", "records/ab/lens-ab0000000009/record.json",
                                   "design.aperture_validity")])
        self.assertEqual(self.check(self.record("NO_STOP"), lens), [])
        self.assertEqual(self.check(self.record("no_stop"), []), [])

    def test_plate_extent_sets_blocking_independently_of_the_tightest_rim(self):
        model = {"model_kind": "APERTURE_STOP", "opening_radius_mm": "1"}
        for edge, blocking in (("1", False), ("1.01", True)):
            model["edge_radius_mm"] = edge
            expected = "STOP_BLOCKING" if blocking else "STOP_NOT_BLOCKING"
            self.assertEqual(self.check(self.record(expected.lower(), blocking, blocking), [{"model": model}]), [])
            for record in (self.record(expected, not blocking, blocking), self.record("NO_STOP", blocking, blocking),
                           self.record(expected, blocking, not blocking)):
                [finding] = self.check(record, [{"model": model}])
                self.assertEqual(finding["code"], "STOP_PLATE_STATE_MISMATCH")

    def test_solved_opening_matches_project_and_does_not_claim_a_source_diameter(self):
        models = [{"model": {"model_kind": "APERTURE_STOP", "opening_radius_mm": "1.5", "edge_radius_mm": "2"}}]
        record = self.record("STOP_BLOCKING", True, True)
        diameter = {"basis": "SOURCE_STATED", "value": 3}
        aperture = {"stop_opening_diameter_mm": diameter}
        record.record["aperture"] = aperture
        self.assertEqual(self.check(record, models), [])
        record.record["approximations"] = [{"code": "STOP_FROM_DERIVED_APERTURE"}]
        [finding] = self.check(record, models)
        self.assertEqual(finding["code"], "SOLVED_STOP_SOURCE_STATED")
        record.record["configurations"] = [{"aperture": record.record.pop("aperture")}]
        diameter.update(basis="DERIVED", value=3.2)
        [finding] = self.check(record, models)
        self.assertEqual(finding["code"], "SOLVED_STOP_DIAMETER_MISMATCH")
        self.assertEqual(finding["field"], "configurations[0].aperture.stop_opening_diameter_mm")
        diameter["value"] = 3.0
        self.assertEqual(self.check(record, models), [])

    def test_a_declared_stop_or_an_unreadable_input_is_not_reported(self):
        stop = [{"model_id": "STOP", "model": {"model_kind": "APERTURE_STOP", "opening_radius_mm": "1",
                                               "edge_radius_mm": "1"}}]
        self.assertEqual(self.check(self.record("STOP_NOT_BLOCKING"), stop), [])
        record = self.record("STOP_BLOCKING", True, True)
        record.project_bytes = b"not json"
        self.assertEqual(check_intake.check_stop_state(record), [])
        record.record = {"design": {}}
        self.assertEqual(self.check(record, []), [])


class SolidsFindings(unittest.TestCase):
    """The report sets the checked engine's optical-solids findings beside the stored ones (#249)."""

    def test_keys_are_distinct_sorted_and_ignore_messages(self):
        issues = [{"code": "EDGE_THICKNESS_IMPLAUSIBLE", "member_id": "L4", "surface_id": "S2", "other_surface_id": "S3",
                   "message": "a", "value_mm": 1.0},
                  {"code": "EDGE_THICKNESS_IMPLAUSIBLE", "member_id": "L1", "surface_id": "S2", "other_surface_id": "S3",
                   "message": "b"},
                  {"code": "EDGE_THICKNESS_IMPLAUSIBLE", "member_id": "L4", "surface_id": "S2", "other_surface_id": "S3",
                   "message": "c"},
                  {"code": "OTHER"}, "not an issue"]
        self.assertEqual(check_intake.solids_finding_keys(issues), [
            ["EDGE_THICKNESS_IMPLAUSIBLE", None, "L1", "S2", None, None, "S3"],
            ["EDGE_THICKNESS_IMPLAUSIBLE", None, "L4", "S2", None, None, "S3"],
            ["OTHER", None, None, None, None, None, None]])
        self.assertEqual(check_intake.solids_finding_keys(None), [])

    def test_distinguish_legacy_locations_from_actual_differences(self):
        key = check_intake.solids_finding_keys
        compare = check_intake.compare_solids
        issue = {"code": "EDGE_THICKNESS_IMPLAUSIBLE", "member_id": "L1", "surface_id": "S2"}
        one, two = (dict(issue, instance_id=name) for name in ("A", "B"))
        actual = key([one, two])
        self.assertEqual(len(actual), 2)
        self.assertEqual(compare(key([one, two]), actual * 2), "MATCH")
        self.assertEqual(compare(key([one]), actual), "DIFFER")
        self.assertEqual(compare(key([issue]), actual), "LOCATION_UNCONFIRMED")
        self.assertEqual(compare(key([{"code": issue["code"]}]), actual), "LOCATION_UNCONFIRMED")
        self.assertEqual(compare(key([dict(issue, member_id="L2")]), actual), "DIFFER")
        self.assertEqual(compare(key([issue]), []), "DIFFER")
        self.assertEqual(compare([], actual), "DIFFER")

    def test_snapshot_is_bound_to_project_bytes_and_checks_each_configuration(self):
        rid = "lens-ab0000000001"
        issue = {"code": "EDGE_THICKNESS_IMPLAUSIBLE", "instance_id": "A", "member_id": "L1"}
        baseline = {"record_revision": 2, "project_sha256": "1" * 64, "configurations": [
            {"configuration_id": "Wide", "issues": [issue]}, {"configuration_id": "Near", "issues": []},
        ]}
        snapshot = {"schema": "opensci.lens.solids_snapshot", "schema_version": "1.0", "engine_version": "0.19.0",
                    "engine_commit": "a" * 40, "observations": {rid: baseline}}
        project = {"record_id": rid, "project_sha256": baseline["project_sha256"],
                   "solids_comparison": "DIFFER", "solids_findings_differ": True, "configurations": [
                       {"configuration_id": "Near", "solids_findings": []},
                       {"configuration_id": "Wide", "solids_findings": check_intake.solids_finding_keys([issue])},
                   ]}
        matched = copy.deepcopy(project)
        different = copy.deepcopy(project)
        near, wide = different["configurations"]
        near["solids_findings"], wide["solids_findings"] = wide["solids_findings"], near["solids_findings"]
        changed = dict(project, project_sha256="2" * 64)
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "maintenance" / "solids.json"
            path.parent.mkdir()
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            check_intake.compare_solids_snapshot(Path(scratch), [matched, different, changed])
        self.assertEqual(matched["historical_solids_comparison"], "DIFFER")
        self.assertEqual(matched["solids_reference"]["engine_commit"], "a" * 40)
        self.assertEqual(matched["solids_comparison"], "MATCH")
        self.assertFalse(matched["solids_findings_differ"])
        self.assertTrue(different["solids_findings_differ"])
        self.assertNotIn("solids_reference", changed)
        self.assertTrue(changed["solids_findings_differ"])


class ShardedRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.root = root = Path(scratch.name)
        corpus = SynthCorpus(root)

        def unknown_term(record):
            record["design"]["structure_tags"] = ["not-a-vocabulary-term"]

        for name, radius in (("lens-ab0000000003", "10"), ("lens-ab0000000004", "9"), ("lens-ab0000000005", "8"), ("lens-ab0000000006", "7")):
            corpus.add(name, project=axial_project(radius), with_evidence=False)
        corpus.add("lens-ab0000000007", project=minimal_project(), with_evidence=False, mutate=unknown_term)
        corpus.add("lens-ab0000000008", project=minimal_project(), with_evidence=False)
        orphan = root / "records" / "ab" / "lens-abfffffffffe"
        orphan.mkdir()
        (orphan / "project.json").write_text("{}", encoding="utf-8")
        cls.serial = check_intake.run(root, None)
        cls.shards = [check_intake.run(root, None, shard=(index, 3)) for index in (1, 2, 3)]

    def test_serial_report_covers_the_fixture(self):
        codes = {item["code"] for item in self.serial["findings"]}
        self.assertLessEqual({"DUPLICATE_PROJECT", "UNKNOWN_TERM", "ORPHAN_PROJECT", "PROJECT_REFUSED"}, codes)
        self.assertEqual(self.serial["projects_checked"], 6)
        self.assertEqual(self.serial["selection"], {"full_sweep": "no comparison base", "records": 6})
        self.assertTrue(any(c.get("paraxial_aperture", {}).get("samples")
                            for p in self.serial["projects"] for c in p["configurations"]))
        for project in self.serial["projects"]:
            if "engine_error" not in project:
                self.assertEqual(project["solids_comparison"], "NOT_RECORDED")
                self.assertIsNone(project["solids_findings_differ"])
                self.assertIsInstance(project["stored_solids_findings"], list)

    def test_corpus_level_findings_appear_in_exactly_one_shard(self):
        corpus = load_corpus(self.root)
        corpus_level = [f.to_dict() for f in corpus.findings]
        self.assertTrue(corpus_level)
        for item in corpus_level:
            owners = [shard["shard"]["index"] for shard in self.shards for other in shard["findings"] if other == item]
            self.assertEqual(owners, [check_intake.CORPUS_SHARD], item)
        duplicates = [item for item in self.serial["findings"] if item["code"] == "DUPLICATE_PROJECT"]
        self.assertEqual(len(duplicates), 2)
        for item in duplicates:
            self.assertEqual(sum(other == item for shard in self.shards for other in shard["findings"]), 1)
        self.assertEqual(sum(len(shard["findings"]) for shard in self.shards), len(self.serial["findings"]))
        owned = [record_id for shard in self.shards for record_id in shard["shard"]["records"]]
        self.assertEqual(sorted(owned), sorted(project["record_id"] for project in self.serial["projects"]))

    def test_merged_shards_and_parallel_run_reproduce_the_serial_report(self):
        expected = json.dumps(self.serial, indent=2)
        self.assertEqual(json.dumps(check_intake.merge_reports(self.shards[::-1]), indent=2), expected)
        self.assertEqual(json.dumps(check_intake.run(self.root, None, jobs=3), indent=2), expected)

    def test_shard_without_selected_records_does_no_native_work(self):
        with mock.patch.object(check_intake, "check_native", side_effect=AssertionError("engine called")):
            reports = [check_intake.run(self.root, {"CONTRIBUTING.md"}, shard=(index, 2), jobs=4) for index in (1, 2)]
        for report in reports:
            self.assertEqual((report["projects_checked"], report["shard"]["records"]), (0, []))
        self.assertEqual([any(item["code"] == "ORPHAN_PROJECT" for item in report["findings"]) for report in reports],
                         [True, False])
        self.assertEqual(check_intake.merge_reports(reports), check_intake.run(self.root, {"CONTRIBUTING.md"}))

    @unittest.skipIf(COMMAND_ENGINE, COMMAND_ENGINE)
    def test_command_line_shards_merge_to_the_serial_report_bytes(self):
        with tempfile.TemporaryDirectory() as scratch:
            out = Path(scratch)
            env = {**os.environ, "PYTHONPATH": str(REPOSITORY / "src")}

            def check(*args):
                return subprocess.run([sys.executable, str(CHECK_SCRIPT), "--corpus", str(self.root), *args],
                                      capture_output=True, text=True, env=env)

            serial = check("--output", str(out / "serial.json"))
            shards = [check("--shard", f"{index}/2", "--jobs", "2", "--output", str(out / f"shard-{index}.json"))
                      for index in (1, 2)]
            merged = check("--merge", str(out / "shard-2.json"), str(out / "shard-1.json"),
                           "--output", str(out / "merged.json"))
            incomplete = check("--merge", str(out / "shard-1.json"))
            self.assertEqual(serial.returncode, 1, serial.stderr)
            self.assertEqual([run.returncode for run in shards], [1, 1])
            self.assertEqual(merged.returncode, 1, merged.stderr)
            self.assertEqual((out / "merged.json").read_bytes(), (out / "serial.json").read_bytes())
            self.assertEqual(merged.stdout, serial.stdout)
            self.assertEqual(incomplete.returncode, 2)
            self.assertIn("expected shards 1..2", incomplete.stderr)


INIT_TEXT = '"""Package."""\n\n__version__ = "0.2.0"\n\n__all__ = ["__version__"]\n'


class IntakePlan(unittest.TestCase):
    """The plan of `intake.yml`: which records a change selects, how many shards and whether unit tests run."""

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = root = Path(scratch.name)
        self.corpus = SynthCorpus(root)
        for name in ("lens-ab0000000009", "lens-ab000000000a", "lens-ab000000000b"):
            self.corpus.add(name, with_evidence=False)
        for name, text in {
            "AGENTS.md": "# Agents\n", "docs/GUIDE.md": "Guide.\n", "licenses/Example-MIT.txt": "MIT\n",
            check_intake.PACKAGE_INIT: INIT_TEXT, "src/os_optics_lens/query.py": "",
            "scripts/check_intake.py": "", ".github/workflows/intake.yml": "",
            "tests/test_contribution_check.py": "", "tests/test_build_foundation.py": "",
            "acceptance/mirrorless-18mm.json": "{}\n", "docs/notices/Example.txt": "MIT\n",
        }.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        self.git("init", "-q")
        self.commit("base")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Lens", "-c", "user.email=lens@example.org",
                               *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def append(self, path, text="Changed.\n"):
        with (self.root / path).open("a", encoding="utf-8") as handle:
            handle.write(text)

    def plan(self, base="HEAD"):
        return check_intake.plan(self.root, check_intake.changed_paths(self.root, base), base)

    def assertPlan(self, result, **expected):
        self.assertEqual({key: result[key] for key in expected}, expected, result)

    def test_shard_count(self):
        cases = {(0, False): 0, (0, True): 1, (1, False): 1, (240, False): 1, (241, False): 2, (2806, True): 12}
        for (selected, corpus_level), shards in cases.items():
            self.assertEqual(check_intake.shard_count(selected, corpus_level), shards, (selected, corpus_level))

    def test_prose_change_starts_no_job(self):
        self.append("AGENTS.md")
        self.append("docs/GUIDE.md")
        result = self.plan()
        self.assertEqual(set(result), {"base", "full_sweep", "corpus_records", "records", "corpus_check",
                                       "records_per_shard", "shards", "matrix", "unit", "unit_reason"})
        self.assertPlan(result, base=self.git("rev-parse", "HEAD"), full_sweep=None, corpus_records=3, records=0,
                        corpus_check=False, shards=0, matrix=[], unit=False, unit_reason=None)

    def test_record_changes_select_their_records_across_commits(self):
        record = json.loads((self.root / "records/ab/lens-ab0000000009/record.json").read_text(encoding="utf-8"))
        record["title"] = "Revised prescription"
        self.corpus.rewrite("lens-ab0000000009", record)
        self.assertPlan(self.plan(), records=1, corpus_check=True, shards=1, matrix=[1], unit=False)
        self.commit("modify plan-a")
        self.corpus.add("lens-ab000000000c", with_evidence=False)
        self.commit("add plan-d")
        self.assertPlan(self.plan("HEAD~1"), corpus_records=4, records=1, shards=1)
        self.assertPlan(self.plan("HEAD~2"), records=2, shards=1, full_sweep=None)

    def test_a_branch_behind_its_base_is_compared_from_the_merge_base(self):
        # Files the base changed after the branch point are not the branch's change (#303).
        self.git("branch", "work")
        self.append("scripts/check_intake.py", "# moved on main\n")
        self.commit("main changes the checker")
        main = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "work")
        record = json.loads((self.root / "records/ab/lens-ab0000000009/record.json").read_text(encoding="utf-8"))
        record["title"] = "Revised prescription"
        self.corpus.rewrite("lens-ab0000000009", record)
        self.commit("revise one record")
        branch_point = self.git("merge-base", main, "HEAD")
        self.assertEqual(check_intake.comparison_commit(self.root, main), branch_point)
        self.assertNotIn("scripts/check_intake.py", check_intake.changed_paths(self.root, main))
        self.assertPlan(self.plan(main), base=branch_point, full_sweep=None, records=1, unit=False)
        self.assertIsNone(check_intake.base_text(self.root, main, "src/os_optics_lens/missing.py"))
        self.assertEqual(check_intake.base_text(self.root, main, "scripts/check_intake.py"), "")

    def test_deleted_record_runs_the_corpus_level_shard(self):
        self.git("rm", "-q", "-r", "records/ab/lens-ab000000000a")
        self.assertPlan(self.plan(), corpus_records=2, records=0, corpus_check=True, shards=1, matrix=[1], unit=False)

    def test_renamed_record_selects_the_new_directory(self):
        self.git("mv", "records/ab/lens-ab000000000b", "records/ab/lens-ab000000000d")
        self.corpus.add("lens-ab000000000d", with_evidence=False)  # the record ID follows its directory
        self.commit("rename plan-c")
        self.assertIn("records/ab/lens-ab000000000d/project.json", check_intake.changed_paths(self.root, "HEAD~1"))
        self.assertPlan(self.plan("HEAD~1"), corpus_records=3, records=1, corpus_check=True, shards=1)

    def test_license_changes_run_the_corpus_level_shard(self):
        for path in ("licenses/Example-MIT.txt", "LICENSE", ".gitattributes"):
            self.git("reset", "-q", "--hard")
            self.append(path)
            self.git("add", "--", path)  # a new file is compared once staged
            self.assertPlan(self.plan(), records=0, corpus_check=True, shards=1, unit=False)

    def test_source_edits_run_validation(self):
        path = self.root / "maintenance/provenance/ab/lens-ab0000000009.json"
        path.write_text('{"type":"paper","reference":"Example optics paper"}', encoding="utf-8")
        self.assertTrue(self.plan()["corpus_check"])

    def test_checker_changes_sweep_and_run_unit_tests(self):
        for path in ("scripts/check_intake.py", ".github/workflows/intake.yml"):
            self.git("checkout", "-q", "--", ".")
            self.append(path, "# changed\n")
            self.assertPlan(self.plan(), full_sweep=f"{path} changed", records=3, corpus_check=True,
                            shards=1, unit=True)
        self.assertEqual(check_intake.plan(self.root, None, None)["full_sweep"], "no comparison base")

    def test_unit_tests_follow_their_inputs(self):
        for path in ("tests/test_contribution_check.py", "tests/test_build_foundation.py",
                     "acceptance/mirrorless-18mm.json", "src/os_optics_lens/query.py"):
            self.git("checkout", "-q", "--", ".")
            self.append(path, "# changed\n")
            self.assertPlan(self.plan(), full_sweep=None, shards=0, unit=True, unit_reason=f"{path} changed")

    def test_version_only_package_init_change_does_not_sweep(self):
        init = self.root / check_intake.PACKAGE_INIT
        init.write_text(INIT_TEXT.replace('"0.2.0"', '"0.3.0"'), encoding="utf-8")
        self.assertPlan(self.plan(), full_sweep=None, records=0, shards=0, unit=False)
        self.assertIsNotNone(check_intake.full_sweep_reason({check_intake.PACKAGE_INIT}, self.root, None))
        init.write_text(INIT_TEXT.replace('"0.2.0"', '"0.3.0"') + "import os\n", encoding="utf-8")
        result = self.plan()
        self.assertIn(check_intake.PACKAGE_INIT, result["full_sweep"])
        self.assertPlan(result, records=3, unit=True)

    def test_version_only_comparison(self):
        same = check_intake.version_only
        self.assertTrue(same(INIT_TEXT, INIT_TEXT.replace('"0.2.0"', '"1.0.0"') + "# comment\n"))
        self.assertFalse(same(INIT_TEXT, INIT_TEXT.replace('"Package."', '"Other."')))
        # Only the assigned string may change: not its removal, a second or computed value, or an annotation.
        self.assertFalse(same(INIT_TEXT, INIT_TEXT.replace('__version__ = "0.2.0"', "")))
        self.assertFalse(same(INIT_TEXT.replace('__version__ = "0.2.0"', ""), INIT_TEXT))
        self.assertFalse(same(INIT_TEXT, INIT_TEXT + '__version__ = "0.3.0"\n'))
        self.assertFalse(same(INIT_TEXT, INIT_TEXT.replace('"0.2.0"', 'str(0.3)')))
        self.assertFalse(same(INIT_TEXT, INIT_TEXT.replace('__version__ = "0.2.0"', '__version__: str = "0.3.0"')))
        self.assertFalse(same(INIT_TEXT, INIT_TEXT.replace("__version__ =", "version =")))
        self.assertFalse(same(INIT_TEXT, INIT_TEXT + "(\n"))
        self.assertFalse(same(None, INIT_TEXT))

    @unittest.skipIf(COMMAND_ENGINE, COMMAND_ENGINE)
    def test_command_line_plan(self):
        self.append("records/ab/lens-ab0000000009/record.json", "\n")
        output = self.root.parent / f"{self.root.name}-plan.json"
        self.addCleanup(output.unlink, missing_ok=True)
        env = {**os.environ, "PYTHONPATH": str(REPOSITORY / "src")}

        def check(*args):
            return subprocess.run([sys.executable, str(CHECK_SCRIPT), "--corpus", str(self.root), *args],
                                  capture_output=True, text=True, env=env)

        planned = check("--plan", "--base", "HEAD", "--output", str(output))
        self.assertEqual(planned.returncode, 0, planned.stderr)
        self.assertIn("1 record selected, 1 shard", planned.stdout)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), self.plan())
        for extra in (["--shard", "1/2"], ["--merge", str(output)]):
            refused = check("--plan", *extra)
            self.assertEqual(refused.returncode, 2, extra)


if __name__ == "__main__":
    unittest.main()
