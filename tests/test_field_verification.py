"""Recompute the field verification of the angular and finite field pilots from each record's own facts."""

import math
import unittest

from os_optics_lens.canonical import record_hash, sha256_lf
from corpus_samples import ROOT, corpus_records, read_json, record_dir

MATCHED = ("lens-1056945d282d", "lens-6d542e69dec8", "lens-c0bd2a047c90")
CLIPPED = ("lens-4b0f1b325f72",)
PILOT = MATCHED + CLIPPED
COLUMNS = ["field_deg", "status", "chief_ray_image_height_mm", "first_order_height_mm", "relative_difference",
           "chief_ray_angle_deg", "stop_offset_mm", "within_declared_aperture"]


def load(record_id):
    folder = record_dir(record_id)
    record = read_json(folder / "record.json")
    evidence = read_json(folder / "evidence.json")
    return folder, record, evidence, evidence["sections"]["field_verification"]


def compound_surface_sequence(project):
    """Every surface of the Project's one compound unit, in member order, named as the field check names them."""
    models = {entry["model_id"]: entry["model"] for entry in project["optical_models"]}
    [(unit, model)] = [(c["instance_id"], models[c["optical_model_id"]]) for c in project["components"]
                       if models.get(c.get("optical_model_id"), {}).get("model_kind") == "COMPOUND"]
    members = model["members"]
    positions = [member["pose"]["position_mm"][2] for member in members]
    if positions != sorted(positions):
        raise AssertionError(f"compound members are not listed in axial order: {positions}")
    sequence = []
    for member in members:
        member_model = models[member["model_id"]]
        if member_model["model_kind"] == "APERTURE_STOP":
            sequence.append(f"{unit}/{member['member_id']}-stop")
        elif member_model["model_kind"] == "SURFACE_SEQUENCE":
            sequence.extend(f"{unit}/{member['member_id']}-{surface['surface_id']}" for surface in member_model["surfaces"])
        else:
            raise AssertionError(f"member {member['member_id']} is a {member_model['model_kind']}")
    return sequence


def rows(section):
    return [dict(zip(section["columns"], row)) for row in section["rows"]]


class FieldVerificationPilot(unittest.TestCase):
    def test_evidence_is_bound_to_the_committed_project_and_revision(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                folder, record, evidence, section = load(record_id)
                self.assertEqual(record["record_hash"], record_hash(record))
                project_sha = sha256_lf((folder / "project.json").read_bytes())
                self.assertEqual(record["native_project"]["sha256"], project_sha)
                self.assertEqual(evidence["native_project_sha256"], project_sha)
                self.assertEqual(evidence["record_revision"], record["record_revision"])
                self.assertEqual(evidence["record_id"], record_id)
                self.assertIsNone(section["configuration_id"])
                evidence_sha = sha256_lf((folder / "evidence.json").read_bytes())
                path = (folder / "evidence.json").relative_to(ROOT).as_posix()
                self.assertEqual(record["evidence_extract"], {"path": path, "sha256": evidence_sha})
                self.assertEqual(record["field"]["verification"]["source"],
                                 {"path": path, "sha256": evidence_sha, "section": "field_verification"})

    def test_conditions_are_explicit(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                _, record, _, section = load(record_id)
                self.assertEqual(section["columns"], COLUMNS)
                self.assertEqual((section["field_kind"], record["field"]["kind"]), ("ANGULAR", "ANGULAR"))
                self.assertEqual((section["conjugate"], record["design"]["conjugate"]),
                                 ("INFINITE", "INFINITE_TO_FINITE"))
                self.assertEqual(section["image_plane"]["pose"], "native, unchanged")
                self.assertLess(abs(section["image_plane"]["paraxial_focus_from_plane_mm"]), 1e-5)
                self.assertEqual(section["aim"]["aimed_at"], "APERTURE_STOP_CENTRE")
                self.assertEqual(section["first_order_reference"]["kind"], "EFL_TAN_THETA")
                self.assertEqual(section["wavelength_medium"], "vacuum")
                self.assertIn(section["chief_ray_wavelength_nm"], [round(w, 6) for w in
                                                                    record["spectrum"]["sampling_wavelengths_nm"]])
                verification = record["field"]["verification"]
                self.assertEqual(verification["relative_tolerance"], section["relative_tolerance"])
                self.assertEqual(verification["wavelength_nm"], section["chief_ray_wavelength_nm"])
                self.assertEqual(section["mtf"], "not evaluated")

    def test_every_stated_field_point_is_checked(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                _, record, _, section = load(record_id)
                self.assertEqual([row["field_deg"] for row in rows(section)], record["field"]["field_points_deg"])
                self.assertEqual(max(record["field"]["field_points_deg"]), record["field"]["half_field_deg"])

    def test_first_order_comparison_recomputes_from_the_record(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                _, record, _, section = load(record_id)
                efl = record["first_order"]["effective_focal_length_mm"]["value"]
                self.assertAlmostEqual(section["first_order_reference"]["effective_focal_length_mm"] / efl, 1,
                                       delta=1e-8)
                differences = []
                for row in rows(section):
                    reference = efl * math.tan(math.radians(row["field_deg"]))
                    self.assertAlmostEqual(row["first_order_height_mm"], reference, delta=1e-7 * (1 + reference))
                    if row["status"] == "EVALUATED" and row["field_deg"] > 0:
                        relative = (row["chief_ray_image_height_mm"] - reference) / reference
                        self.assertAlmostEqual(row["relative_difference"], relative, delta=1e-7)
                        differences.append(abs(relative))
                self.assertAlmostEqual(section["maximum_absolute_relative_difference"], max(differences), delta=1e-7)

    def test_state_follows_arrival_aim_and_tolerance(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                _, record, _, section = load(record_id)
                tolerance = section["relative_tolerance"]
                aim = section["aim"]["tolerance_mm"]
                points = sorted(rows(section), key=lambda row: row["field_deg"])
                arrived = [row["status"] == "EVALUATED" for row in points]
                reproduced = all(abs(row["stop_offset_mm"]) <= aim
                                 and (row["relative_difference"] is None or abs(row["relative_difference"]) <= tolerance)
                                 for row in points)
                expected = "CLIPPED" if not all(arrived) else "MATCHED" if reproduced else "DIFFERS"
                self.assertEqual(expected, "MATCHED" if record_id in MATCHED else "CLIPPED")
                verification = record["field"]["verification"]
                self.assertEqual(section["state"], expected)
                self.assertEqual(verification["state"], expected)
                self.assertEqual(record["validation"]["field"], expected)
                self.assertEqual(record["field"]["basis"], "SOURCE_STATED")
                if expected == "CLIPPED":
                    verified = 0.0
                    for row, ok in zip(points, arrived):
                        if not ok:
                            break
                        verified = row["field_deg"]
                    self.assertEqual(verification["verified_half_field_deg"], verified)
                else:
                    self.assertNotIn("verified_half_field_deg", verification)

    def test_a_field_point_that_does_not_arrive_names_where_it_stops(self):
        _, _, _, section = load("lens-4b0f1b325f72")
        missing = [row["field_deg"] for row in rows(section) if row["status"] != "EVALUATED"]
        self.assertEqual(missing, [30.0])
        self.assertEqual([(item["field_deg"], item["reason"], item["termination"]) for item in section["not_arrived"]],
                         [(30.0, "NO_ARRIVAL", "CLIPPED")])

    def test_image_circle_comes_only_from_a_matched_field(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                _, record, _, section = load(record_id)
                circle = record.get("image_format", {}).get("image_circle_diameter_mm")
                if record_id in CLIPPED:
                    self.assertIsNone(circle)
                    continue
                largest = max(rows(section), key=lambda row: row["field_deg"])
                self.assertEqual(circle["value"], 2 * largest["chief_ray_image_height_mm"])
                self.assertEqual((circle["basis"], circle["eligible_for"]), ("PROJECT_DERIVED", "DISCOVERY_ONLY"))
                self.assertEqual(circle["conditions"]["field_deg"], largest["field_deg"])
                self.assertEqual(circle["conditions"]["wavelength_nm"], section["chief_ray_wavelength_nm"])
                self.assertEqual(circle["source"], record["field"]["verification"]["source"])

    def test_retrieval_indexes_the_circle_as_discovery_only_and_no_field_or_cra_fact(self):
        indexed = corpus_records()
        for record_id in PILOT:
            with self.subTest(record=record_id):
                facts = {fact["fact_key"]: fact for fact in indexed[record_id].facts[""]}
                self.assertFalse([key for key in facts if key.startswith("field.")])
                self.assertFalse([key for key in facts if "chief_ray" in key])
                circle = facts.get("image_format.image_circle_diameter_mm")
                if record_id in CLIPPED:
                    self.assertIsNone(circle)
                else:
                    self.assertEqual((circle["basis_class"], circle["eligible_for"]),
                                     ("PROJECT_DERIVED", "DISCOVERY_ONLY"))


LINE_COLUMNS = ["wavelength_nm", "field_deg", "outcome", "chief_ray_image_height_mm", "first_order_height_mm",
                "relative_difference", "stop_offset_mm", "within_declared_aperture", "surfaces_met",
                "stopped_at_surface"]


class FieldVerificationLines(unittest.TestCase):
    """The per-line retrace (#245): every sampling wavelength, the surface sequence and the d-line reproduction."""

    def lines(self, record_id):
        _, record, evidence, section = load(record_id)
        return record, section, evidence["sections"]["field_verification_lines"]

    def test_each_sampling_wavelength_traces_every_stated_point(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                record, _, lines = self.lines(record_id)
                self.assertEqual(lines["columns"], LINE_COLUMNS)
                self.assertEqual(lines["wavelengths_nm"], record["spectrum"]["sampling_wavelengths_nm"])
                self.assertEqual(lines["wavelength_medium"], "vacuum")
                self.assertEqual(lines["aim"]["aimed_at"], "APERTURE_STOP_CENTRE")
                expected = [(w, f) for w in lines["wavelengths_nm"] for f in record["field"]["field_points_deg"]]
                self.assertEqual([(row["wavelength_nm"], row["field_deg"]) for row in rows(lines)], expected)
                self.assertIn("field_verification_lines", record["field"]["verification"]["wavelength_aggregation"])

    def test_outcome_follows_the_surface_sequence(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                _, _, lines = self.lines(record_id)
                count = len(lines["surface_sequence"])
                self.assertEqual(len(set(lines["surface_sequence"])), count)
                aim = lines["aim"]["tolerance_mm"]
                for row in rows(lines):
                    self.assertLessEqual(abs(row["stop_offset_mm"]), aim)
                    if row["outcome"] == "TRANSMITTED":
                        self.assertEqual(row["surfaces_met"], count)
                        self.assertIsNone(row["stopped_at_surface"])
                        if row["field_deg"] > 0:
                            reference = row["first_order_height_mm"]
                            relative = (row["chief_ray_image_height_mm"] - reference) / reference
                            self.assertAlmostEqual(row["relative_difference"], relative, delta=1e-7)
                    else:
                        self.assertEqual(row["outcome"], "NOT_TRANSMITTED")
                        self.assertLess(row["surfaces_met"], count)
                        self.assertEqual(row["stopped_at_surface"], lines["surface_sequence"][row["surfaces_met"]])

    def test_surface_sequence_is_every_surface_of_the_committed_compound_model(self):
        # Re-derived offline from project.json (#301): the compound unit's members in order, each surface of a
        # surface-sequence member as UNIT/MEMBER-SURFACE and an aperture-stop member as UNIT/MEMBER-stop.
        for record_id in PILOT:
            with self.subTest(record=record_id):
                folder, _, _, _ = load(record_id)
                _, _, lines = self.lines(record_id)
                self.assertEqual(lines["surface_sequence"], compound_surface_sequence(read_json(folder / "project.json")))

    def test_matched_records_transmit_within_tolerance_at_every_line(self):
        for record_id in MATCHED:
            with self.subTest(record=record_id):
                _, _, lines = self.lines(record_id)
                for row in rows(lines):
                    self.assertEqual(row["outcome"], "TRANSMITTED")
                    if row["relative_difference"] is not None:
                        self.assertLessEqual(abs(row["relative_difference"]), lines["relative_tolerance"])

    def test_the_clipped_point_stops_at_the_same_surface_at_every_line(self):
        _, _, lines = self.lines("lens-4b0f1b325f72")
        stopped = [(row["field_deg"], row["stopped_at_surface"]) for row in rows(lines)
                   if row["outcome"] != "TRANSMITTED"]
        self.assertEqual(stopped, [(30.0, "LENS/L3-S2")] * 3)

    def test_d_line_rows_reproduce_the_field_verification(self):
        for record_id in PILOT:
            with self.subTest(record=record_id):
                _, section, lines = self.lines(record_id)
                d_line = lines["reproduces_field_verification"]["wavelength_nm"]
                stored = {row["field_deg"]: row for row in rows(section)}
                worst = 0.0
                for row in rows(lines):
                    if row["wavelength_nm"] == d_line and row["outcome"] == "TRANSMITTED":
                        worst = max(worst, abs(row["chief_ray_image_height_mm"]
                                               - stored[row["field_deg"]]["chief_ray_image_height_mm"]))
                self.assertEqual(worst, lines["reproduces_field_verification"]["maximum_absolute_height_difference_mm"])
                self.assertLess(worst, 1e-6)


class FiniteFieldPilot(unittest.TestCase):
    """Finite-conjugate evidence keeps the two height conventions separate."""

    def test_internal_focus_stop_and_field_states(self):
        folder = record_dir("lens-932fc637fadd")
        project = read_json(folder / "project.json")
        record = read_json(folder / "record.json")
        evidence = read_json(folder / "evidence.json")
        [iris] = [entry["model"] for entry in project["optical_models"]
                  if entry["model"]["model_kind"] == "APERTURE_STOP"]
        self.assertGreater(float(iris["edge_radius_mm"]), float(iris["opening_radius_mm"]))
        self.assertEqual(len(record["configurations"]), 2)
        for cfg in record["configurations"]:
            stated = cfg["aperture"]["stop_opening_diameter_mm"]
            self.assertEqual(stated["basis"], "PROJECT_DERIVED")
            self.assertIs(stated["system_aperture"], True)
            self.assertEqual(stated["value"], 2 * float(iris["opening_radius_mm"]))
            section = evidence["sections"][cfg["field"]["verification"]["source"]["section"]]
            self.assertEqual(section["configuration_id"], cfg["configuration_id"])
            self.assertEqual(section["field_kind"], cfg["field"]["kind"])
            self.assertEqual(section["image_plane"]["origin_mm"], project["observations"][0]["pose"]["position_mm"])

    def test_finite_reference_and_plane(self):
        for rid, configuration, kind in (
            ("lens-932fc637fadd", "Close", "OBJECT_HEIGHT"),
            ("lens-f2b387d329d1", None, "IMAGE_HEIGHT"),
        ):
            with self.subTest(record_id=rid):
                folder = record_dir(rid)
                record = read_json(folder / "record.json")
                project = read_json(folder / "project.json")
                evidence = read_json(folder / "evidence.json")
                self.assertEqual(record["record_hash"], record_hash(record))
                self.assertEqual(evidence["record_revision"], record["record_revision"])
                self.assertEqual(evidence["native_project_sha256"], sha256_lf((folder / "project.json").read_bytes()))
                source = next(c for c in project["components"] if c["instance_id"] == "SRC")
                field = record.get("field")
                pupil = project["system_aperture"]
                pose = source["nominal_pose"]
                if configuration:
                    cfg = next(c for c in project["configurations"] if c["configuration_id"] == configuration)
                    pupil = cfg["system_aperture"]
                    pose = next(c["nominal_pose"] for c in cfg["component_poses"] if c["instance_id"] == "SRC")
                    field = next(c["field"] for c in record["configurations"] if c["configuration_id"] == configuration)
                verification = field["verification"]
                self.assertEqual(verification["source"]["sha256"], sha256_lf((folder / "evidence.json").read_bytes()))
                section = evidence["sections"][verification["source"]["section"]]
                self.assertEqual(section["configuration_id"], configuration)
                self.assertEqual(section["field_kind"], kind)
                self.assertEqual(section["conjugate"], "FINITE")
                self.assertEqual(pupil["object_conjugate"], "FINITE")
                aperture = record.get("aperture")
                if configuration:
                    aperture = next(c["aperture"] for c in record["configurations"]
                                    if c["configuration_id"] == configuration)
                self.assertEqual(pupil["kind"], "FLOAT_BY_STOP")
                self.assertEqual([k for k, fact in aperture.items() if fact.get("system_aperture")],
                                 ["stop_opening_diameter_mm"])
                [stop] = [m["model"] for m in project["optical_models"] if m["model"]["model_kind"] == "APERTURE_STOP"]
                self.assertEqual(aperture["stop_opening_diameter_mm"]["value"], 2 * float(stop["opening_radius_mm"]))
                self.assertEqual(section["aim"]["aimed_at"], "APERTURE_STOP_CENTRE")
                self.assertEqual(section["axial_object_point_mm"], pose["position_mm"])
                self.assertEqual(section["image_plane"]["origin_mm"], project["observations"][0]["pose"]["position_mm"])
                self.assertEqual(section["chief_ray_wavelength_nm"], pupil["primary_wavelength_nm"])
                self.assertEqual(section["state"], verification["state"])
                column = "object_height_mm" if kind == "OBJECT_HEIGHT" else "requested_image_height_mm"
                self.assertEqual([row[column] for row in rows(section)], field["field_points_mm"])
                differences = []
                failed = []
                for point in rows(section):
                    target = point[column]
                    if kind == "OBJECT_HEIGHT":
                        target = abs(target * section["first_order_reference"]["chief_ray_magnification"])
                    self.assertAlmostEqual(point["first_order_height_mm"], target)
                    if point["status"] != "EVALUATED":
                        failed.append(point[column])
                        self.assertIsNone(point["chief_ray_image_height_mm"])
                        if kind == "IMAGE_HEIGHT":
                            self.assertIsNone(point["solved_object_height_mm"])
                        continue
                    self.assertLessEqual(abs(point["stop_offset_mm"]), section["aim"]["tolerance_mm"])
                    if kind == "IMAGE_HEIGHT":
                        self.assertIsNotNone(point["solved_object_height_mm"])
                        self.assertAlmostEqual(point["chief_ray_image_height_mm"], target,
                                               delta=section["height_tolerance_mm"])
                    if target:
                        diff = (point["chief_ray_image_height_mm"] - target) / target
                        differences.append(abs(diff))
                        self.assertAlmostEqual(diff, point["relative_difference"])
                self.assertEqual(failed, [f["value"] for f in section.get("not_evaluated", [])])
                self.assertEqual(section["state"], "CLIPPED" if failed else "MATCHED")
                self.assertLessEqual(max(differences), verification["relative_tolerance"])
                self.assertAlmostEqual(max(differences), verification["maximum_absolute_relative_difference"])
                self.assertNotIn("image_circle_diameter_mm", record.get("image_format", {}))
                self.assertEqual(section["mtf"], "not evaluated")


if __name__ == "__main__":
    unittest.main()
