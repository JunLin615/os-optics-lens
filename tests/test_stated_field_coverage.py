"""Trace the 35 mm f/2 wide-angle record (lens-29fb38e6a39f) through its intended surface sequence.

Before #176 its derived clear apertures passed no complete path beyond about half of the stated
31.1 deg half field: L5 was 3.65 mm in radius where the full-field chief ray is 10.25 mm off axis,
and the real axial f/2 beam was clipped behind the stop. A ray that reaches the image plane after
going round an element does not show coverage, so these checks follow each ray surface by surface.
"""

import importlib.util
import json
import math
import unittest

from corpus_samples import ROOT
from os_optics_lens.canonical import record_hash, sha256_lf

RECORD_ID = "lens-29fb38e6a39f"
FOLDER = ROOT / "records" / RECORD_ID[5:7] / RECORD_ID
AIR = 1.0002724241238713  # 587.56 nm in vacuum, 20 C and 101325 Pa
LAUNCH_Z_MM = -30.0
IMAGE_HEIGHT_TOLERANCE_MM = 0.001
CRA_TOLERANCE_DEG = 0.01


def load(name):
    return json.loads((FOLDER / name).read_text(encoding="utf-8"))


def sellmeier(material, wavelength_um):
    dispersion = material["dispersion"]
    l2 = wavelength_um ** 2
    return math.sqrt(1 + sum(float(b) * l2 / (l2 - float(c))
                             for b, c in zip(dispersion["b"], dispersion["c_um2"])))


def sequence(project, wavelength_nm):
    """The lens unit's surfaces in order: dict(label, z, c, a, clear, n_after, stop)."""
    materials = {m["material_id"]: m for m in project["model_materials"]}
    models = {m["model_id"]: m["model"] for m in project["optical_models"]}
    surfaces = []
    for member in models["LENS"]["members"]:
        z0 = member["pose"]["position_mm"][2]
        model = models[member["model_id"]]
        if model["model_kind"] == "APERTURE_STOP":
            surfaces.append({"label": member["member_id"], "z": z0 + float(model["plane_z_mm"]), "c": 0.0, "a": [],
                             "clear": float(model["opening_radius_mm"]), "n_after": AIR, "stop": True,
                             "outer": float(model["edge_radius_mm"])})
            continue
        last = len(model["surfaces"]) - 1
        for i, surface in enumerate(model["surfaces"]):
            n_after = AIR if i == last else sellmeier(materials[model["media"][i]], wavelength_nm / 1000)
            surfaces.append({"label": f"{member['member_id']}.{surface['surface_id']}",
                             "z": z0 + float(surface["vertex_z_mm"]), "c": 1 / float(surface["radius_mm"]),
                             "a": [float(x) for x in surface.get("aspheric_coefficients", [])],
                             "clear": float(surface["clear_radius_mm"]), "n_after": n_after, "stop": False,
                             "edge": float(model["edge_radius_mm"])})
    return surfaces


def sag(surface, r2):
    c = surface["c"]
    z = c * r2 / (1 + math.sqrt(1 - c * c * r2)) if c else 0.0
    power = r2 * r2
    for a in surface["a"]:
        z += a * power
        power *= r2
    return z


def slope(surface, r):
    c = surface["c"]
    d = c * r / math.sqrt(1 - c * c * r * r) if c else 0.0
    return d + sum((4 + 2 * j) * a * r ** (3 + 2 * j) for j, a in enumerate(surface["a"]))


def normal(surface, point):
    r = math.hypot(point[0], point[1])
    g = slope(surface, r)
    n = (-g * point[0] / r if r else 0.0, -g * point[1] / r if r else 0.0, 1.0)
    length = math.sqrt(sum(x * x for x in n))
    return tuple(x / length for x in n)


def intersect(surface, p, d):
    """The ray's crossing of the surface, or None where the profile is undefined there."""
    t = (surface["z"] - p[2]) / d[2]
    for _ in range(60):
        q = tuple(p[i] + t * d[i] for i in range(3))
        r2 = q[0] ** 2 + q[1] ** 2
        if surface["c"] and surface["c"] ** 2 * r2 >= 1:
            return None
        n = normal(surface, q)
        step = (q[2] - surface["z"] - sag(surface, r2)) / (sum(d[i] * n[i] for i in range(3)) / n[2])
        t -= step
        if abs(step) < 1e-12:
            break
    q = tuple(p[i] + t * d[i] for i in range(3))
    r2 = q[0] ** 2 + q[1] ** 2
    if (t <= 0 or abs(q[2] - surface["z"]) > 10 or (surface["c"] and surface["c"] ** 2 * r2 >= 1)
            or abs(q[2] - surface["z"] - sag(surface, r2)) > 1e-8):
        return None
    return q


def refract(d, n, n1, n2):
    mu = n1 / n2
    cos_i = -sum(d[i] * n[i] for i in range(3))
    if cos_i < 0:
        n, cos_i = tuple(-x for x in n), -cos_i
    k = 1 - mu * mu * (1 - cos_i * cos_i)
    if k < 0:
        return None
    return tuple(mu * d[i] + (mu * cos_i - math.sqrt(k)) * n[i] for i in range(3))


def trace(surfaces, p, d, image_z, stop_at=None):
    """[(label, radial height)] for each surface met in order, the image point and the exit direction.

    The ray stops at the first surface it cannot meet or leaves outside the clear aperture."""
    n1, hits = AIR, []
    for surface in surfaces:
        q = intersect(surface, p, d)
        if q is None:
            return hits, None, None
        hits.append((surface["label"], math.hypot(q[0], q[1])))
        if hits[-1][1] > surface["clear"] or surface["label"] == stop_at:
            return hits, None, None
        if not surface["stop"]:
            d = refract(d, normal(surface, q), n1, surface["n_after"])
            if d is None:
                return hits, None, None
            n1 = surface["n_after"]
        p = q
    t = (image_z - p[2]) / d[2]
    return hits, tuple(p[i] + t * d[i] for i in range(3)), d


def launch(theta_deg, y0, x0=0.0):
    theta = math.radians(theta_deg)
    return (x0, y0, LAUNCH_Z_MM), (0.0, math.sin(theta), math.cos(theta))


def chief_launch(surfaces, theta_deg):
    """The launch height whose ray crosses the stop plane on axis (secant iteration)."""
    stop = next(s for s in surfaces if s["stop"])
    front = surfaces[:surfaces.index(stop) + 1]

    def at_stop(y0):
        p, d = launch(theta_deg, y0)
        n1 = AIR
        for surface in front:
            q = intersect(surface, p, d)
            if not surface["stop"]:
                d = refract(d, normal(surface, q), n1, surface["n_after"])
                n1 = surface["n_after"]
            p = q
        return p[1]

    a = -math.tan(math.radians(theta_deg)) * (stop["z"] - LAUNCH_Z_MM) * 0.6
    b = a + 0.5
    fa, fb = at_stop(a), at_stop(b)
    for _ in range(50):
        a, b, fa = b, b - fb * (b - a) / (fb - fa), fb
        fb = at_stop(b)
        if abs(fb) < 1e-10:
            break
    return b


class StatedFieldCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = load("record.json")
        cls.project = load("project.json")
        wavelength = cls.record["field"]["traced_chief_rays"]["conditions"]["wavelength_nm"]
        cls.surfaces = sequence(cls.project, wavelength)
        (image,) = cls.project["observations"]
        cls.image_z = image["pose"]["position_mm"][0]
        cls.stop = next(s for s in cls.surfaces if s["stop"])

    def test_record_and_project_identity(self):
        self.assertEqual(self.record["record_hash"], record_hash(self.record))
        self.assertEqual(self.record["native_project"]["sha256"],
                         sha256_lf((FOLDER / "project.json").read_bytes()))

    def test_sampling_wavelength_uses_project_vacuum_line(self):
        spectrum = self.record["spectrum"]
        (source,) = [c["source_model"] for c in self.project["components"] if c.get("source_model")]
        vacuum = source["wavelength_nm"]
        self.assertEqual(vacuum, 587.56)
        self.assertEqual(spectrum["sampling_wavelengths_nm"], [vacuum])
        self.assertEqual(spectrum["sampling_wavelengths_air_nm"], [round(vacuum / AIR, 9)])
        for bound in ("min_nm", "max_nm"):
            self.assertEqual(spectrum["sampling_span_nm"][bound], vacuum)

    def test_stop_plate_blocks_and_limits_the_axial_beam(self):
        self.assertGreater(self.stop["outer"], max(s["edge"] for s in self.surfaces if not s["stop"]))
        self.assertEqual(self.record["design"]["aperture_validity"]["state"], "stop_blocking")
        # Real axial rays through the stop rim pass every other clear aperture.
        for azimuth in range(0, 360, 45):
            for fraction in (0.5, 0.9, 0.999):
                height = fraction * self.stop["clear"]
                x0 = height * math.cos(math.radians(azimuth))
                y0 = height * math.sin(math.radians(azimuth))
                with self.subTest(azimuth=azimuth, fraction=fraction):
                    # Rays near the axis cross the stop close to their entrance height.
                    for _ in range(30):
                        hits, _, _ = trace(self.surfaces, *launch(0.0, y0, x0), self.image_z, stop_at=self.stop["label"])
                        (_, at_stop) = hits[-1]
                        scale = height / at_stop
                        x0, y0 = x0 * scale, y0 * scale
                        if abs(scale - 1) < 1e-12:
                            break
                    hits, image, _ = trace(self.surfaces, *launch(0.0, y0, x0), self.image_z)
                    self.assertIsNotNone(image, hits[-1])
                    self.assertEqual(len(hits), len(self.surfaces))

    def test_chief_rays_meet_every_surface_in_order(self):
        trace_fact = self.record["field"]["traced_chief_rays"]
        self.assertEqual(trace_fact["basis"], "PROJECT_DERIVED")
        samples = trace_fact["samples"]
        self.assertEqual(samples[0]["field_fraction"], 1.0)
        self.assertEqual(samples[0]["field_deg"], self.record["field"]["half_field_deg"])
        for sample in samples:
            with self.subTest(field_fraction=sample["field_fraction"]):
                y0 = chief_launch(self.surfaces, sample["field_deg"])
                hits, image, direction = trace(self.surfaces, *launch(sample["field_deg"], y0), self.image_z)
                self.assertIsNotNone(image, f"stopped at {hits[-1]}")
                self.assertEqual([label for label, _ in hits], [s["label"] for s in self.surfaces])
                self.assertAlmostEqual(image[1], sample["image_height_mm"], delta=IMAGE_HEIGHT_TOLERANCE_MM)
                cra = math.degrees(math.atan2(direction[1], direction[2]))
                self.assertAlmostEqual(cra, sample["cra_deg"], delta=CRA_TOLERANCE_DEG)

    def test_full_field_beam_is_vignetted_not_cut_off(self):
        """A meridional fan at the stated half field: part of the stop opening transmits, in sequence."""
        theta = self.record["field"]["half_field_deg"]
        centre = chief_launch(self.surfaces, theta)
        step = 0.05
        passed = []
        for i in range(-400, 401):
            hits, image, _ = trace(self.surfaces, *launch(theta, centre + i * step), self.image_z)
            if image is not None:
                self.assertEqual(len(hits), len(self.surfaces))
                passed.append(i)
        self.assertIn(0, passed)
        self.assertEqual(passed, list(range(passed[0], passed[-1] + 1)), "the transmitted fan is one band")
        # The full axial beam is the 17.49 mm entrance pupil; at the edge of the field a narrower
        # meridional band of it passes.
        width = (len(passed) - 1) * step
        self.assertGreater(width, 5.0)
        self.assertLess(width, 17.49)
        fractions = self.record["field"]["verification"]["transmitted_beam_fraction"]["samples"]
        values = [entry["value"] for entry in sorted(fractions, key=lambda entry: entry["field_fraction"])]
        self.assertEqual(values[0], 1.0)
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertGreater(values[-1], 0.0)


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "the pencil-ray trace requires os-optics")
class EngineSurfaceSequence(unittest.TestCase):
    """os-optics traces narrow pencils along chosen rays; each must meet every surface in order."""

    def test_full_field_rays_follow_the_intended_sequence(self):
        from os_optics import local

        record, project = load("record.json"), load("project.json")
        surfaces = sequence(project, 587.56)
        (image,) = project["observations"]
        image_z = image["pose"]["position_mm"][0]
        theta = record["field"]["half_field_deg"]
        centre = chief_launch(surfaces, theta)
        rays = {"chief": centre}
        offsets = [i * 0.25 for i in range(-40, 41)]
        band = [y for y in (centre + o for o in offsets)
                if trace(surfaces, *launch(theta, y), image_z)[1] is not None]
        rays["upper"], rays["lower"] = max(band) - 0.1, min(band) + 0.1
        source = next(c for c in project["components"] if c["optical_role"] == "source")
        others = [c for c in project["components"] if c["optical_role"] != "source"]
        half = math.radians(-theta) / 2
        qy = (math.cos(half), 0.0, math.sin(half), 0.0)
        w1, x1, y1, z1 = qy
        w2, x2, y2, z2 = source["nominal_pose"]["quaternion_wxyz"]
        pose_q = [w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                  w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2]
        components = []
        for name, y0 in rays.items():
            p, d = launch(theta, y0)
            t = (-10.0 - p[2]) / d[2]
            pencil = json.loads(json.dumps(source))
            pencil["instance_id"] = name
            pencil["custom_part"]["custom_part_key"] = name
            # The lens unit's +Z is the global +X axis; its +Y is global +Z.
            pencil["nominal_pose"] = {"position_mm": [p[2] + t * d[2], p[0] + t * d[0], p[1] + t * d[1]],
                                      "quaternion_wxyz": pose_q}
            pencil["source_model"]["waist_radius_mm"] = 0.02
            components.append(pencil)
        project["components"] = components + others
        evaluation = local.evaluate_project(local.load_project(project), outputs=["ray_paths", "secondary_rays"])
        results = evaluation.results()
        expected = [f"LENS/{s['label'].replace('.', '-')}" if not s["stop"] else "LENS/STOP-stop" for s in surfaces]
        clear = dict(zip(expected, (s["clear"] for s in surfaces)))
        paths = {path["source_id"]: path for path in results.paths()}
        self.assertEqual(set(paths), set(rays))
        for name, path in paths.items():
            with self.subTest(ray=name):
                lineage = [event.split(":")[0] for event in path["lineage"]]
                self.assertEqual(lineage, expected + ["observation/image_plane"])
                self.assertEqual(path["termination"], "DETECTED")
                for segment in results.segments(path["path_id"]):
                    surface = segment["end_surface_id"]
                    if surface in clear:
                        height = math.hypot(segment["end_y_mm"], segment["end_z_mm"])
                        self.assertLessEqual(height, clear[surface] + 1e-6, surface)


if __name__ == "__main__":
    unittest.main()
