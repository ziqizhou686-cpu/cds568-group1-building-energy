from __future__ import annotations

import json
import unittest

import pandas as pd

from export_context import build_export_context, export_filename, with_export_context


class ExportContextTests(unittest.TestCase):
    def context(self, sites=None, uses=None):
        return build_export_context(sites=sites, uses=uses, start_date="2016-01-01",
                                    end_date="2017-12-31", minimum_coverage=0.75, threshold=3.5)

    def test_scope_and_measure_survive_csv_roundtrip(self):
        from io import StringIO
        context = self.context(["Bear"], ["Education", "Office"])
        result = with_export_context(pd.DataFrame({"daily_reading": [123.5]}), context,
                                     ranking_measure="mean_daily_reading")
        restored = pd.read_csv(StringIO(result.to_csv(index=False)))
        self.assertEqual(json.loads(restored.loc[0, "filter_sites"]), ["Bear"])
        self.assertEqual(json.loads(restored.loc[0, "filter_primary_uses"]), ["Education", "Office"])
        self.assertEqual(restored.loc[0, "filter_minimum_hours"], 18)
        self.assertEqual(restored.loc[0, "filter_robust_z_threshold"], 3.5)
        self.assertEqual(restored.loc[0, "electricity_unit"], "kWh")
        self.assertEqual(restored.loc[0, "ranking_measure"], "mean_daily_reading")

    def test_filenames_distinguish_all_bear_and_multiple_selections(self):
        all_name = export_filename("building_ranking", self.context(), "total")
        bear_name = export_filename("building_ranking", self.context(["Bear"]), "total")
        self.assertIn("all-sites_all-uses_20160101-20171231_cov75_z3p5", all_name)
        self.assertIn("site-Bear", bear_name)
        self.assertNotEqual(all_name, bear_name)
        first = export_filename("ranking", self.context(["A", "B"]))
        second = export_filename("ranking", self.context(["B", "A"]))
        self.assertEqual(first, second)
        self.assertNotEqual(first, export_filename("ranking", self.context(["A", "C"])))

    def test_empty_export_retains_schema_and_filename_scope(self):
        result = with_export_context(pd.DataFrame(columns=["building_id"]), self.context())
        self.assertTrue(result.empty)
        self.assertIn("filter_sites", result.columns)
        self.assertIn("all-sites", export_filename("review_periods", self.context()))


if __name__ == "__main__":
    unittest.main()
