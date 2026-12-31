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
            # The two-decimal nominal EFL of this objective is 17.95 mm.
            # Its fitted glass model gives 17.92847 mm at the configured line.
            expected = "DIFFERS" if d.name == "lens-1de563c73ec8" else "MATCHED"
            self.assertEqual(v["paraxial"], expected, d.name)

    def test_paraxial_focal_length_matches_the_nominal_design(self):
        for folder, record in samples(2):
            first = record["first_order"]
            nominal = first["nominal_effective_focal_length_mm"]["value"]
            focal = first["engine_check"]["effective_focal_length_mm"]
            self.assertEqual(first["nominal_effective_focal_length_mm"]["engine_value_mm"], focal)
            if folder.name == "lens-1de563c73ec8":
                self.assertAlmostEqual(focal, 17.9284705713, places=8)
                self.assertGreater(abs(focal - nominal), 0.005)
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


def _index(material, wavelength_um):
    d = material["dispersion"]
    if d["kind"] == "CONSTANT_INDEX":
        return float(d["refractive_index"])
    l2 = wavelength_um * wavelength_um
    return math.sqrt(1 + sum(float(b) * l2 / (l2 - float(c)) for b, c in zip(d["b"], d["c_um2"])))


def marginal_ray_clips(project, na):
    """Meridional real ray from the axial object point at the given object-side NA through the LENS unit's spherical
    and plane surfaces; the first surface whose clear radius it passes, or None."""
    materials = {m["material_id"]: m for m in project["model_materials"]}
    models = {m["model_id"]: m["model"] for m in project["optical_models"]}
    (source,) = [c for c in project["components"] if c["optical_role"] == "source"]
    (lens,) = [c for c in project["components"] if c["instance_id"] == "LENS"]
    wavelength_um = source["source_model"]["wavelength_nm"] / 1000
    # Edlén air at the common operating and reference conditions, 20 °C and 101325 Pa.
    sigma2 = 1 / wavelength_um**2
    n_air = 1 + 1e-8 * (6432.8 + 2949810 / (146 - sigma2) + 25540 / (41 - sigma2)) / (1 + 0.0034785 * 5)
    z = (source["nominal_pose"]["position_mm"][0] + source["source_model"]["waist_position_mm"]
         - lens["nominal_pose"]["position_mm"][0])
    y, u = 0.0, math.asin(na / n_air)
    dy, dz, n = math.sin(u), math.cos(u), n_air
    for member in models["LENS"]["members"]:
        model = models[member["model_id"]]
        if model["model_kind"] != "SURFACE_SEQUENCE":
            continue
        z0 = member["pose"]["position_mm"][2]
        for i, surface in enumerate(model["surfaces"]):
            self_z = z0 + float(surface["vertex_z_mm"])
            radius = surface.get("radius_mm")
            if radius is None:
                t = (self_z - z) / dz
                y, z, ny, nz = y + t * dy, self_z, 0.0, 1.0
            else:
                r = float(radius)
                oz = z - (self_z + r)
                b = oz * dz + y * dy
                disc = b * b - (oz * oz + y * y - r * r)
                if disc < 0:
                    return member["member_id"] + "/" + surface["surface_id"]
                t = min((-b - math.sqrt(disc), -b + math.sqrt(disc)), key=lambda t: abs(z + t * dz - self_z))
                y, z = y + t * dy, z + t * dz
                nz, ny = (z - self_z - r) / r, y / r
            if abs(y) > float(surface["clear_radius_mm"]):
                return member["member_id"] + "/" + surface["surface_id"]
            n2 = n_air
            if i < len(model["media"]):
                glass = materials[model["media"][i]]
                ref = glass["index_reference"]
                assert (ref["wavelength"], ref["index"]) == ("VACUUM", "RELATIVE_TO_AIR")
                n2 *= _index(glass, wavelength_um)
            if nz * dz + ny * dy < 0:
                nz, ny = -nz, -ny
            cosi, mu = nz * dz + ny * dy, n / n2
            cost = math.sqrt(1 - mu * mu * (1 - cosi * cosi))
            dz, dy, n = mu * dz + (cost - mu * cosi) * nz, mu * dy + (cost - mu * cosi) * ny, n2
    return None


class StatedAperture(unittest.TestCase):
    def test_derived_clear_apertures_admit_the_stated_na(self):
        checked = 0
        for d in record_dirs():
            record = load(d / "record.json")
            if record["design"]["design_family_id"] != "fam-6c8c73dce041":
                continue
            checked += 1
            na = record["aperture"]["object_numerical_aperture"]
            self.assertEqual((na["value"], na["basis"]), (0.4, "PROJECT_DERIVED"), d.name)
            project = load(d / "project.json")
            self.assertIsNone(marginal_ray_clips(project, 0.4), d.name)
            self.assertIsNotNone(marginal_ray_clips(project, 0.45), d.name)
        self.assertEqual(checked, 8)

    def test_a_face_smaller_than_its_outline_is_held_flat_beyond_its_clear_aperture(self):
        for d in record_dirs():
            if load(d / "record.json")["design"]["design_family_id"] != "fam-6c8c73dce041":
                continue
            for entry in load(d / "project.json")["optical_models"]:
                model = entry["model"]
                if model["model_kind"] != "SURFACE_SEQUENCE":
                    continue
                for surface in model["surfaces"]:
                    if float(surface["clear_radius_mm"]) < float(model["edge_radius_mm"]):
                        self.assertEqual(surface.get("edge_radius_mm"), surface["clear_radius_mm"],
                                         f"{d.name} {entry['model_id']} {surface['surface_id']}")


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "the pupil-ray trace requires os-optics")
class EvaluationSource(unittest.TestCase):
    def test_geometric_launch_samples_the_specimen_cone(self):
        from os_optics.local import EvaluationSession

        session = EvaluationSession()
        for d in record_dirs():
            with self.subTest(record=d.name):
                project = load(d / "project.json")
                record = load(d / "record.json")
                (source,) = [c for c in project["components"] if c["optical_role"] == "source"]
                model = source["source_model"]
                self.assertEqual(model["waist_position_mm"], 0)
                distance = record["first_order"]["object_to_first_optical_surface_mm"]["value"]
                self.assertAlmostEqual(source["nominal_pose"]["position_mm"][0], -distance)
                aperture = record["aperture"]
                index = aperture["object_numerical_aperture"]["conditions"]["air_index"]
                self.assertAlmostEqual(index * model["point_pupil_sine"],
                                       aperture["nominal_object_numerical_aperture"]["value"])
                (arrival,) = session.evaluate(project).results().monitor("exit_collimation")["arrivals"]
                (sample,) = load(d / "evidence.json")["sections"]["point_pupil"]["samples"]
                (saved,) = sample["arrivals"]
                self.assertEqual(arrival["pupil_ray_count"], 96)
                self.assertGreater(arrival["pupil_rays_arrived"], 0)
                self.assertEqual(arrival["pupil_rays_arrived"], saved["arrived"])
                if saved["arrived"] < 96:
                    self.assertLess(aperture["object_numerical_aperture"]["value"],
                                    aperture["nominal_object_numerical_aperture"]["value"])


if __name__ == "__main__":
    unittest.main()
