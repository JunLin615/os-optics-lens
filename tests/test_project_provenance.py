"""Exercise opt-in provenance and supporting calculations on the committed Projects."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from os_optics_lens.build import build_index  # noqa: E402
from os_optics_lens.canonical import lf  # noqa: E402
from os_optics_lens.store import open_index  # noqa: E402

DISTAGON = "lens-453e2ecf2f80"
PRIME = "lens-7e9f65398c44"
P2B = "lens-6d2d03b5ab3c"
EFL = "first_order.effective_focal_length_mm"
BFL = "first_order.back_focal_length_mm"
ILLUMINATION = "performance.relative_illumination"


class ProjectProvenanceCli(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        work = tempfile.TemporaryDirectory(prefix="os-optics-lens-provenance-")
        cls.addClassCleanup(work.cleanup)
        cls.index = Path(work.name) / "production.sqlite"
        build_index(ROOT, cls.index)

    def cli(self, *args: str, request: dict | None = None) -> dict:
        proc = subprocess.run(
            [sys.executable, "-m", "os_optics_lens", "--index", str(self.index), *args],
            input=json.dumps(request).encode() if request is not None else b"",
            env=dict(os.environ, PYTHONPATH=str(SRC)), cwd=self.index.parent,
            capture_output=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)["result"]

    def test_prism_spectrometer_search_and_handoff(self) -> None:
        rid = "lens-40c66e1b8f9a"
        [candidate] = self.cli("search", "-", request={
            "mode": "specification",
            "filters": {"record_ids": [rid], "facets": {
                "design_type": ["spectrometer"], "structure": ["prism_based"],
                "function": ["spectral_dispersion"], "application": ["spectroscopy"],
            }},
            "constraints": [{"fact": "aperture.slit_width_mm", "op": "lte", "value": 0.025}],
        })["candidates"]
        self.assertEqual(candidate["outcome"], "MATCH")
        self.assertNotIn("original_reference", candidate)
        exported = self.index.parent / "spectrometer.json"
        self.cli("project", rid, "--out", str(exported))
        checkout = (ROOT / "records" / "40" / rid / "project.json").read_bytes()
        self.assertEqual(exported.read_bytes(), lf(checkout))
        self.assertEqual(self.cli("inspect", rid, "--provenance")["provenance"]["type"], "self_built")

    def test_miniature_objective_cites_its_original_prescription_table(self) -> None:
        record_id = "lens-a47c3c455333"
        citation = self.cli("inspect", record_id)["original_reference"]
        self.assertEqual(citation["type"], "paper")
        self.assertIn("Chen Liang", citation["reference"])
        self.assertIn("Design of miniature microscope objective optics for biomedical imaging", citation["reference"])
        self.assertIn("https://hdl.handle.net/10150/280105", citation["reference"])
        self.assertEqual(citation["locator"],
                         "Section 4.4.2, Table 7 and Figure 36, p. 100 (miniature microscope array objective).")
        self.assertEqual(self.cli("inspect", record_id, "--provenance")["provenance"], citation)

    def test_every_record_has_one_of_the_four_original_source_types(self) -> None:
        self.assertFalse((ROOT / "maintenance" / "source-exceptions.json").exists())
        allowed = {"self_built", "patent", "paper", "textbook"}
        with open_index(self.index) as index:
            records = list(index.iter_records())
            self.assertEqual(len(records), index.record_count)
            for record in records:
                record_id = record["record_id"]
                path = ROOT / "maintenance" / "provenance" / record_id[5:7] / f"{record_id}.json"
                source = json.loads(path.read_bytes())
                self.assertIn(source["type"], allowed, record_id)
                self.assertTrue(source["reference"].strip(), record_id)
                self.assertEqual(index.original_source(record["record_pk"]), source, record_id)

    def test_optical_search_through_handoff_has_only_the_primary_reference(self) -> None:
        facets = self.cli("facets", "--record-id", DISTAGON)["facets"]
        self.assertNotIn("collection", facets)
        self.assertNotIn("source_lens_type", facets)
        inspected = self.cli("inspect", DISTAGON)
        self.assertEqual(inspected["title"], "Distagon 60 mm f/5.6")
        self.assertEqual(set(inspected["next"]), {"fields", "evidence", "prescription", "project"})
        citation = inspected["original_reference"]
        self.assertEqual(citation["type"], "patent")
        self.assertIn("CH321571", citation["reference"])
        self.assertLessEqual(set(citation), {"type", "reference", "locator"})
        outputs = [facets, inspected, self.cli("compare", DISTAGON, "--fields", EFL),
                   self.cli("project", DISTAGON)]
        keys = {"record_id", "revision", "title", "family", "configuration_id", "outcome",
                "counts", "constraints", "shortfalls", "unknowns", "facts", "rank", "original_reference"}
        for detail in ("compact", "full"):
            [candidate] = self.cli("search", "-", request={
                "mode": "specification", "detail": detail, "filters": {"record_ids": [DISTAGON]},
                "constraints": [{"fact": EFL, "op": "gt", "value": 0}],
            })["candidates"]
            self.assertEqual(set(candidate), keys)
            self.assertEqual(candidate["title"], inspected["title"])
            self.assertEqual(candidate["original_reference"], citation)
            self.assertEqual(candidate["outcome"], "MATCH")
            outputs.append(candidate)
        for result in outputs:
            text = json.dumps({k: v for k, v in result.items() if k != "original_reference"}).lower()
            for forbidden in ("collection", "provenance", "lens-designs",
                              "attribution", "redistribution", "licenses/"):
                self.assertNotIn(forbidden, text)

        exported = self.index.parent / "distagon.json"
        self.cli("project", DISTAGON, "--out", str(exported))
        payload = exported.read_text(encoding="utf-8").lower()
        for forbidden in ("ch321571", "zeiss", "lens-designs"):
            self.assertNotIn(forbidden, payload)
        self.assertTrue(json.loads(payload)["optical_models"])

    def test_explicit_inspection_returns_the_original_reference(self) -> None:
        source = self.cli("inspect", DISTAGON, "--provenance")["provenance"]
        compact = {key: source[key] for key in ("type", "reference", "locator")}
        self.assertEqual(compact, self.cli("inspect", DISTAGON)["original_reference"])
        self.assertEqual(source["type"], "patent")
        self.assertEqual(source["reference"], "CH321571")
        self.assertEqual(source["locator"], "Example 1")
        self.assertLessEqual(set(source), {"type", "reference", "locator", "title", "assignee",
                                           "publication_date", "priority_date"})

        record_id = "lens-00219ae7141e"
        ordinary = self.cli("inspect", record_id)["original_reference"]
        publication = self.cli("inspect", record_id, "--provenance")["provenance"]
        self.assertEqual(ordinary["reference"], "US20250208379A1")
        [candidate] = self.cli("search", "-", request={
            "mode": "starting_point", "filters": {"record_ids": [record_id]},
        })["candidates"]
        self.assertEqual(candidate["original_reference"], ordinary)
        self.assertNotIn("title", ordinary)
        self.assertEqual(set(ordinary), {"type", "reference", "locator"})
        self.assertEqual(publication["title"], "Large aperture ratio ultra wide angle lens")
        self.assertEqual(publication["assignee"], "Sigma Corporation")
        self.assertEqual(publication["publication_date"], "2025-06-26")
        self.assertEqual(publication["priority_date"], "2023-12-22")

        self.assertNotIn("original_reference", self.cli("inspect", P2B))
        study = self.cli("inspect", P2B, "--provenance")["provenance"]
        self.assertEqual(study["type"], "self_built")
        self.assertEqual(study["reference"], "OpenSci")
        self.assertIn("WO2020213337A1", study["locator"])
        self.assertEqual(set(study), {"type", "reference", "locator"})

    def test_inspect_and_handoff_keep_project_facts_and_configurations(self) -> None:
        inspected = self.cli("inspect", PRIME, "--sections", "first_order,spectrum", "--fields", EFL)
        self.assertEqual(inspected["fields"][EFL]["basis_class"], "ENGINE_COMPUTED")
        self.assertNotIn("checks", inspected["fields"][EFL])
        self.assertNotIn("engine_check", inspected["sections"]["first_order"])
        self.assertNotIn("sampling_wavelengths_air_nm", inspected["sections"]["spectrum"])

        project = self.cli("project", PRIME)
        self.assertEqual(project["configurations"], inspected["configurations"])
        self.assertEqual(project["sha256"], inspected["native_project"]["sha256"])
        self.assertEqual(project["revision"], inspected["revision"])
        for key in ("license", "attribution", "provenance"):
            self.assertNotIn(key, project)

    def test_paraxial_summaries_include_the_project_wavelength(self) -> None:
        request = {"mode": "starting_point", "filters": {"record_ids": [PRIME]}, "fields": [EFL, BFL]}
        [candidate] = self.cli("search", "-", request=request)["candidates"]
        compared = self.cli("compare", PRIME, "lens-2fd04ee9c066", "--fields", f"{EFL},{BFL}")
        for row in compared["rows"]:
            fact = candidate["facts"][row["fact"]]
            wavelength = fact["conditions"]["wavelength_nm"]
            self.assertGreater(wavelength, 0)
            self.assertEqual(row["values"][0]["conditions"]["wavelength_nm"], wavelength)

    def test_calculation_reference_availability_and_explicit_selection(self) -> None:
        inspected = self.cli("inspect", P2B, "--fields", ILLUMINATION, "--sections", "analysis_evidence",
                             "--evidence", "back_focus")
        self.assertNotIn("source", inspected["fields"][ILLUMINATION])
        self.assertNotIn("source", inspected["fields"][ILLUMINATION]["value"])
        self.assertNotIn("source", inspected["sections"]["analysis_evidence"]["tolerance"]["mtf_gate"])
        [document] = inspected["evidence_sections"].values()
        self.assertIn("value_mm", document["sections"]["back_focus"])
        self.assertIn("RESOLVED", {ref["status"] for ref in inspected["evidence"]["refs"]})

    def test_search_checks_source_explicitly_without_matching_reference_contents(self) -> None:
        request = {
            "mode": "specification", "filters": {"record_ids": [P2B]}, "detail": "full",
            "include": ["MATCH", "UNCONFIRMED", "DOES_NOT_MATCH"],
            "constraints": [
                {"id": "fact", "fact": ILLUMINATION, "op": "gt", "value": 0},
                {"id": "support", "fact": ILLUMINATION, "op": "has_source"},
                {"id": "nested_support", "scope": ["analysis_evidence", "tolerance"],
                 "predicates": [{"path": "mtf_gate.source", "op": "has_source", "value": True}]},
                {"id": "reference_member", "fact": ILLUMINATION, "path": "source.section",
                 "op": "ne", "value": "arbitrary"},
                {"id": "reference_selector", "fact": ILLUMINATION, "op": "gt", "value": 0,
                 "select": {"source": {}}},
            ],
        }
        [candidate] = self.cli("search", "-", request=request)["candidates"]
        constraints = candidate["constraints"]
        self.assertEqual(constraints["fact"]["outcome"], "MATCH")
        self.assertNotIn("source", constraints["fact"]["fact"])
        self.assertEqual(constraints["support"]["fact"]["source"]["status"], "RESOLVED")
        self.assertEqual(constraints["nested_support"]["outcome"], "MATCH")
        for key in ("reference_member", "reference_selector"):
            self.assertEqual(constraints[key]["outcome"], "UNCONFIRMED")
            self.assertEqual(constraints[key]["reason"], "COMPARISON_ONLY")
