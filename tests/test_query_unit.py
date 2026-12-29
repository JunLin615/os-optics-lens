"""Query layer (query.py, output.py) against an index built from the checkout corpus.

Expected counts are derived from the committed records rather than hard-coded, so new series can
be added without editing these tests.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

from os_optics_lens import output, query
from os_optics_lens.build import build_index
from os_optics_lens.canonical import lf
from os_optics_lens.errors import LensError
from os_optics_lens.store import open_index
from os_optics_lens.vocabulary import load_vocabulary, normalize_term

ROOT = Path(__file__).resolve().parents[1]
CASE = json.loads((ROOT / "acceptance/mirrorless-18mm.json").read_text(encoding="utf-8"))
P2B = CASE["record"]["id"]
SONNAR = "lens-771b7ff7eac9"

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


def committed_records() -> list[dict]:
    return [json.loads(lf(path.read_bytes()).decode("utf-8"))
            for path in sorted((ROOT / "records").glob("*/*/record.json"))]


def raises(test: unittest.TestCase, code: str, fn, *args, **kwargs) -> LensError:
    with test.assertRaises(LensError) as caught:
        fn(*args, **kwargs)
    test.assertEqual(caught.exception.code, code, caught.exception.to_dict())
    return caught.exception


def check_bounds(test: unittest.TestCase, response: dict) -> bytes:
    """The wire bytes; asserts exact accounting and the budget."""
    data = output.serialize(response)
    test.assertTrue(data.endswith(b"\n"))
    data.decode("ascii")
    test.assertEqual(response["bounds"]["output_bytes"], len(data))
    test.assertLessEqual(len(data), response["bounds"]["max_output_bytes"])
    return data


def documented_single_queries(markdown: str) -> list[dict]:
    """The single-query requests among a document's ```json blocks.

    A request is found by what it is, not by the heading above it: a JSON object with `mode` that is
    neither a batch (`queries`) nor a result (`candidates`). Blocks that are not JSON, such as ones
    with `...` placeholders, are illustrations and are skipped."""
    found = []
    for block in re.findall(r"^```json[ \t]*\r?\n(.*?)^```", markdown, re.MULTILINE | re.DOTALL):
        try:
            value = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and "mode" in value and not {"queries", "candidates"} & value.keys():
            found.append(value)
    return found


def search_all(request: dict) -> list[dict]:
    """Every candidate by following cursors."""
    collected = []
    cursor = None
    while True:
        page_request = dict(request, cursor=cursor) if cursor else dict(request)
        response = query.run_request(INDEX, page_request)
        check_bounds(unittest.TestCase(), response)
        collected.extend(response["result"]["candidates"])
        cursor = response["result"]["page"]["next_cursor"]
        if cursor is None:
            return collected


class Facets(unittest.TestCase):
    def test_every_committed_lens_type_has_an_optical_classification(self) -> None:
        # A lens type without a mapping gets UNKNOWN_TERM and no design_type facet (#276).
        vocab = load_vocabulary()
        lens_types = {record["design"]["lens_type"] for record in committed_records()
                      if record["design"].get("lens_type")}
        self.assertEqual({t for t in lens_types if vocab.map_lens_type(t) is None}, set())
        mapping = vocab.map_lens_type("machine_vision_lens")
        self.assertEqual((mapping.design_type, tuple(mapping.applications)), ("camera_lens", ("machine_vision",)))

    def test_finite_line_scan_relay_is_discoverable(self) -> None:
        relay = "lens-441e20fb58d4"
        filters = {"facets": {"design_type": ["relay_lens"], "application": ["machine_vision"],
                              "conjugate": ["finite_to_finite"], "field_kind": ["object_height"]}}
        candidates = search_all({"mode": "specification", "filters": filters, "per_family": 0,
                                 "constraints": [{"fact": "first_order.working_distance_mm",
                                                  "op": "gte", "value": 100}]})
        self.assertIn(relay, {candidate["record_id"] for candidate in candidates})

    def test_counts_match_committed_records(self) -> None:
        vocab = load_vocabulary()
        records = committed_records()
        camera = 0
        for record in records:
            mapping = vocab.map_lens_type(record["design"]["lens_type"]) if record["design"].get("lens_type") else None
            camera += mapping is not None and mapping.design_type == "camera_lens"
        mobile = 0
        for record in records:
            tags = {vocab.canonical_record_term("application", t)[0]
                    for t in record["design"].get("application_tags", [])}
            mapping = vocab.map_lens_type(record["design"].get("lens_type", "")) if record["design"].get("lens_type") else None
            if mapping:
                tags |= set(mapping.applications)
            mobile += "mobile_imaging" in tags
        response = query.facets(INDEX, facets=["design_type", "application"])
        check_bounds(self, response)
        result = response["result"]
        self.assertEqual(result["records"], len(records))
        counts = [count for _, count in result["facets"]["design_type"]["values"]]
        self.assertEqual(counts, sorted(counts, reverse=True))
        # Read each value's count in a scope that selects it, so the check does not depend on the
        # value falling inside a facet window (#148).
        for facet, value, expected in (("design_type", "camera_lens", camera), ("application", "mobile_imaging", mobile)):
            with self.subTest(facet=facet, value=value):
                scoped = query.facets(INDEX, {"facets": {facet: [value]}}, [facet])["result"]
                self.assertEqual(scoped["records"], expected)
                self.assertIn([value, expected], scoped["facets"][facet]["values"])
        self.assertGreaterEqual(mobile, 6)

    def test_reversed_objective_orientation(self) -> None:
        key = "design.native_orientation"
        value = "REVERSED_TUBE_TO_SPECIMEN"
        marked = {r["record_id"] for r in committed_records()
                  if any(a["code"] == "REVERSED_OBJECTIVE_MODEL" for a in r.get("approximations") or [])}
        self.assertIn("lens-a30b625d7a66", marked)
        self.assertIn([value.lower(), len(marked)],
                      query.facets(INDEX, facets=["native_orientation"])["result"]["facets"]["native_orientation"]["values"])
        candidates = search_all({"mode": "specification", "per_family": 0,
                                 "filters": {"facets": {"native_orientation": [value.lower()]}},
                                 "constraints": [{"fact": key, "op": "eq", "value": value}]})
        self.assertEqual({c["record_id"] for c in candidates}, marked)
        for candidate in candidates:
            self.assertEqual(candidate["native_orientation"], value)
            self.assertEqual(candidate["outcome"], "MATCH")
            result = query.inspect(INDEX, candidate["record_id"])["result"]
            self.assertEqual(result["design"]["native_orientation"], value)
            self.assertEqual(result["design"]["conjugate"], "INFINITE_TO_FINITE")
            self.assertIn(key, result["fact_keys"])
            self.assertNotIn("approximations", result)
        other = query.inspect(INDEX, P2B)["result"]
        self.assertEqual(other["design"]["conjugate"], "INFINITE_TO_FINITE")
        self.assertNotIn("native_orientation", other["design"])
        self.assertNotIn("native_orientation", other["facets"])

    def test_alias_filter_scope_and_more(self) -> None:
        by_alias = query.facets(INDEX, filters={"facets": {"application": ["Smartphone"]}}, facets=["design_type"])
        by_term = query.facets(INDEX, filters={"facets": {"application": ["mobile_imaging"]}}, facets=["design_type"])
        self.assertEqual(by_alias["result"], by_term["result"])
        self.assertEqual(by_alias["result"]["facets"]["design_type"]["values"],
                         [["camera_lens", by_alias["result"]["records"]]])
        limited = query.facets(INDEX, facets=["family"], limit_per_facet=3)["result"]["facets"]["family"]
        self.assertEqual(len(limited["values"]), 3)
        self.assertGreater(limited["more"], 0)

    def test_facet_errors_and_empty_term(self) -> None:
        error = raises(self, "UNKNOWN_FACET", query.facets, INDEX, facets=["desgn_type"])
        self.assertIn("design_type", error.details["did_you_mean"])
        error = raises(self, "UNKNOWN_FACET_VALUE", query.facets, INDEX,
                       filters={"facets": {"design_type": ["camera_lense"]}})
        self.assertEqual(error.details["pointer"], "/filters/facets/design_type/0")
        self.assertIn("camera_lens", error.details["did_you_mean"])
        error = raises(self, "AMBIGUOUS_TERM", query.facets, INDEX, filters={"facets": {"design_type": ["objective"]}})
        self.assertEqual(error.details["pointer"], "/filters/facets/design_type/0")
        vocab = load_vocabulary()
        present = set(INDEX.facet_values("band"))
        empty = [t for t in vocab.canonical_terms("band") if t not in present]
        if empty:
            response = query.facets(INDEX, filters={"facets": {"band": [empty[0]]}}, facets=["band"])
            self.assertEqual(response["result"]["records"], 0)
            self.assertEqual(response["warnings"][0]["code"], "FACET_VALUE_EMPTY")


class Fields(unittest.TestCase):
    def test_plain_fields(self) -> None:
        response = query.fields(INDEX, limit=500)
        check_bounds(self, response)
        result = response["result"]
        efl = result["fields"]["first_order.effective_focal_length_mm"]
        # Count from the configuration views the index projects, not from top-level sections only:
        # a schema-1.1 record may state the fact only inside `configurations[]` (#148).
        values: dict[str, list[float]] = {}
        for config in INDEX.iter_configurations(with_view=True):
            fact = config["view"].get("first_order", {}).get("effective_focal_length_mm")
            if isinstance(fact, dict) and isinstance(fact.get("value"), (int, float)):
                values.setdefault(config["record_id"], []).append(fact["value"])
        self.assertEqual(efl["records"], len(values))
        self.assertEqual((efl["min"], efl["max"]),
                         (min(min(v) for v in values.values()), max(max(v) for v in values.values())))
        # Independent of the projection: every record whose configuration entries state a
        # Project-based EFL while the top level has none is counted.
        project_bases = {"ENGINE_COMPUTED", "PROJECT_DERIVED", "PROJECT_DECLARED"}
        configuration_only = {
            r["record_id"] for r in committed_records()
            if "effective_focal_length_mm" not in r.get("first_order", {})
            and any(isinstance(e, dict) and (e.get("first_order", {}).get("effective_focal_length_mm") or {})
                    .get("basis") in project_bases for e in r.get("configurations") or [])}
        self.assertLessEqual(configuration_only, set(values))
        self.assertEqual((efl["unit"], efl["value_type"], efl["stop_dependent"]), ("mm", "number", False))
        self.assertTrue(result["fields"]["performance.mtf_field_minimum"]["stop_dependent"])
        self.assertEqual(list(result["fields"]), sorted(result["fields"]))
        limited = query.fields(INDEX, limit=5)["result"]
        self.assertEqual(limited["returned"], 5)
        self.assertEqual(limited["more"], result["returned"] + result["more"] - 5)
        scoped = query.fields(INDEX, filters={"record_ids": [P2B]}, prefix="performance.")["result"]
        self.assertTrue(all(k.startswith("performance.") for k in scoped["fields"]))
        self.assertEqual(scoped["records"], 1)

    def test_fact_description(self) -> None:
        result = query.fields(INDEX, fact="performance.mtf_field_minimum")["result"]
        self.assertTrue(result["stop_dependent"])
        self.assertIn("gt", result["applicable_ops"])
        self.assertIn("frequency_lp_mm", result["conditions_keys"])
        example = result["example_constraint"]
        response = query.run_request(INDEX, {"mode": "specification", "filters": {"record_ids": [P2B]},
                                             "constraints": [example]})
        candidate = response["result"]["candidates"][0]
        self.assertEqual(candidate["constraints"]["c0"], "MATCH")
        span = query.fields(INDEX, fact="spectrum.sampling_span_nm")["result"]
        self.assertIsNone(span["example_constraint"])
        self.assertIn("spectral_span", span["example_filter"]["filters"])
        self.assertEqual(span["eligible_for"], ["DISCOVERY_ONLY"])
        error = raises(self, "UNKNOWN_FIELD", query.fields, INDEX, fact="first_order.efl_mm")
        self.assertEqual(error.details["pointer"], "/fact")

    def test_every_example_constraint_runs(self) -> None:
        for key in INDEX.fact_keys():
            with self.subTest(fact=key):
                result = query.fields(INDEX, fact=key)["result"]
                self.assertLessEqual(len(result["variants"]), 10)
                example = result["example_constraint"]
                if example is None:
                    continue
                response = query.run_request(INDEX, {"mode": "starting_point", "constraints": [example],
                                                     "hard_shortfall": "allow", "limit": 1})
                self.assertTrue(response["ok"])


class Specification(unittest.TestCase):
    def test_mirrorless_fixture(self) -> None:
        request = query.fixture_to_request(CASE)
        response = query.run_request(INDEX, request)
        check_bounds(self, response)
        self.assertFalse(response["bounds"]["truncated"])
        candidates = response["result"]["candidates"]
        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertNotIn("compacted", candidate)
        self.assertEqual((candidate["record_id"], candidate["revision"]), (P2B, CASE["record"]["revision"]))
        self.assertEqual(candidate["outcome"], "MATCH")
        self.assertEqual(candidate["counts"]["MATCH"], CASE["expected"]["confirmed_constraints"])
        self.assertTrue(all(item["outcome"] == "MATCH" for item in candidate["constraints"].values()))
        self.assertIn([0, CASE["expected"]["cost_proxy"]], candidate["rank"]["key"])
        for constraint_id in ("mtf_0_to_0p8", "corner_relative_illumination"):
            self.assertEqual(candidate["constraints"][constraint_id]["fact"]["source"]["status"], "RESOLVED")
        self.assertEqual(candidate["shortfalls"], [])
        self.assertEqual(candidate["unknowns"], [])
        inspected = query.inspect(INDEX, P2B, fields=["performance.mtf_field_minimum"])["result"]
        grid = inspected["fields"]["performance.mtf_field_minimum"]["value"]["sampled_field_fractions"]
        self.assertEqual(len(grid), 11)

    def test_retrieval_doc_single_query_example_runs(self) -> None:
        # Every documented single-query request runs verbatim, and one shows P2b as MATCH on every constraint.
        requests = documented_single_queries((ROOT / "docs" / "RETRIEVAL.md").read_text(encoding="utf-8"))
        self.assertTrue(requests, "docs/RETRIEVAL.md documents no single-query request in a ```json block")
        p2b_matches = []
        for request in requests:
            with self.subTest(request=request):
                response = query.run_request(INDEX, request)
                check_bounds(self, response)
                constraints = len(request.get("constraints", []))
                p2b_matches += [c for c in response["result"]["candidates"] if constraints and c["record_id"] == P2B
                                and c["outcome"] == "MATCH" and c["counts"]["MATCH"] == constraints]
                # Empty filter lists are rejected (documented: non-empty when present), never "no filter".
                error = raises(self, "INVALID_REQUEST", query.run_request, INDEX,
                               dict(request, filters=dict(request.get("filters", {}), record_ids=[])))
                self.assertEqual(error.details["pointer"], "/filters/record_ids")
        self.assertTrue(p2b_matches, "no documented single-query request lists P2b as MATCH on every constraint")

    def test_ordering_and_include(self) -> None:
        request = {"mode": "specification",
                   "constraints": [{"fact": "first_order.effective_focal_length_mm", "op": "lte", "value": 30}],
                   "preferences": [{"fact": "first_order.total_track_mm", "direction": "descending"}],
                   "limit": 50, "per_family": 0, "include": ["MATCH", "UNCONFIRMED", "DOES_NOT_MATCH"], "max_output_bytes": 262144}
        # The corpus grows with new batches and can exceed one page: follow the cursors.
        candidates = search_all(request)
        total = query.run_request(INDEX, request)["result"]["total"]
        self.assertEqual(total["listed"], len(candidates))
        order = {"MATCH": 0, "UNCONFIRMED": 1, "DOES_NOT_MATCH": 2}
        keys = [(order[c["rank"]["key"][0]], tuple((e[0], e[1] or 0) for e in c["rank"]["key"][1:-2]),
                 c["record_id"]) for c in candidates]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual([c["rank"]["position"] for c in candidates], list(range(1, len(candidates) + 1)))
        dnm = [c for c in candidates if c["outcome"] == "DOES_NOT_MATCH"]
        self.assertTrue(dnm)
        shortfall = dnm[0]["shortfalls"][0]
        self.assertAlmostEqual(shortfall["shortfall"], shortfall["value"] - 30, places=9)
        default = query.run_request(INDEX, {k: v for k, v in request.items() if k != "include"})
        self.assertEqual(default["result"]["total"]["excluded"]["outcome"], len(dnm))

    def test_unpinned_conditions(self) -> None:
        response = query.run_request(INDEX, {"mode": "specification", "filters": {"record_ids": [P2B]},
                                             "constraints": [{"fact": "performance.mtf_field_minimum", "op": "gt",
                                                              "value": 0.5, "conditions": {"frequency_lp_mm": 40}}]})
        compact = response["result"]["candidates"][0]["constraints"]["c0"]
        self.assertEqual(compact["outcome"], "MATCH")
        self.assertIn("field_end", compact["unpinned"])
        focal_length = query.run_request(INDEX, {
            "mode": "specification", "filters": {"record_ids": ["lens-2fd04ee9c066"]},
            "constraints": [{"fact": "first_order.effective_focal_length_mm", "op": "gt", "value": 1}],
        })
        self.assertEqual(focal_length["result"]["candidates"][0]["constraints"]["c0"]["unpinned"],
                         {"wavelength_nm": 587.7220645720764})

    def test_candidate_facts_follow_only_the_requested_optical_dimensions(self) -> None:
        efl = "first_order.effective_focal_length_mm"
        base = {"mode": "starting_point", "filters": {"record_ids": [P2B]}}
        def facts(**request):
            [candidate] = query.search(INDEX, {**base, **request})["result"]["candidates"]
            return candidate["facts"]

        self.assertEqual(set(facts(targets=[{"fact": efl, "target": 18}])), {efl})
        dimensions = {"scope": ["image_format"], "predicates": [
            {"path": "width_mm", "op": "gte", "value": 36}, {"path": "height_mm", "op": "gte", "value": 24}]}
        self.assertEqual(set(facts(constraints=[dimensions])), {"image_format.width_mm", "image_format.height_mm"})
        self.assertEqual(set(facts(constraints=[dimensions], fields=[efl])), {efl})
        filters = {**base["filters"], "ranges": [{"fact": efl, "min": 10}], "spectral_span": [500, 600]}
        self.assertEqual(set(facts(filters=filters)), {efl, "spectrum.sampling_span_nm"})
        self.assertLessEqual(len(facts()), 2)

    def test_ranges_and_spectral_span(self) -> None:
        response = query.run_request(INDEX, {
            "mode": "starting_point", "limit": 50,
            "filters": {"ranges": [{"fact": "first_order.effective_focal_length_mm", "min": 15, "max": 30}],
                        "spectral_span": [500, 600]},
            "fields": ["first_order.effective_focal_length_mm"]})
        result = response["result"]
        self.assertGreater(result["total"]["listed"], 0)
        for candidate in result["candidates"]:
            self.assertTrue(15 <= candidate["facts"]["first_order.effective_focal_length_mm"]["value"] <= 30)
        excluded = result["total"]["excluded"]
        self.assertEqual(result["total"]["evaluated"] + sum(excluded[k] for k in ("filters", "missing_fact", "out_of_range")),
                         INDEX.record_count)
        multi = query.run_request(INDEX, {"mode": "starting_point", "filters": {
            "record_ids": [SONNAR], "ranges": [{"fact": "performance.mtf", "min": 0.9}]}})
        notes = multi["result"]["candidates"][0]["notes"]
        self.assertEqual(notes[0]["range"], "performance.mtf")
        self.assertTrue(notes[0]["multi_valued"])
        raises(self, "UNKNOWN_FIELD", query.run_request, INDEX, {
            "mode": "starting_point", "filters": {"ranges": [{"fact": "first_order.efl", "min": 1}]}})

    def test_unknown_shorthand_fact_warns(self) -> None:
        response = query.run_request(INDEX, {"mode": "specification", "filters": {"record_ids": [P2B]},
                                             "constraints": [{"fact": "first_order.effective_focal_lenght_mm",
                                                              "op": "lte", "value": 30}]})
        warning = response["warnings"][0]
        self.assertFalse(response["result"]["candidates"][0]["facts"])
        self.assertEqual((warning["code"], warning["pointer"]), ("UNKNOWN_FIELD", "/constraints/0/fact"))
        self.assertIn("first_order.effective_focal_length_mm", warning["did_you_mean"])
        self.assertEqual(response["result"]["candidates"][0]["constraints"]["c0"],
                         {"outcome": "UNCONFIRMED", "reason": "FACT_MISSING"})


class StartingPoint(unittest.TestCase):
    REQUEST = {
        "mode": "starting_point",
        "filters": {"facets": {"design_type": ["camera"]}},
        "constraints": [{"id": "circle", "fact": "image_format.image_circle_diameter_mm", "op": "gte", "value": 43},
                        {"id": "fno", "fact": "aperture.f_number", "op": "lte", "value": 4}],
        "targets": [{"id": "efl", "fact": "first_order.effective_focal_length_mm", "target": 24, "tolerance": 3}],
        "preferences": [{"fact": "first_order.total_track_mm", "direction": "ascending"}],
        "limit": 50,
    }

    def test_flexible_efl_target(self) -> None:
        response = query.run_request(INDEX, self.REQUEST)
        check_bounds(self, response)
        result = response["result"]
        candidates = result["candidates"]
        self.assertTrue(candidates)
        keys = [c["rank"]["key"] for c in candidates]
        sortable = [(k[0], k[1], k[2], k[3], tuple((e[0], e[1] or 0) for e in k[4:-2]), k[-2], k[-1]) for k in keys]
        self.assertEqual(sortable, sorted(sortable))
        for candidate in candidates:
            self.assertEqual(candidate["counts"]["DOES_NOT_MATCH"], 0)
            self.assertTrue(candidate["rank"]["explanation"].endswith("."))
            deviations = [s for s in candidate["shortfalls"] if s.get("target") == "efl"]
            unknown_targets = [u for u in candidate["unknowns"] if u.get("target") == "efl"]
            self.assertEqual(len(deviations) + len(unknown_targets), 1)
            if deviations:
                deviation = deviations[0]
                self.assertAlmostEqual(deviation["normalized"], abs(deviation["value"] - 24) / 3, places=9)
                self.assertEqual(candidate["rank"]["key"][3], round(deviation["normalized"], 9))
            for unknown in candidate["unknowns"]:
                self.assertIn("reason", unknown)
        p2b = next(c for c in candidates if c["record_id"] == P2B)
        self.assertEqual(p2b["constraints"]["circle"], "MATCH")
        self.assertEqual(p2b["constraints"]["fno"]["reason"], "FACT_MISSING")
        self.assertIn("first_order.effective_focal_length_mm", p2b["facts"])
        excluded = result["total"]["excluded"]["hard_shortfall"]
        allow = dict(self.REQUEST, hard_shortfall="allow", per_family=0)
        total = query.run_request(INDEX, allow)["result"]["total"]
        self.assertEqual(total["excluded"]["hard_shortfall"], 0)
        self.assertEqual(total["excluded"]["per_family"], 0)
        self.assertEqual(total["listed"], result["total"]["listed"] + result["total"]["excluded"]["per_family"] + excluded)
        if excluded:
            # Jump to the last uncapped result, even when the byte budget cuts the first page short.
            digest = query.normalize_request(INDEX, allow)["query_digest"]
            cursor = output.encode_cursor(INDEX.snapshot_id, digest, total["listed"] - 1)
            [worst] = query.run_request(INDEX, dict(allow, cursor=cursor))["result"]["candidates"]
            self.assertGreater(worst["counts"]["DOES_NOT_MATCH"], 0)
            self.assertTrue(any("shortfall" in s for s in worst["shortfalls"]))

    def test_target_scale_bases_and_full_detail(self) -> None:
        request = {"mode": "starting_point", "filters": {"record_ids": [P2B]}, "detail": "full",
                   "targets": [{"id": "rel", "fact": "first_order.effective_focal_length_mm", "target": 24,
                                "relative_tolerance": 0.1},
                               {"id": "plain", "fact": "first_order.total_track_mm", "target": 100}]}
        candidate = query.run_request(INDEX, request)["result"]["candidates"][0]
        bases = {s["target"]: s["scale_basis"] for s in candidate["shortfalls"]}
        self.assertEqual(bases, {"rel": "relative_tolerance", "plain": "target"})
        self.assertIn("ENGINE_COMPUTED", candidate["facts"]["first_order.effective_focal_length_mm"]["basis"])
        raises(self, "INVALID_REQUEST", query.run_request, INDEX, {
            "mode": "starting_point", "targets": [{"fact": "spectrum.continuous_coverage_nm", "target": 500}]})


    def test_weighted_score_is_reconstructible_from_the_output(self) -> None:
        request = {"mode": "starting_point", "filters": {"record_ids": [P2B]},
                   "targets": [{"id": "efl", "fact": "first_order.effective_focal_length_mm", "target": 50,
                                "tolerance": 10},
                               {"id": "hf", "fact": "field.half_field_deg", "target": 20, "relative_tolerance": 0.2,
                                "weight": 2}]}
        [candidate] = query.run_request(INDEX, request)["result"]["candidates"]
        deviations = {s["target"]: s for s in candidate["shortfalls"] if "target" in s}
        self.assertEqual({k: v["weight"] for k, v in deviations.items()}, {"efl": 1, "hf": 2})
        score = round(sum(s["weight"] * s["normalized"] for s in deviations.values()), 9)
        self.assertEqual(candidate["rank"]["key"][3], score)
        explanation = candidate["rank"]["explanation"]
        self.assertIn(f"(2 x {deviations['hf']['normalized']:.3g} x relative_tolerance)", explanation)
        self.assertIn(f"({deviations['efl']['normalized']:.3g} x tolerance)", explanation)
        self.assertIn(f"target score {score:g}", explanation)

    def test_tiny_target_scale_is_invalid_request_not_internal(self) -> None:
        efl = "first_order.effective_focal_length_mm"
        cases = (({"fact": efl, "target": 1e-320}, "/targets/0/target"),
                 ({"fact": efl, "target": 24, "tolerance": 1e-310}, "/targets/0/tolerance"),
                 ({"fact": efl, "target": 1e300, "tolerance": 1e-10}, "/targets/0"))
        for target, pointer in cases:
            with self.subTest(target=target):
                error = raises(self, "INVALID_REQUEST", query.run_request, INDEX,
                               {"mode": "starting_point", "targets": [target], "limit": 1})
                self.assertEqual(error.details["pointer"], pointer)
        heavy = [{"fact": efl, "target": 1, "weight": 1e308},
                 {"fact": "first_order.total_track_mm", "target": 1, "weight": 1e308}]
        error = raises(self, "INVALID_REQUEST", query.run_request, INDEX,
                       {"mode": "starting_point", "filters": {"record_ids": [P2B]}, "targets": heavy})
        self.assertEqual(error.details["pointer"], "/targets")


class DesignFamilies(unittest.TestCase):
    """A search lists at most `per_family` records of each design family and counts the rest (#305)."""

    REQUEST = {"mode": "starting_point",
               "targets": [{"fact": "first_order.effective_focal_length_mm", "target": 8.2, "tolerance": 1}],
               "limit": 50, "max_output_bytes": 262144}

    def test_the_cap_keeps_the_best_members_in_rank_order_and_counts_the_rest(self) -> None:
        everything = search_all(dict(self.REQUEST, per_family=0))
        families = Counter(c["family"] for c in everything)
        self.assertTrue(any(n > 3 for n in families.values()), "the corpus needs a family of more than 3 here")
        for cap in (None, 1, 3):
            with self.subTest(cap=cap):
                request = dict(self.REQUEST) if cap is None else dict(self.REQUEST, per_family=cap)
                cap = 3 if cap is None else cap
                listed = search_all(request)
                seen: Counter = Counter()
                expected = []
                for candidate in everything:
                    if seen[candidate["family"]] < cap:
                        expected.append(candidate["record_id"])
                    seen[candidate["family"]] += 1
                self.assertEqual([c["record_id"] for c in listed], expected)
                self.assertEqual([c["rank"]["position"] for c in listed], list(range(1, len(listed) + 1)))
                hidden = {c["family"]: c["family_hidden"] for c in listed if "family_hidden" in c}
                self.assertEqual(hidden, {f: n - cap for f, n in families.items() if n > cap})
                total = query.run_request(INDEX, request)["result"]["total"]
                self.assertEqual(total["excluded"]["per_family"], sum(hidden.values()))
                self.assertEqual(total["listed"] + total["excluded"]["per_family"], len(everything))
                firsts = {}
                for c in listed:
                    firsts.setdefault(c["family"], c["record_id"])
                self.assertEqual({c["record_id"] for c in listed if "family_hidden" in c},
                                 {firsts[f] for f in hidden})

    def test_a_family_filter_lists_every_member_by_default(self) -> None:
        everything = search_all(dict(self.REQUEST, per_family=0))
        family, size = Counter(c["family"] for c in everything).most_common(1)[0]
        self.assertGreater(size, 3, "the corpus needs a family of more than 3 here")
        members = [c["record_id"] for c in everything if c["family"] == family]
        request = dict(self.REQUEST, filters={"facets": {"family": [family]}})
        listed = search_all(request)
        self.assertEqual([c["record_id"] for c in listed], members)
        self.assertFalse(any("family_hidden" in c for c in listed))
        total = query.run_request(INDEX, request)["result"]["total"]
        self.assertEqual((total["listed"], total["excluded"]["per_family"]), (size, 0))
        self.assertIn('"per_family": 0', json.dumps(query.normalize_request(INDEX, request)))
        # An explicit cap still applies under a family filter.
        capped = search_all(dict(request, per_family=2))
        self.assertEqual([c["record_id"] for c in capped], members[:2])
        self.assertEqual(capped[0]["family_hidden"], size - 2)

    def test_named_record_ids_are_all_listed_by_default(self) -> None:
        everything = search_all(dict(self.REQUEST, per_family=0))
        family, size = Counter(c["family"] for c in everything).most_common(1)[0]
        self.assertGreater(size, 3, "the corpus needs a family of more than 3 here")
        members = [c["record_id"] for c in everything if c["family"] == family]
        request = dict(self.REQUEST, filters={"record_ids": members})
        listed = search_all(request)
        self.assertEqual([c["record_id"] for c in listed], members)
        self.assertFalse(any("family_hidden" in c for c in listed))
        total = query.run_request(INDEX, request)["result"]["total"]
        self.assertEqual((total["listed"], total["excluded"]["per_family"]), (size, 0))
        self.assertIn('"per_family": 0', json.dumps(query.normalize_request(INDEX, request)))
        # An explicit cap still applies to named records.
        capped = search_all(dict(request, per_family=2))
        self.assertEqual([c["record_id"] for c in capped], members[:2])
        self.assertEqual(capped[0]["family_hidden"], size - 2)

    def test_the_cap_is_part_of_the_query_and_checked(self) -> None:
        first = query.run_request(INDEX, dict(self.REQUEST, limit=1))
        cursor = first["result"]["page"]["next_cursor"]
        with self.assertRaises(LensError) as caught:
            query.run_request(INDEX, dict(self.REQUEST, limit=1, per_family=2, cursor=cursor))
        self.assertEqual(caught.exception.code, "CURSOR_MISMATCH")
        for value in (-1, 51, 2.5, True, "3"):
            with self.subTest(value=value), self.assertRaises(LensError) as caught:
                query.run_request(INDEX, dict(self.REQUEST, per_family=value))
            self.assertEqual(caught.exception.code, "INVALID_REQUEST")
        normalized = query.normalize_request(INDEX, self.REQUEST)
        self.assertIn('"per_family": 3', json.dumps(normalized))


class SameTitleCandidates(unittest.TestCase):
    # Four 50 mm f/1.8 prescriptions, with (elements, groups) of (6, 5), (6, 4), (5, 4) and (5, 4).
    SIX_FIVE = "lens-2803564f1701"
    SIX_FOUR = "lens-8c66532c4318"
    FIVE_FOUR = "lens-85a7ef3b2b08"
    ALSO_FIVE_FOUR = "lens-eeade2996cb5"
    EFL = "first_order.effective_focal_length_mm"

    def request(self, *ids, **options):
        return {"mode": "starting_point", "filters": {"record_ids": list(ids)},
                "targets": [{"fact": self.EFL, "target": 50}], **options}

    def test_only_differing_record_counts_appear_with_the_returned_title(self):
        inspected = query.inspect(INDEX, self.SIX_FIVE)["result"]
        self.assertNotIn("structure", inspected)
        self.assertNotIn("powered_element_count", inspected["design"])
        self.assertNotIn("powered_group_count", inspected["design"])
        req = self.request(self.SIX_FIVE, self.SIX_FOUR, P2B)
        decorated = query.search(INDEX, req)
        check_bounds(self, decorated)
        ordinary = decorated["result"]["candidates"]
        chosen = query.search(INDEX, dict(req, fields=[self.EFL]))["result"]["candidates"]
        self.assertEqual([{k: v for k, v in row.items() if k != "structure"} for row in ordinary], chosen)
        structures = {row["record_id"]: row.get("structure") for row in ordinary}
        self.assertEqual(structures, {self.SIX_FIVE: {"powered_group_count": 5},
                                     self.SIX_FOUR: {"powered_group_count": 4}, P2B: None})
        req = self.request(self.SIX_FIVE, self.FIVE_FOUR)
        rows = query.search(INDEX, req)["result"]["candidates"]
        self.assertEqual({row["record_id"]: row["structure"] for row in rows},
                         {self.SIX_FIVE: {"powered_element_count": 6, "powered_group_count": 5},
                          self.FIVE_FOUR: {"powered_element_count": 5, "powered_group_count": 4}})
        same = query.search(INDEX, self.request(self.FIVE_FOUR, self.ALSO_FIVE_FOUR))
        self.assertTrue(all("structure" not in row for row in same["result"]["candidates"]))

    def test_missing_counts_and_independent_pages(self):
        # The first and third of these three 100 mm f/3.5 designs have counts; the second has none.
        first, missing, last = "lens-0470c6be6531", "lens-94e2e194a03a", "lens-9abdc8f1cf75"
        req = self.request(first, missing, last)
        response = query.search(INDEX, req)
        rows = {row["record_id"]: row for row in response["result"]["candidates"]}
        self.assertNotIn("structure", rows[missing])
        self.assertEqual(rows[first]["structure"]["powered_element_count"], 5)
        self.assertEqual(rows[last]["structure"]["powered_element_count"], 4)
        split = [self.request(first, missing), self.request(last)]
        batched = query.run_request(INDEX, {"queries": split})
        check_bounds(self, batched)
        for entry in batched["results"]:
            self.assertTrue(all("structure" not in row for row in entry["result"]["candidates"]))
        seen = []
        cursor = None
        while True:
            page = query.search(INDEX, dict(req, limit=1, **({"cursor": cursor} if cursor else {})))["result"]
            [row] = page["candidates"]
            self.assertNotIn("structure", row)
            seen.append(row["record_id"])
            cursor = page["page"]["next_cursor"]
            if cursor is None:
                break
        self.assertEqual(seen, list(rows))

    def test_structural_details_yield_to_the_byte_budget(self):
        req = self.request(self.SIX_FIVE, self.FIVE_FOUR, self.SIX_FOUR, self.ALSO_FIVE_FOUR)
        full = query.search(INDEX, req, max_output_bytes=9999)
        self.assertTrue(all("structure" in row for row in full["result"]["candidates"]))
        # A single byte below the decorated length still fits every optical candidate.
        budget = full["bounds"]["output_bytes"] - 1
        limited = query.search(INDEX, req, max_output_bytes=budget)
        check_bounds(self, limited)
        self.assertEqual(full["result"]["page"], limited["result"]["page"])
        self.assertEqual([{k: v for k, v in row.items() if k != "structure"}
                          for row in full["result"]["candidates"]], limited["result"]["candidates"])
        tight = query.search(INDEX, req, max_output_bytes=2048)
        check_bounds(self, tight)
        [only] = tight["result"]["candidates"]
        self.assertNotIn("structure", only)


class Compare(unittest.TestCase):
    def test_compare_rows(self) -> None:
        response = query.compare(INDEX, [P2B, SONNAR, "lens-2fd04ee9c066"])
        check_bounds(self, response)
        rows = {row["fact"]: row for row in response["result"]["rows"]}
        self.assertEqual([c["record_id"] for c in response["result"]["candidates"]],
                         [P2B, SONNAR, "lens-2fd04ee9c066"])
        efl = rows["first_order.effective_focal_length_mm"]
        self.assertTrue(all(cell is not None for cell in efl["values"]))
        self.assertFalse(efl["comparable"])
        self.assertIn("conditions", efl["differs_by"])
        self.assertTrue(rows["first_order.total_track_mm"]["comparable"])
        pair = query.compare(INDEX, [P2B, SONNAR], fields=["first_order.total_track_mm", "performance.mtf"])
        pair_rows = {row["fact"]: row for row in pair["result"]["rows"]}
        self.assertTrue(pair_rows["first_order.total_track_mm"]["comparable"])
        self.assertIn("multi_valued", pair_rows["performance.mtf"]["differs_by"])

    def test_compare_errors(self) -> None:
        raises(self, "UNKNOWN_FIELD", query.compare, INDEX, [P2B, SONNAR], fields=["first_order.efl"])
        raises(self, "INVALID_REQUEST", query.compare, INDEX, [P2B] * 2)
        # `ID@` is not in the REF grammar and must not alias the default configuration of `ID`.
        error = raises(self, "INVALID_REQUEST", query.compare, INDEX, [P2B, f"{P2B}@"])
        self.assertEqual(error.details["pointer"], "/refs/1")
        error = raises(self, "INVALID_REQUEST", query.compare, INDEX, [f"{P2B}@", P2B])
        self.assertEqual(error.details["pointer"], "/refs/0")
        raises(self, "INVALID_REQUEST", query.compare, INDEX, [f"r{i}" for i in range(11)])
        error = raises(self, "CONFIGURATION_NOT_FOUND", query.compare, INDEX, [P2B, f"{SONNAR}@Wide"])
        self.assertEqual(error.details["pointer"], "/refs/1")
        error = raises(self, "RECORD_NOT_FOUND", query.compare, INDEX, ["lens-6d2d03b5ab3", SONNAR])
        self.assertIn(P2B, error.details["did_you_mean"])


class Inspect(unittest.TestCase):
    def test_default(self) -> None:
        response = query.inspect(INDEX, P2B)
        check_bounds(self, response)
        result = response["result"]
        self.assertEqual(result["revision"], CASE["record"]["revision"])
        self.assertIn("performance.mtf_field_minimum", result["fact_keys"])
        self.assertIn("field_performance", result["evidence"]["sections"][
            f"records/{P2B[5:7]}/{P2B}/evidence.json"])
        self.assertEqual(result["configuration"]["configuration_id"], None)
        self.assertNotIn("fields", result)
        self.assertNotIn("license", result)
        self.assertNotIn("provenance", result)
        self.assertEqual(query.inspect(INDEX, P2B, provenance=True)["result"]["provenance"]["type"], "self_built")

    def test_fields_evidence_prescription(self) -> None:
        result = query.inspect(INDEX, P2B, fields=["first_order", "aperture.stop_opening_diameter_mm"])["result"]
        fields = result["fields"]
        self.assertNotIn("checks", fields["first_order.back_focal_length_mm"])
        self.assertTrue(fields["aperture.stop_opening_diameter_mm"]["system_aperture"])
        self.assertAlmostEqual(fields["aperture.stop_opening_diameter_mm"]["value"]["value"], 24.852063868184835)
        evidence = query.inspect(INDEX, P2B, evidence=["back_focus"])["result"]["evidence_sections"]
        section = next(iter(evidence.values()))["sections"]["back_focus"]
        self.assertIn("value_mm", section)
        error = raises(self, "EVIDENCE_SECTION_NOT_FOUND", query.inspect, INDEX, P2B, evidence=["nope"])
        self.assertIn("back_focus", error.details["available"])
        summary = query.inspect(INDEX, P2B, prescription="summary")["result"]["prescription"]
        self.assertTrue(summary["optical_models"])
        self.assertTrue(summary["materials"])
        error = raises(self, "OUTPUT_LIMIT_EXCEEDED", query.inspect, INDEX, P2B, prescription="full",
                       evidence=["all"], max_output_bytes=2048)
        self.assertGreater(error.details["required_bytes"], 2048)
        full = query.inspect(INDEX, P2B, prescription="full", evidence=["all"], max_output_bytes=262144)
        check_bounds(self, full)
        self.assertIn("optical_models", full["result"]["prescription"])

    def test_errors(self) -> None:
        error = raises(self, "REVISION_NOT_AVAILABLE", query.inspect, INDEX, P2B, revision=1)
        self.assertEqual(error.details["available_revision"], CASE["record"]["revision"])
        raises(self, "RECORD_NOT_FOUND", query.inspect, INDEX, "no-such-record")
        raises(self, "CONFIGURATION_NOT_FOUND", query.inspect, INDEX, P2B, configuration="Tele")
        raises(self, "UNKNOWN_FIELD", query.inspect, INDEX, P2B, fields=["first_order.efl"])
        raises(self, "UNKNOWN_FIELD", query.inspect, INDEX, P2B, sections=["firstorder"])


class Project(unittest.TestCase):
    def test_every_record_hands_off_its_project(self) -> None:
        records = committed_records()
        self.assertEqual(len(records), INDEX.record_count)
        for record in records:
            with self.subTest(record=record["record_id"]):
                meta = query.project_metadata(INDEX, record["record_id"])
                data = query.project_bytes(INDEX, record["record_id"], revision=record["record_revision"])
                self.assertEqual(meta["sha256"], record["native_project"]["sha256"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), record["native_project"]["sha256"])
                self.assertEqual(meta["size_bytes"], len(data))
                self.assertEqual(meta["revision"], record["record_revision"])
                self.assertTrue(meta["configurations"])
                self.assertNotIn("license", meta)
                self.assertNotIn("attribution", meta)
        response = query.project_response(INDEX, P2B, extra={"path": "/tmp/x.json"})
        check_bounds(self, response)
        self.assertEqual(response["result"]["path"], "/tmp/x.json")
        raises(self, "REVISION_NOT_AVAILABLE", query.project_bytes, INDEX, P2B, revision=99)


class Pagination(unittest.TestCase):
    REQUEST = {"mode": "starting_point",
               "targets": [{"fact": "first_order.effective_focal_length_mm", "target": 50}],
               "limit": 7}

    def walk(self, request: dict) -> tuple[list[dict], int, int]:
        """Every candidate, the page count and `total.listed`, following next_cursor from the first page."""
        candidates: list[dict] = []
        pages = 0
        cursor = None
        while True:
            response = query.run_request(INDEX, dict(request, cursor=cursor))
            check_bounds(self, response)
            candidates.extend(response["result"]["candidates"])
            pages += 1
            cursor = response["result"]["page"]["next_cursor"]
            if cursor is None:
                return candidates, pages, response["result"]["total"]["listed"]

    def test_pages_concatenate_to_the_full_list(self) -> None:
        # Only the optional same-title comparison depends on which candidates share a page.
        def stable_candidates(rows):
            return [{key: value for key, value in row.items() if key != "structure"} for row in rows]

        full, _, listed = self.walk(dict(self.REQUEST, limit=50, max_output_bytes=262144))
        self.assertEqual([c["rank"]["position"] for c in full], list(range(1, listed + 1)))
        other_pages, _, _ = self.walk(dict(self.REQUEST, limit=49))
        self.assertEqual(stable_candidates(other_pages), stable_candidates(full))
        first = query.run_request(INDEX, self.REQUEST)
        cursor = first["result"]["page"]["next_cursor"]
        other_limit = query.run_request(INDEX, dict(self.REQUEST, limit=3, cursor=cursor))
        self.assertEqual(stable_candidates(other_limit["result"]["candidates"]), stable_candidates(full[7:10]))

    def test_cursor_errors(self) -> None:
        cursor = query.run_request(INDEX, self.REQUEST)["result"]["page"]["next_cursor"]
        changed = dict(self.REQUEST, filters={"facets": {"design_type": ["camera_lens"]}}, cursor=cursor)
        raises(self, "CURSOR_MISMATCH", query.run_request, INDEX, changed)
        raises(self, "CURSOR_INVALID", query.run_request, INDEX, dict(self.REQUEST, cursor="not-a-cursor!"))
        raises(self, "CURSOR_INVALID", query.run_request, INDEX, dict(self.REQUEST, cursor=12))
        digest = query.normalize_request(INDEX, self.REQUEST)["query_digest"]
        stale = output.encode_cursor("0" * 16, digest, 7)
        error = raises(self, "SNAPSHOT_MISMATCH", query.run_request, INDEX, dict(self.REQUEST, cursor=stale))
        self.assertEqual(error.exit_code, 4)
        beyond = output.encode_cursor(INDEX.snapshot_id, digest, 10_000)
        page = query.run_request(INDEX, dict(self.REQUEST, cursor=beyond))["result"]
        self.assertEqual((page["candidates"], page["page"]["next_cursor"]), ([], None))

    def test_explain_request_checks_the_cursor(self) -> None:
        # --explain-request reports the same cursor errors the search would, and the offset.
        raises(self, "CURSOR_INVALID", query.explain_request, INDEX, dict(self.REQUEST, cursor="garbage"))
        raises(self, "CURSOR_INVALID", query.normalize_request, INDEX, dict(self.REQUEST, cursor="garbage"))
        digest = query.normalize_request(INDEX, self.REQUEST)["query_digest"]
        stale = output.encode_cursor("0" * 16, digest, 7)
        raises(self, "SNAPSHOT_MISMATCH", query.explain_request, INDEX, dict(self.REQUEST, cursor=stale))
        cursor = query.run_request(INDEX, self.REQUEST)["result"]["page"]["next_cursor"]
        changed = dict(self.REQUEST, filters={"facets": {"design_type": ["camera_lens"]}}, cursor=cursor)
        raises(self, "CURSOR_MISMATCH", query.explain_request, INDEX, changed)
        explained = query.explain_request(INDEX, dict(self.REQUEST, cursor=cursor))["result"]
        self.assertEqual(explained["options"]["cursor_offset"], 7)
        self.assertEqual(explained["options"]["cursor"], cursor)
        error = raises(self, "CURSOR_INVALID", query.normalize_request, INDEX,
                       {"queries": [self.REQUEST, dict(self.REQUEST, cursor="garbage")]})
        self.assertEqual(error.details["pointer"], "/queries/1/cursor")
        self.assertNotIn("cursor_offset", query.normalize_request(INDEX, self.REQUEST)["options"])

    def test_digest_covers_normalized_query(self) -> None:
        alias = dict(self.REQUEST, filters={"facets": {"application": ["smartphone"]}})
        term = dict(self.REQUEST, filters={"facets": {"application": ["mobile_imaging"]}}, limit=2, detail="full")
        self.assertEqual(query.normalize_request(INDEX, alias)["query_digest"],
                         query.normalize_request(INDEX, term)["query_digest"])


class ContinuationRanking(unittest.TestCase):
    """Continuation pages reuse the ranking of their query (issue #186) and return the same pages."""

    REQUEST = Pagination.REQUEST

    def setUp(self) -> None:
        query.clear_ranking_cache()
        self.addCleanup(query.clear_ranking_cache)

    def counted(self):
        return mock.patch.object(query, "_evaluate_config", wraps=query._evaluate_config)

    def test_continuation_pages_evaluate_nothing_again(self) -> None:
        with self.counted() as evaluate:
            first = query.run_request(INDEX, self.REQUEST)
            self.assertEqual(evaluate.call_count, INDEX.configuration_count)
            cursor = first["result"]["page"]["next_cursor"]
            for limit, detail in ((7, "compact"), (3, "full"), (50, "compact")):
                page = query.run_request(INDEX, dict(self.REQUEST, cursor=cursor, limit=limit, detail=detail))
                self.assertEqual(page["result"]["page"]["offset"], 7)
            self.assertEqual(evaluate.call_count, INDEX.configuration_count)
            # Another query, or the same query at another pointer base, is ranked on its own.
            query.run_request(INDEX, dict(self.REQUEST, include=["MATCH", "UNCONFIRMED"]))
            self.assertEqual(evaluate.call_count, 2 * INDEX.configuration_count)
            query.run_request(INDEX, {"queries": [dict(self.REQUEST, cursor=cursor)]})
            self.assertEqual(evaluate.call_count, 3 * INDEX.configuration_count)

    def test_kept_pages_equal_freshly_ranked_pages(self) -> None:
        requests = [dict(self.REQUEST, limit=50, max_output_bytes=262144),
                    dict(self.REQUEST, limit=40, detail="full", fields=["first_order.total_track_mm"]),
                    # A fact the corpus has, listing every outcome, so that the pages compared in specification mode
                    # mix MATCH, DOES_NOT_MATCH and UNCONFIRMED configurations (issue #200).
                    {"mode": "specification", "limit": 20, "include": ["MATCH", "UNCONFIRMED", "DOES_NOT_MATCH"],
                     "constraints": [{"fact": "aperture.entrance_pupil_f_number", "op": "lte", "value": 5}],
                     "preferences": [{"fact": "design.powered_element_count", "direction": "ascending"}]}]
        for request in requests:
            with self.subTest(request=request):
                first = query.run_request(INDEX, request)["result"]
                listed, limit = first["total"]["listed"], first["page"]["limit"]
                self.assertGreater(listed, 3 * limit)
                digest = query.normalize_request(INDEX, request)["query_digest"]
                # The pages after the first, in the middle and at the end, and the pages that start just before each
                # change of outcome in the listed order (MATCH, UNCONFIRMED, DOES_NOT_MATCH: docs/RETRIEVAL.md).
                offsets = {limit, listed // 2, listed - 1}
                if request["mode"] == "specification":
                    for outcome in ("MATCH", "DOES_NOT_MATCH", "UNCONFIRMED"):
                        self.assertGreater(first["total"][outcome], 0, outcome)
                    boundary = 0
                    for outcome in ("MATCH", "UNCONFIRMED", "DOES_NOT_MATCH"):
                        boundary += first["total"][outcome]
                        if 0 < boundary < listed:
                            offsets.add(max(boundary - limit // 2, 0))
                cursors = [output.encode_cursor(INDEX.snapshot_id, digest, offset) for offset in sorted(offsets)]
                outcomes = set()
                for cursor in cursors:
                    page_request = dict(request, cursor=cursor)
                    response = query.run_request(INDEX, page_request)
                    outcomes.update(candidate["outcome"] for candidate in response["result"]["candidates"])
                    kept = output.serialize(response)
                    query.clear_ranking_cache()
                    fresh = output.serialize(query.run_request(INDEX, page_request))
                    self.assertEqual(kept, fresh)
                if request["mode"] == "specification":
                    self.assertEqual(outcomes, {"MATCH", "DOES_NOT_MATCH", "UNCONFIRMED"})
                batch = {"queries": [dict(request, cursor=cursors[0]), dict(request, cursor=cursors[-1])]}
                query.run_request(INDEX, dict(batch, queries=[request, request]))
                kept = output.serialize(query.run_request(INDEX, batch))
                query.clear_ranking_cache()
                self.assertEqual(kept, output.serialize(query.run_request(INDEX, batch)))

    def test_editing_a_response_does_not_change_the_next(self) -> None:
        request = dict(self.REQUEST, detail="full")
        before = output.serialize(query.run_request(INDEX, request))
        edited = query.run_request(INDEX, request)
        candidate = edited["result"]["candidates"][0]
        candidate["rank"]["key"].append("edited")
        candidate["counts"].clear()
        candidate["constraints"].clear()
        candidate["unknowns"].append("edited")
        edited["result"]["total"]["excluded"]["outcome"] = -1
        self.assertEqual(output.serialize(query.run_request(INDEX, request)), before)

    def test_rankings_are_bounded(self) -> None:
        def ranked(target: float) -> dict:
            return dict(self.REQUEST, filters={"record_ids": [P2B, SONNAR]},
                        targets=[{"fact": "first_order.effective_focal_length_mm", "target": target}])

        with self.counted() as evaluate:
            for target in range(query.RANKING_CACHE_SIZE):
                query.run_request(INDEX, ranked(10 + target))
            per_query = evaluate.call_count // query.RANKING_CACHE_SIZE
            self.assertGreater(per_query, 0)
            query.run_request(INDEX, ranked(10))  # still kept, and now the most recent
            self.assertEqual(evaluate.call_count, query.RANKING_CACHE_SIZE * per_query)
            query.run_request(INDEX, ranked(99))  # evicts the least recently used: target 11
            query.run_request(INDEX, ranked(10))
            self.assertEqual(evaluate.call_count, (query.RANKING_CACHE_SIZE + 1) * per_query)
            query.run_request(INDEX, ranked(11))
            self.assertEqual(evaluate.call_count, (query.RANKING_CACHE_SIZE + 2) * per_query)


class Budget(unittest.TestCase):
    QUERIES = [
        {"mode": "starting_point", "targets": [{"fact": "first_order.effective_focal_length_mm", "target": 24}],
         "limit": 20},
        {"mode": "specification", "constraints": [{"fact": "aperture.f_number", "op": "lte", "value": 5}],
         "limit": 20, "detail": "full"},
        query.fixture_to_request(CASE),
        {"mode": "starting_point", "filters": {"facets": {"design_type": ["microscope_objective"]}}, "limit": 20},
    ]

    def test_budget_never_exceeded_and_progress(self) -> None:
        for budget in (2048, 3000, 4096, 6000, 9000, 16384, 32768, 65536):
            with self.subTest(budget=budget):
                try:
                    response = query.run_request(INDEX, {"queries": self.QUERIES, "max_output_bytes": budget})
                except LensError as error:
                    self.assertEqual(error.code, "OUTPUT_LIMIT_EXCEEDED")
                    self.assertGreater(error.details["required_bytes"], budget)
                    continue
                check_bounds(self, response)
                for entry in response["results"]:
                    if not entry["ok"]:
                        self.assertEqual(entry["error"]["code"], "OUTPUT_LIMIT_EXCEEDED")
                        continue
                    page = entry["result"]["page"]
                    listed = entry["result"]["total"]["listed"]
                    if listed > page["offset"]:
                        self.assertGreaterEqual(page["returned"], 1)
                    if page["returned"] < min(page["limit"], listed - page["offset"]):
                        self.assertTrue(response["bounds"]["truncated"])
                        self.assertIsNotNone(page["next_cursor"])

    def test_round_robin_and_continuation(self) -> None:
        response = query.run_request(INDEX, {"queries": self.QUERIES[:2], "max_output_bytes": 6000})
        check_bounds(self, response)
        self.assertTrue(response["bounds"]["truncated"])
        returned = [entry["result"]["page"]["returned"] for entry in response["results"]]
        self.assertTrue(all(n >= 1 for n in returned))
        first = response["results"][0]["result"]
        follow = query.run_request(INDEX, dict(self.QUERIES[0], cursor=first["page"]["next_cursor"]))
        self.assertEqual(follow["result"]["candidates"][0]["rank"]["position"], first["page"]["returned"] + 1)

    def test_skeleton_reservation(self) -> None:
        many = [copy.deepcopy(self.QUERIES[0]) for _ in range(20)]
        error = raises(self, "OUTPUT_LIMIT_EXCEEDED", query.run_request, INDEX,
                       {"queries": many, "max_output_bytes": 2048})
        self.assertGreater(error.details["required_bytes"], 2048)

    def test_compact_fallback_for_first_candidate(self) -> None:
        request = query.fixture_to_request(CASE)
        full_size = query.run_request(INDEX, request)["bounds"]["output_bytes"]
        response = query.run_request(INDEX, dict(request, max_output_bytes=max(2048, full_size - 200)))
        check_bounds(self, response)
        candidate = response["result"]["candidates"][0]
        self.assertTrue(candidate["compacted"])
        self.assertNotIn("facts", candidate)
        self.assertEqual(candidate["counts"]["MATCH"], 16)
        self.assertIsNone(response["result"]["page"]["next_cursor"])
        self.assertTrue(response["bounds"]["truncated"])

    def test_oversized_query_fails_alone_wherever_it_is(self) -> None:
        # A query whose compact first candidate cannot fit even alone fails by itself; a small
        # query before or after it keeps its candidate and the batch stays ok (amendment 10.14).
        big = {"mode": "specification", "filters": {"record_ids": [P2B]}, "limit": 1,
               "constraints": [{"id": f"c{i}", "fact": "first_order.effective_focal_length_mm", "op": "gte",
                                "value": 0} for i in range(200)]}
        small = {"mode": "starting_point", "limit": 1}
        alone = query.run_request(INDEX, {"queries": [small], "max_output_bytes": 8192})
        self.assertLess(alone["bounds"]["output_bytes"], 4096)
        for order in ((big, small), (small, big)):
            with self.subTest(first=order[0]["mode"]):
                response = query.run_request(INDEX, {"queries": list(order), "max_output_bytes": 8192})
                check_bounds(self, response)
                self.assertTrue(response["ok"])
                self.assertEqual(output.exit_code(response), 0)
                by_mode = {q["mode"]: entry for q, entry in zip(order, response["results"])}
                self.assertTrue(by_mode["starting_point"]["ok"])
                self.assertEqual(by_mode["starting_point"]["result"]["page"]["returned"], 1)
                failed = by_mode["specification"]
                self.assertFalse(failed["ok"])
                self.assertEqual(failed["error"]["code"], "OUTPUT_LIMIT_EXCEEDED")
                self.assertGreater(failed["error"]["details"]["required_bytes"], 8192)

    def test_batch_error_entries_clip_echoed_values(self) -> None:
        key = "bogus_" + "k" * 300000
        response = query.run_request(INDEX, {"queries": [{"mode": "x" * 300000}, {"mode": "specification", key: 1},
                                                         self.QUERIES[0]], "max_output_bytes": 4096})
        check_bounds(self, response)
        self.assertTrue(response["ok"])
        mode, unknown = response["results"][0]["error"], response["results"][1]["error"]
        self.assertEqual((mode["code"], mode["details"]["pointer"]), ("INVALID_REQUEST", "/queries/0/mode"))
        self.assertLess(len(mode["message"]), 300)
        self.assertEqual(unknown["code"], "INVALID_REQUEST")
        self.assertTrue(unknown["details"]["truncated"])
        self.assertLess(len(json.dumps(unknown)), 2048)
        self.assertGreaterEqual(response["results"][2]["result"]["page"]["returned"], 1)

    def test_batch_errors_are_entries(self) -> None:
        response = query.run_request(INDEX, {"queries": [self.QUERIES[0], {"mode": "specification"}]})
        self.assertTrue(response["ok"])
        bad = response["results"][1]
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error"]["details"]["pointer"], "/queries/1/constraints")
        failed = query.run_request(INDEX, {"queries": [{"mode": "x"}]})
        self.assertFalse(failed["ok"])
        self.assertEqual(output.exit_code(failed), 2)
        check_bounds(self, failed)


class ClosedSchema(unittest.TestCase):
    def expect(self, request: dict, code: str, pointer: str) -> LensError:
        error = raises(self, code, query.run_request, INDEX, request)
        self.assertEqual(error.details.get("pointer"), pointer, error.to_dict())
        return error

    def test_pointers_and_suggestions(self) -> None:
        base = {"mode": "specification", "constraints": [{"fact": "first_order.effective_focal_length_mm",
                                                          "op": "lte", "value": 30}]}
        error = self.expect(dict(base, constraint=[]), "INVALID_REQUEST", "/constraint")
        self.assertIn("constraints", error.details["did_you_mean"])
        self.expect(dict(base, filters={"facet": {}}), "INVALID_REQUEST", "/filters/facet")
        self.expect({"mode": "specification", "constraints": [
            {"scope": ["first_order"], "predicates": [{"path": "x", "op": "eq", "value": 1, "oops": 1}]}]},
            "INVALID_REQUEST", "/constraints/0/predicates/0/oops")
        error = self.expect({"mode": "specification", "constraints": [{"fact": "first_order.total_track_mm",
                                                                       "op": "lessthan", "value": 1}]},
                            "UNSUPPORTED_OPERATOR", "/constraints/0/op")
        self.assertEqual(error.exit_code, 2)
        self.expect({"constraints": []}, "INVALID_REQUEST", "/mode")
        self.expect({"mode": "specification"}, "INVALID_REQUEST", "/constraints")
        error = self.expect(dict(base, preferences={"fact": "first_order.total_track_mm", "direction": "ascending"}),
                            "INVALID_REQUEST", "/preferences")
        self.assertIn("list", error.hint)
        error = self.expect(dict(base, limit=51), "INVALID_REQUEST", "/limit")
        self.assertEqual(error.details["allowed"], {"min": 1, "max": 50})
        self.expect(dict(base, max_output_bytes=100), "INVALID_REQUEST", "/max_output_bytes")
        self.expect(dict(base, targets=[{"fact": "first_order.total_track_mm", "target": 1}]),
                    "INVALID_REQUEST", "/targets")
        self.expect(dict(base, evaluation_scope="all_configurations"), "INVALID_REQUEST", "/evaluation_scope")
        self.expect(dict(base, fields=["first_order.efl"]), "UNKNOWN_FIELD", "/fields/0")
        self.expect({"mode": "specification", "constraints": [{"fact": "performance.distortion_range", "op": "lte",
                                                               "value": 1}]},
                    "INVALID_REQUEST", "/constraints/0/fact")
        self.expect({"queries": [base], "max_output_bytes": 4096, "extra": 1}, "INVALID_REQUEST", "/extra")
        response = query.run_request(INDEX, {"queries": [dict(base, max_output_bytes=4096)]})
        self.assertEqual(response["results"][0]["error"]["details"]["pointer"], "/queries/0/max_output_bytes")
        raises(self, "INVALID_REQUEST", query.run_request, INDEX, [base])


class Serialization(unittest.TestCase):
    def test_error_envelope_is_bounded(self) -> None:
        cases = (
            LensError("INVALID_REQUEST", "unknown mode " + repr("x" * 300000), hint="h" * 5000,
                      details={"pointer": "/mode", "did_you_mean": ["y" * 100000], "actual": ["z"] * 50000}),
            LensError("BUILD_FAILED", "index build failed", hint="fix them", details={
                "errors": 80, "findings_omitted": 30,
                "findings": [{"severity": "error", "code": "INVALID_FIELD", "file": f"records/c/r{i}/record.json",
                              "field": "design", "message": "design must be an object", "expected": "an object",
                              "actual": [{"lens_type": "camera" * 50}] * 300} for i in range(50)]}),
        )
        for error in cases:
            for budget in (2048, 4096, 32768):
                with self.subTest(code=error.code, budget=budget):
                    envelope = output.bounded_error_response(error, budget)
                    self.assertLessEqual(len(output.serialize(envelope)), budget)
                    self.assertEqual(envelope["error"]["code"], error.code)
                    self.assertEqual(set(envelope["error"]), {"code", "message", "hint", "details"})
                    details = envelope["error"]["details"]
                    self.assertTrue(details["truncated"])
                    if error.code == "BUILD_FAILED":
                        self.assertEqual(len(details["findings"]) + details["findings_omitted"], 80)
                    else:
                        self.assertEqual(details["pointer"], "/mode")
        small = LensError("RECORD_NOT_FOUND", "no record 'x'", details={"did_you_mean": []})
        self.assertEqual(output.bounded_error_response(small, 2048), output.error_response(small))

    def test_ascii_wire_form_and_finalize(self) -> None:
        response = output.finalize({"ok": True, "result": {"title": "36 × 24 mm"}}, 2048)
        data = check_bounds(self, response)
        self.assertIn(b"\\u00d7", data)
        big = {"ok": True, "result": "x" * 5000}
        error = raises(self, "OUTPUT_LIMIT_EXCEEDED", output.finalize, big, 2048)
        self.assertEqual(error.details["required_bytes"], len(output.serialize(big)))

    def test_output_bytes_digit_boundary(self) -> None:
        for size in range(9900, 10100, 7):
            response = output.finalize({"ok": True, "result": "y" * size}, 262144)
            check_bounds(self, response)

    def test_exit_codes(self) -> None:
        self.assertEqual(output.exit_code({"ok": True}), 0)
        self.assertEqual(output.exit_code(output.error_response(LensError("SNAPSHOT_MISMATCH", "x"))), 4)

    def test_normalize_term_consistency(self) -> None:
        self.assertEqual(normalize_term("Cell Phone"), "cell_phone")


if __name__ == "__main__":
    unittest.main()
