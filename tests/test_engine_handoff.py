"""The path from records to the engine: index a few committed records, answer a query and hand over the Project."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from corpus_samples import ROOT, read_json, record_dir
from os_optics_lens.canonical import sha256_lf

WIDE = read_json(ROOT / "acceptance" / "mirrorless-18mm.json")["record"]["id"]
RECORDS = (WIDE, "lens-2fd04ee9c066")
EFL = "first_order.effective_focal_length_mm"


class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scratch = tempfile.TemporaryDirectory(prefix="os-optics-lens-handoff-")
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        corpus = cls.root / "corpus"
        shutil.copytree(ROOT / "licenses", corpus / "licenses")
        notices = read_json(ROOT / "licenses" / "attributions.json")
        (corpus / "licenses" / "attributions.json").write_text(
            json.dumps({key: notices[key] for key in RECORDS if key in notices}), encoding="utf-8")
        shutil.copy2(ROOT / "LICENSE", corpus / "LICENSE")
        for record_id in RECORDS:
            source = Path("maintenance", "provenance", record_id[5:7], f"{record_id}.json")
            shutil.copytree(record_dir(record_id), corpus / record_dir(record_id).relative_to(ROOT))
            (corpus / source).parent.mkdir(parents=True)
            shutil.copy2(ROOT / source, corpus / source)
        cls.built = cls.lens("index", "build", "--corpus", str(corpus), "--out", str(cls.root / "index.sqlite"))
        found = cls.lens("search", "--mode", "starting_point", "--target", f"{EFL}=18.7", "--limit", "1")
        cls.found = found["candidates"][0]
        cls.project = cls.root / "project.json"
        cls.lens("project", cls.found["record_id"], "--out", str(cls.project))

    @classmethod
    def lens(cls, *args):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "OS_OPTICS_LENS_INDEX": str(cls.root / "index.sqlite")}
        done = subprocess.run([sys.executable, "-m", "os_optics_lens", *args], env=env, capture_output=True, text=True)
        document = json.loads(done.stdout)
        if not document["ok"]:
            raise AssertionError(document["error"])
        return document["result"]

    def test_query_finds_the_record_and_exports_its_project(self):
        self.assertEqual(self.built["records"], len(RECORDS))
        self.assertEqual(self.found["record_id"], WIDE)
        self.assertEqual(sha256_lf(self.project.read_bytes()),
                         sha256_lf((record_dir(WIDE) / "project.json").read_bytes()))

    @unittest.skipUnless(importlib.util.find_spec("os_optics"), "opening the Project requires os-optics")
    def test_the_engine_opens_the_project_with_the_retrieved_focal_length(self):
        from os_optics.local import load_project
        from os_optics.local.json_api import paraxial_analysis

        project = load_project(read_json(self.project))
        (lens,) = [c["instance_id"] for c in project.payload()["components"] if c["optical_role"] == "lens"]
        analysis = paraxial_analysis(project, {"components": [lens], "wavelength_nm": 587.0})
        fact = self.lens("inspect", WIDE, "--fields", EFL)["fields"][EFL]["value"]
        self.assertAlmostEqual(analysis["system"]["efl_mm"], fact["value"], delta=1e-6 * fact["value"])


if __name__ == "__main__":
    unittest.main()
