"""Catalog approximations use the same relative-index convention as the nominal glass."""
import importlib.util
import unittest
from decimal import Decimal

from corpus_samples import read_json, record_dir


@unittest.skipUnless(importlib.util.find_spec("os_optics"), "catalog comparisons require os-optics")
class CatalogGlass(unittest.TestCase):
    def test_relative_index_and_abbe_differences(self):
        from os_optics.native_library.materials import ProjectModelMaterialV1, ResolvedMaterial
        from os_optics.prescription.ir import air_to_vacuum_nm

        lines = [air_to_vacuum_nm(Decimal(line), Decimal(20), Decimal(101325))
                 for line in ("486.1327", "587.5618", "656.2725")]
        folder = record_dir("lens-c4e10931420a")
        materials = read_json(folder / "project.json")["model_materials"]
        glasses = read_json(folder / "record.json")["materials"]["model_glasses"]
        self.assertEqual({m["dispersion"]["kind"] for m in materials}, {"SELLMEIER", "POWER_SERIES"})
        self.assertEqual({g["material_id"] for g in glasses}, {m["material_id"] for m in materials})
        for glass in glasses:
            with self.subTest(material=glass["material_id"]):
                law = next(m for m in materials if m["material_id"] == glass["material_id"])
                model = ResolvedMaterial(ProjectModelMaterialV1.model_validate(law), from_catalog=False)
                f, d, c = (model.index(line) for line in lines)
                vd = (d - 1) / (f - c)
                self.assertAlmostEqual(glass["catalog_nd"], float(d), places=9)
                self.assertAlmostEqual(glass["catalog_vd"], float(vd), places=7)
                self.assertAlmostEqual(glass["index_difference"], float(d) - glass["stated_nd"], places=9)
                self.assertAlmostEqual(glass["abbe_difference"], float(vd) - glass["stated_vd"], places=7)
