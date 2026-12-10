"""Configuration semantics end to end (SPEC section 2.3, 6.4; amendments 10.5, section 9).

A synthetic record_schema_version 1.1 record carries two native configurations `Wide`/`Tele`.
Search must evaluate every hard constraint against one configuration view, report native ids, and
never MATCH a record because different configurations satisfy different constraints. Build-time
configuration findings (CONFIGURATION_UNMAPPED / UNKNOWN / PROJECT_CONFIGURATION_INVALID /
top-level inheritance) are covered in test_build_foundation.ConfigurationTests and re-checked here
through the public build API.
"""

from __future__ import annotations

import copy
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from os_optics_lens import query  # noqa: E402
from os_optics_lens.build import build_index  # noqa: E402
from os_optics_lens.errors import LensError  # noqa: E402
from os_optics_lens.store import open_index  # noqa: E402

_spec = importlib.util.spec_from_file_location("_build_foundation_helpers", ROOT / "tests/test_build_foundation.py")
helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helpers)

ALL = ["MATCH", "UNCONFIRMED", "DOES_NOT_MATCH"]
EFL = "first_order.effective_focal_length_mm"
HALF_FIELD = "field.half_field_deg"


ZOOM_ID = "lens-ab0000000001"
PRIME_ID = "lens-ab0000000002"
PLAIN_ID = "lens-ab0000000003"
FOCUS_ID = "lens-ab0000000004"
INVALID_ID = "lens-ab0000000005"
UNMAPPED_ID = "lens-ab0000000006"
UNKNOWN_ID = "lens-ab0000000007"
INHERITS_ID = "lens-ab0000000008"


def two_configurations(record: dict) -> None:
    """Wide: EFL 50 mm, half field 23 deg. Tele: EFL 100 mm, half field 12 deg."""
    record["record_schema_version"] = "1.1"
    record["design"].pop("conjugate")
    record["design"]["configuration_count"] = 2
    first_order, aperture, field = record.pop("first_order"), record.pop("aperture"), record.pop("field")
    performance = record.pop("performance")
    wide = {"configuration_id": "Wide", "conjugate": "INFINITE_TO_FINITE", "first_order": first_order,
            "aperture": aperture, "field": field, "performance": performance}
    tele = copy.deepcopy(wide)
    tele.update(configuration_id="Tele", label="tele end")
    tele["first_order"]["effective_focal_length_mm"]["value"] = 100.0
    tele["field"]["half_field_deg"] = 12.0
    record["configurations"] = [wide, tele]


class ConfigurationSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name) / "corpus"
        corpus = helpers.SynthCorpus(root)
        project = helpers.minimal_project([{"configuration_id": "Wide", "label": "wide end"},
                                           {"configuration_id": "Tele"}])
        corpus.add(ZOOM_ID, project=project, mutate=two_configurations)
        corpus.add(PRIME_ID, project=helpers.minimal_project([{"configuration_id": "Only", "label": "the one"}]))
        corpus.add(PLAIN_ID)
        cls.index_path = Path(cls._tmp.name) / "index.sqlite"
        result = build_index(root, cls.index_path)
        assert (result.records, result.configurations) == (3, 4), result.to_dict()
        cls.index = open_index(cls.index_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.index.close()
        cls._tmp.cleanup()

    def search(self, constraints: list[dict], **extra) -> dict:
        request = {"mode": "specification", "filters": {"record_ids": [ZOOM_ID]}, "constraints": constraints,
                   "include": ALL, **extra}
        [candidate] = query.search(self.index, request)["result"]["candidates"]
        return candidate

    def test_no_cross_configuration_match(self) -> None:
        constraints = [{"id": "short", "fact": EFL, "op": "lte", "value": 60},
                       {"id": "narrow", "fact": HALF_FIELD, "op": "lte", "value": 15}]
        candidate = self.search(constraints)
        self.assertEqual(candidate["outcome"], "DOES_NOT_MATCH")
        self.assertEqual(candidate["counts"], {"MATCH": 1, "UNCONFIRMED": 0, "DOES_NOT_MATCH": 1})
        self.assertIn(candidate["configuration_id"], ("Wide", "Tele"))
        others = candidate["other_configurations"]
        self.assertEqual(len(others), 1)
        self.assertEqual({candidate["configuration_id"], others[0]["configuration_id"]}, {"Wide", "Tele"})
        self.assertEqual(others[0]["outcome"], "DOES_NOT_MATCH")
        default = query.search(self.index, {"mode": "specification", "filters": {"record_ids": [ZOOM_ID]},
                                            "constraints": constraints})
        self.assertEqual(default["result"]["candidates"], [])

    def test_best_configuration_carries_native_id(self) -> None:
        candidate = self.search([{"id": "long", "fact": EFL, "op": "gte", "value": 90}])
        self.assertEqual((candidate["outcome"], candidate["configuration_id"]), ("MATCH", "Tele"))
        self.assertEqual([(o["configuration_id"], o["outcome"]) for o in candidate["other_configurations"]],
                         [("Wide", "DOES_NOT_MATCH")])
        candidate = self.search([{"id": "both", "fact": EFL, "op": "between_inclusive", "value": [40, 110]}])
        self.assertEqual((candidate["outcome"], candidate["configuration_id"]), ("MATCH", "Wide"))

    def test_both_constraints_in_one_configuration(self) -> None:
        candidate = self.search([{"id": "long", "fact": EFL, "op": "gte", "value": 90},
                                 {"id": "narrow", "fact": HALF_FIELD, "op": "lte", "value": 15}])
        self.assertEqual((candidate["outcome"], candidate["configuration_id"]), ("MATCH", "Tele"))

    def test_outcome_tie_prefers_more_match_constraints(self) -> None:
        # §6.4: equal outcomes are broken by more MATCH, then fewer DOES_NOT_MATCH, before
        # preferences and the ordinal. Both configurations fail EFL >= 200; only Tele (12 deg)
        # meets the half field, so Tele is reported even though Wide comes first and the
        # ascending EFL preference favours Wide (50 mm).
        constraints = [{"id": "very_long", "fact": EFL, "op": "gte", "value": 200},
                       {"id": "narrow", "fact": HALF_FIELD, "op": "lte", "value": 15}]
        for extra in ({}, {"preferences": [{"fact": EFL, "direction": "ascending"}]}):
            with self.subTest(**extra):
                candidate = self.search(constraints, **extra)
                self.assertEqual((candidate["outcome"], candidate["configuration_id"]), ("DOES_NOT_MATCH", "Tele"))
                self.assertEqual(candidate["counts"], {"MATCH": 1, "UNCONFIRMED": 0, "DOES_NOT_MATCH": 1})
                self.assertEqual(candidate["constraints"]["narrow"], "MATCH")
                self.assertEqual([c["constraint"] for c in candidate["shortfalls"]], ["very_long"])
                self.assertEqual(candidate["other_configurations"],
                                 [{"configuration_id": "Wide", "outcome": "DOES_NOT_MATCH",
                                   "counts": {"MATCH": 0, "UNCONFIRMED": 0, "DOES_NOT_MATCH": 2}}])

    def test_starting_point_picks_nearest_configuration(self) -> None:
        response = query.search(self.index, {"mode": "starting_point", "filters": {"record_ids": [ZOOM_ID]},
                                             "targets": [{"fact": EFL, "target": 95, "tolerance": 5}]})
        [candidate] = response["result"]["candidates"]
        self.assertEqual(candidate["configuration_id"], "Tele")
        self.assertAlmostEqual(candidate["shortfalls"][0]["deviation"], 5.0)

    def test_single_native_configuration_and_project_as_written(self) -> None:
        response = query.search(self.index, {"mode": "specification", "filters": {"record_ids": [PRIME_ID, PLAIN_ID]},
                                             "constraints": [{"fact": EFL, "op": "lte", "value": 60}]})
        ids = {c["record_id"]: c["configuration_id"] for c in response["result"]["candidates"]}
        self.assertEqual(ids, {PRIME_ID: "Only", PLAIN_ID: None})
        inspected = query.inspect(self.index, PRIME_ID)["result"]
        self.assertEqual(inspected["configurations"][0]["configuration_id"], "Only")
        self.assertIs(inspected["configurations"][0]["native"], True)

    def test_compare_and_inspect_by_configuration(self) -> None:
        rows = query.compare(self.index, [f"{ZOOM_ID}@Wide", f"{ZOOM_ID}@Tele"], fields=[EFL])["result"]["rows"]
        self.assertEqual([v["value"] for v in rows[0]["values"]], [50.0, 100.0])
        # Distinctness is checked on the resolved configuration: `zoom` is `zoom@Wide`.
        with self.assertRaises(LensError) as caught:
            query.compare(self.index, [f"{ZOOM_ID}@Wide", ZOOM_ID], fields=[EFL])
        self.assertEqual((caught.exception.code, caught.exception.details["pointer"]), ("INVALID_REQUEST", "/refs/1"))
        inspected = query.inspect(self.index, ZOOM_ID, configuration="Tele", fields=[EFL])["result"]
        self.assertEqual(inspected["configuration"]["configuration_id"], "Tele")
        self.assertEqual(inspected["fields"][EFL]["value"]["value"], 100.0)
        with self.assertRaises(LensError) as caught:
            query.inspect(self.index, ZOOM_ID, configuration="Mid")
        self.assertEqual(caught.exception.code, "CONFIGURATION_NOT_FOUND")
        project = query.project_metadata(self.index, ZOOM_ID)
        self.assertEqual(project["native_configuration_ids"], ["Wide", "Tele"])


def focus_configurations(record: dict) -> None:
    """Infinity focus and a 1 m focus. Only the entries state `conjugate`, and the last one differs."""
    two_configurations(record)
    infinity, focus = record["configurations"]
    infinity["configuration_id"] = "Infinity"
    focus.update(configuration_id="Focus1m", label="focused at 1 m", conjugate="FINITE_TO_FINITE")


class PerConfigurationConjugate(unittest.TestCase):
    """An entry's `conjugate` replaces `design.conjugate` (docs/RECORD_FORMAT.md, schema 1.1)."""

    CONJUGATE = "design.conjugate"

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name) / "corpus"
        corpus = helpers.SynthCorpus(root)
        project = helpers.minimal_project([{"configuration_id": "Infinity"}, {"configuration_id": "Focus1m"}])
        cls.record = corpus.add(FOCUS_ID, project=project, mutate=focus_configurations)
        if "conjugate" in cls.record["design"]:
            raise RuntimeError("the synthetic record must state conjugate only per configuration")
        index_path = Path(cls._tmp.name) / "index.sqlite"
        build_index(root, index_path)
        cls.index = open_index(index_path)
        spec = importlib.util.spec_from_file_location("_mirrorless_reference_conjugate",
                                                      ROOT / "tests/test_mirrorless_acceptance.py")
        cls.reference = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.reference)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.index.close()
        cls._tmp.cleanup()

    def outcomes(self, value: str) -> dict:
        """Production outcome per configuration for `design.conjugate eq value`."""
        request = {"mode": "specification", "filters": {"record_ids": [FOCUS_ID]}, "include": ALL,
                   "constraints": [{"id": "conjugate", "fact": self.CONJUGATE, "op": "eq", "value": value}]}
        [candidate] = query.search(self.index, request)["result"]["candidates"]
        produced = {candidate["configuration_id"]: candidate["outcome"]}
        produced.update((o["configuration_id"], o["outcome"]) for o in candidate.get("other_configurations", []))
        return produced

    def test_views_carry_each_entry_conjugate(self) -> None:
        views = {c["configuration_id"]: c["view"] for c in self.index.iter_configurations()}
        self.assertEqual({cid: view["design"].get("conjugate") for cid, view in views.items()},
                         {"Infinity": "INFINITE_TO_FINITE", "Focus1m": "FINITE_TO_FINITE"})
        for cid, expected in (("Infinity", "INFINITE_TO_FINITE"), ("Focus1m", "FINITE_TO_FINITE")):
            inspected = query.inspect(self.index, FOCUS_ID, configuration=cid, fields=[self.CONJUGATE])["result"]
            self.assertEqual(inspected["design"]["conjugate"], expected)
            self.assertEqual(inspected["fields"][self.CONJUGATE]["value"], expected)
        rows = query.compare(self.index, [f"{FOCUS_ID}@Infinity", f"{FOCUS_ID}@Focus1m"], fields=[self.CONJUGATE])["result"]["rows"]
        self.assertEqual([v["value"] for v in rows[0]["values"]], ["INFINITE_TO_FINITE", "FINITE_TO_FINITE"])
        response = query.search(self.index, {"mode": "starting_point", "filters": {
            "record_ids": [FOCUS_ID], "facets": {"conjugate": ["finite_to_finite"]}},
            "targets": [{"fact": EFL, "target": 50, "tolerance": 60}]})
        self.assertEqual([c["configuration_id"] for c in response["result"]["candidates"]], ["Focus1m"])

    def test_search_and_reference_agree_per_configuration(self) -> None:
        views = {c["configuration_id"]: c["view"] for c in self.index.iter_configurations()}
        for value, expected in (("INFINITE_TO_FINITE", {"Infinity": "MATCH", "Focus1m": "DOES_NOT_MATCH"}),
                                ("FINITE_TO_FINITE", {"Infinity": "DOES_NOT_MATCH", "Focus1m": "MATCH"})):
            with self.subTest(value=value):
                self.assertEqual(self.outcomes(value), expected)
                constraint = {"id": "conjugate", "scope": ["design"],
                              "predicates": [{"path": "conjugate", "op": "eq", "value": value}]}
                self.assertEqual({cid: self.reference.evaluate(view, constraint) for cid, view in views.items()},
                                 expected)
                # A reader of record.json that ignores the configuration views has no conjugate.
                self.assertEqual(self.reference.evaluate(self.record, constraint), "UNCONFIRMED")


class ConfigurationBuildErrors(unittest.TestCase):
    def test_unmapped_and_unknown_fail_the_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "corpus"
            corpus = helpers.SynthCorpus(root)
            corpus.add(UNMAPPED_ID, project=helpers.minimal_project([{"configuration_id": "A"},
                                                                   {"configuration_id": "B"}]))

            def unknown(record: dict) -> None:
                two_configurations(record)
                record["configurations"][1]["configuration_id"] = "Ghost"

            corpus.add(UNKNOWN_ID, project=helpers.minimal_project([{"configuration_id": "Wide"},
                                                                  {"configuration_id": "Tele"}]), mutate=unknown)
            corpus.add(INVALID_ID, project=helpers.minimal_project([{"configuration_id": "nul"}]))

            def inherits(record: dict) -> None:
                record["record_schema_version"] = "1.1"
                record["configurations"] = [{"configuration_id": "A"}]

            corpus.add(INHERITS_ID, project=helpers.minimal_project([{"configuration_id": "A"}]), mutate=inherits)
            with self.assertRaises(LensError) as caught:
                build_index(root, Path(tmp) / "index.sqlite")
            self.assertEqual(caught.exception.code, "BUILD_FAILED")
            found = {(f["code"], f["record_id"]) for f in caught.exception.details["findings"]}
            for expected in (("CONFIGURATION_UNMAPPED", UNMAPPED_ID), ("CONFIGURATION_UNKNOWN", UNKNOWN_ID),
                             ("PROJECT_CONFIGURATION_INVALID", INVALID_ID), ("INVALID_FIELD", INHERITS_ID)):
                self.assertIn(expected, found)
            self.assertFalse((Path(tmp) / "index.sqlite").exists())


if __name__ == "__main__":
    unittest.main()
