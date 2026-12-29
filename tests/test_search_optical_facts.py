"""Real queries across the committed corpus (section 9 `test_search_optical_facts`).

Expected values are derived from the committed records, so new series do not require edits here.
"""

from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from os_optics_lens import output, query
from os_optics_lens.build import build_index
from os_optics_lens.canonical import lf
from os_optics_lens.store import open_index

ROOT = Path(__file__).resolve().parents[1]
EFL = "first_order.effective_focal_length_mm"

_TMP: tempfile.TemporaryDirectory | None = None
INDEX = None


def setUpModule() -> None:
    global _TMP, INDEX
    _TMP = tempfile.TemporaryDirectory()
    build_index(ROOT, Path(_TMP.name) / "index.sqlite")
    INDEX = open_index(Path(_TMP.name) / "index.sqlite")


def tearDownModule() -> None:
    if INDEX is not None:
        INDEX.close()
    if _TMP is not None:
        _TMP.cleanup()


def camera_sample() -> list[dict]:
    """A bounded sample of single-configuration camera records with paraxial results."""
    sample = []
    for path in sorted((ROOT / "records").glob("*/*/record.json")):
        record = json.loads(lf(path.read_bytes()).decode("utf-8"))
        if (not record.get("configurations") and record["design"].get("lens_type") in {"camera", "camera_lens"}
                and isinstance(record.get("first_order", {}).get("engine_check", {}).get("effective_focal_length_mm"),
                               (int, float))):
            sample.append(record)
            if len(sample) == 40:
                break
    return sample


def wire(response: dict) -> bytes:
    data = output.serialize(response)
    assert response["bounds"]["output_bytes"] == len(data)
    assert len(data) <= response["bounds"]["max_output_bytes"]
    return data


class Discovery(unittest.TestCase):
    def test_design_scope_counts(self) -> None:
        records = camera_sample()
        self.assertGreater(len(records), 1)
        expected = Counter(record["design"]["design_scope"].lower() for record in records)
        result = query.facets(INDEX, {"record_ids": [r["record_id"] for r in records]},
                              ["design_scope"], limit_per_facet=len(expected))["result"]
        self.assertEqual(result["records"], len(records))
        self.assertEqual(result["facets"]["design_scope"]["more"], 0)
        self.assertEqual(dict(result["facets"]["design_scope"]["values"]), dict(expected))

    def test_fields_cover_every_record(self) -> None:
        result = query.fields(INDEX, {"record_ids": [r["record_id"] for r in camera_sample()]}, limit=500)["result"]
        efl = result["fields"][EFL]
        self.assertEqual(efl["records"], len(camera_sample()))
        values = [r["first_order"]["engine_check"]["effective_focal_length_mm"] for r in camera_sample()]
        self.assertEqual((efl["min"], efl["max"]), (min(values), max(values)))
        self.assertEqual(efl["unit"], "mm")


class Searches(unittest.TestCase):
    def test_microscope_starting_point_is_explainable(self) -> None:
        request = {"mode": "starting_point", "filters": {"facets": {"design_type": ["microscope_objective"]}},
                   "targets": [{"fact": "aperture.object_numerical_aperture", "target": 0.5, "tolerance": 0.1}],
                   "preferences": [{"fact": "first_order.total_track_mm", "direction": "ascending"}],
                   "limit": 50, "max_output_bytes": 262144}
        response = query.search(INDEX, request)
        wire(response)
        candidates = list(response["result"]["candidates"])
        listed = response["result"]["total"]["listed"]
        while cursor := response["result"]["page"]["next_cursor"]:
            response = query.search(INDEX, dict(request, cursor=cursor))
            wire(response)
            candidates.extend(response["result"]["candidates"])
        self.assertEqual(len(candidates), listed)
        self.assertTrue(candidates)
        keys = [c["rank"]["key"] for c in candidates]
        comparable = [(k[0], k[1], k[2], k[3], tuple(k[4]) if k[4][1] is not None else (1, 0.0), k[5]) for k in keys]
        self.assertEqual(comparable, sorted(comparable))
        for candidate in candidates:
            self.assertTrue(candidate["rank"]["explanation"])
            reasons = {u.get("target") or u.get("preference"): u["reason"] for u in candidate["unknowns"]}
            if candidate["shortfalls"]:
                deviation = candidate["shortfalls"][0]
                self.assertAlmostEqual(deviation["normalized"], abs(deviation["value"] - 0.5) / 0.1, places=9)
            else:
                rid = candidate["record_id"]
                record = json.loads((ROOT / "records" / rid[5:7] / rid / "record.json").read_bytes())
                if "object_numerical_aperture" in record.get("aperture", {}):
                    self.assertFalse(record["design"]["aperture_validity"]["stop_blocks_light"])
                    self.assertEqual(reasons.get("t0"), "STOP_NOT_ELIGIBLE")
                else:
                    self.assertEqual(reasons.get("t0"), "FACT_MISSING")

    def test_endoscope_specification(self) -> None:
        objective, clipped = "lens-b43b78066318", "lens-48310b6c8b54"
        request = {"mode": "specification",
                   "filters": {"facets": {"application": ["endoscopy"]}, "record_ids": [objective, clipped]},
                   "constraints": [{"fact": "field.half_field_deg", "op": "gte", "value": 40}],
                   "include": ["MATCH", "UNCONFIRMED", "DOES_NOT_MATCH"], "limit": 50}
        result = query.search(INDEX, request)["result"]
        candidates = {c["record_id"]: c for c in result["candidates"]}
        measured = candidates[objective]
        self.assertEqual((measured["configuration_id"], measured["outcome"]), ("Wide", "MATCH"))
        self.assertEqual([(c["configuration_id"], c["outcome"]) for c in measured["other_configurations"]],
                         [("Near", "DOES_NOT_MATCH")])
        self.assertEqual(candidates[clipped]["outcome"], "UNCONFIRMED")
        self.assertEqual(candidates[clipped]["constraints"]["c0"]["reason"], "FACT_MISSING")

    def test_compare_and_inspect(self) -> None:
        ids = [r["record_id"] for r in camera_sample()[:3]]
        rows = query.compare(INDEX, ids, fields=[EFL])["result"]["rows"]
        self.assertEqual(len(rows[0]["values"]), 3)
        inspected = query.inspect(INDEX, ids[0])["result"]
        self.assertIn(EFL, inspected["fact_keys"])

    def test_every_sampled_project_handoff(self) -> None:
        for record in camera_sample():
            with self.subTest(record=record["record_id"]):
                data = query.project_bytes(INDEX, record["record_id"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), record["native_project"]["sha256"])


class BatchBudget(unittest.TestCase):
    QUERIES = [
        {"mode": "starting_point", "filters": {"facets": {"design_type": ["camera_lens"]}},
         "targets": [{"fact": EFL, "target": 50, "relative_tolerance": 0.2}]},
        {"mode": "specification", "filters": {"facets": {"design_type": ["microscope_objective"]}},
         "constraints": [{"fact": "aperture.object_numerical_aperture", "op": "gte", "value": 0.4}],
         "include": ["MATCH", "UNCONFIRMED", "DOES_NOT_MATCH"]},
        {"mode": "starting_point", "filters": {"facets": {"application": ["endoscopy"]}},
         "targets": [{"fact": "field.half_field_deg", "target": 70, "tolerance": 10}]},
    ]

    def test_small_budget_makes_progress_on_every_query(self) -> None:
        response = query.run_request(INDEX, {"queries": self.QUERIES, "max_output_bytes": 4096})
        wire(response)
        for entry in response["results"]:
            self.assertTrue(entry["ok"], entry)
            self.assertGreaterEqual(entry["result"]["page"]["returned"], 1)

    # The continuation test drains every query at the 4 KB budget. The camera-lens query is scoped
    # to a fixed-size sample so that a full drain stays cheap as the corpus grows: at 4 KB a page
    # holds about two candidates, and the unscoped query matches thousands of records.
    DRAIN_QUERIES = [
        dict(QUERIES[0], filters={"record_ids": [r["record_id"] for r in camera_sample()]}),
        QUERIES[1],
        QUERIES[2],
    ]

    @staticmethod
    def full_list(q: dict) -> list[str]:
        """Every candidate id of one query, paged with a large budget."""
        full: list[str] = []
        request = dict(copy.deepcopy(q), limit=50, max_output_bytes=262144)
        while True:
            result = query.search(INDEX, request)["result"]
            full.extend(candidate["record_id"] for candidate in result["candidates"])
            cursor = result["page"]["next_cursor"]
            if cursor is None:
                return full
            request["cursor"] = cursor

    def test_continuation_concatenates_to_full_lists(self) -> None:
        queries = self.DRAIN_QUERIES
        full = [self.full_list(q) for q in queries]
        for i, ids in enumerate(full):
            self.assertTrue(ids, f"query {i} has no candidates")
            self.assertEqual(len(ids), len(set(ids)), f"query {i} lists a record twice")
        # Every page returns at least one candidate (asserted below), so a query with n candidates
        # ends within n pages. The bound is derived from the candidate counts, plus one round that
        # catches a cursor that outlives its last candidate; it is not a pass condition on its own.
        rounds = max(len(ids) for ids in full) + 1
        collected: list[list[str]] = [[] for _ in queries]
        cursors: list[str | None] = [None] * len(queries)
        pages = [0] * len(queries)
        pending = list(range(len(queries)))
        for _ in range(rounds):
            if not pending:
                break
            batch = []
            for i in pending:
                q = copy.deepcopy(queries[i])
                if cursors[i]:
                    q["cursor"] = cursors[i]
                batch.append(q)
            response = query.run_request(INDEX, {"queries": batch, "max_output_bytes": 4096})
            wire(response)
            still = []
            for i, entry in zip(pending, response["results"]):
                self.assertTrue(entry["ok"], entry)
                result = entry["result"]
                self.assertGreaterEqual(result["page"]["returned"], 1)
                pages[i] += 1
                collected[i].extend(c["record_id"] for c in result["candidates"])
                cursors[i] = result["page"]["next_cursor"]
                if cursors[i] is not None:
                    still.append(i)
            pending = still
        self.assertEqual(pending, [], f"cursors still open after {rounds} rounds (one page per candidate)")
        self.assertTrue(any(n > 1 for n in pages), "no query needed a continuation at 4 KB")
        for i in range(len(queries)):
            self.assertLessEqual(pages[i], len(full[i]))
            self.assertEqual(collected[i], full[i])


if __name__ == "__main__":
    unittest.main()
