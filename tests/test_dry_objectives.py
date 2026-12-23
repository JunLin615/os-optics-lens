"""Verify dry objective configurations, evidence integrity, derived quantities and family membership."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import unittest

from corpus_samples import ROOT as REPO, samples

RECORD_HASH_METHOD = ("SHA-256 over parsed JSON with record_hash and record_hash_method removed: "
                      "json.dumps(body, sort_keys=True, ensure_ascii=False) encoded as UTF-8, no trailing newline.")


def record_dirs():
    return [folder for folder, _ in samples(2)]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class RecordFiles(unittest.TestCase):
    def test_every_record_directory_has_its_three_files(self):
        dirs = record_dirs()
        self.assertTrue(dirs, "no record directories found")
        for d in dirs:
            for name in ("project.json", "record.json", "evidence.json"):
                self.assertTrue((d / name).exists(), f"{d.name} is missing {name}")

    def test_record_hash_recomputes(self):
        for d in record_dirs():
            rec = load(d / "record.json")
            body = {k: v for k, v in rec.items() if k not in ("record_hash", "record_hash_method")}
            digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
            self.assertEqual(digest, rec["record_hash"], f"{d.name}: record_hash does not recompute")
            self.assertEqual(rec["record_hash_method"], RECORD_HASH_METHOD)

    def test_pinned_hashes_match_the_committed_bytes(self):
        for d in record_dirs():
            rec = load(d / "record.json")
            project = (d / "project.json").read_bytes().replace(b"\r\n", b"\n")
            evidence = (d / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
            self.assertEqual(hashlib.sha256(project).hexdigest(), rec["native_project"]["sha256"],
                             f"{d.name}: Project hash")
            self.assertEqual(hashlib.sha256(evidence).hexdigest(),
                             rec["evidence_extract"]["sha256"], f"{d.name}: evidence hash")

    def test_paths_point_at_the_committed_files(self):
        for d in record_dirs():
            rec = load(d / "record.json")
            self.assertEqual(rec["native_project"]["path"], (d / "project.json").relative_to(REPO).as_posix())
            self.assertEqual(rec["evidence_extract"]["path"],
                             (d / "evidence.json").relative_to(REPO).as_posix())


class RecordSemantics(unittest.TestCase):
    def test_native_validation_states(self):
        for d in record_dirs():
            v = load(d / "record.json")["validation"]
            self.assertEqual(v["project_check"], "ACCEPTED", d.name)
            self.assertEqual(v["optical_solids"], "VALID", d.name)
            self.assertEqual(v["paraxial"], "MATCHED", d.name)

    def test_paraxial_focal_length_matches_the_nominal_design(self):
        for folder, record in samples(2):
            first = record["first_order"]
            nominal = first["nominal_effective_focal_length_mm"]["value"]
            focal = first["engine_check"]["effective_focal_length_mm"]
            self.assertAlmostEqual(focal, nominal, delta=0.005 + 0.005 * abs(nominal), msg=folder.name)

    def test_a_record_never_claims_a_stop_dependent_match(self):
        for d in record_dirs():
            av = load(d / "record.json")["design"]["aperture_validity"]
            self.assertFalse(av["satisfies_stop_dependent_constraints"], d.name)
            if av["state"] == "NO_STOP":
                self.assertFalse(av["eligible_for_stop_dependent_evaluation"], d.name)

    def test_a_record_never_claims_continuous_coverage(self):
        for d in record_dirs():
            cov = load(d / "record.json")["spectrum"]["continuous_coverage_nm"]
            self.assertEqual(cov["state"], "UNCONFIRMED", d.name)
            self.assertIsNone(cov["min_nm"], d.name)
            self.assertIsNone(cov["max_nm"], d.name)

    def test_derived_values_say_they_are_derived(self):
        for d in record_dirs():
            rec = load(d / "record.json")
            na = (rec.get("aperture") or {}).get("object_numerical_aperture")
            if na and na["basis"] == "DERIVED":
                self.assertIn("derived", na["definition"].lower(), d.name)
            codes = {a["code"] for a in rec["approximations"]}
            ev = load(d / "evidence.json")
            if ev["sections"]["derivation"]["clear_apertures"].startswith("DERIVED"):
                self.assertIn("CLEAR_APERTURES_DERIVED", codes, d.name)


class FamilyAndManifest(unittest.TestCase):
    def test_family_membership_groups_without_merging(self):
        fams = {}
        for d in record_dirs():
            rec = load(d / "record.json")
            fams.setdefault(rec["design"]["design_family_id"], []).append(rec["record_id"])
        self.assertEqual(sorted(map(len, fams.values())), [2, 8])
        for ids in fams.values():
            self.assertEqual(len(ids), len(set(ids)))


# The engine launches no pupil rays from a Gaussian whose far-field half angle exceeds this (GAUSSIAN_HIGH_NA).
GAUSSIAN_SCOPE_RAD = 0.3


def far_field_half_angle(model, n=1.000273):
    return model["m2"] * model["wavelength_nm"] * 1e-6 / (math.pi * n * model["waist_radius_mm"])


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "the pupil-ray trace requires os-optics")
class EvaluationSource(unittest.TestCase):
    def test_every_in_scope_source_delivers_its_pupil_rays(self):
        from os_optics.local import EvaluationSession

        session = EvaluationSession()
        checked = 0
        for d in record_dirs():
            project = load(d / "project.json")
            (source,) = [c for c in project["components"] if c["optical_role"] == "source"]
            if far_field_half_angle(source["source_model"]) > GAUSSIAN_SCOPE_RAD:
                continue
            checked += 1
            with self.subTest(record=d.name):
                (arrival,) = session.evaluate(project).results().monitor("exit_collimation")["arrivals"]
                self.assertGreater(arrival["pupil_ray_count"], 0)
                self.assertEqual(arrival["pupil_rays_arrived"], arrival["pupil_ray_count"])
        self.assertEqual(checked, 7)


if __name__ == "__main__":
    unittest.main()
