import unittest

import numpy as np
import pandas as pd

from review_analysis import (
    add_area_comparison, assign_review_periods, metadata_completeness,
    summarize_review_periods, summarize_review_queue,
)


class ReviewAnalysisTests(unittest.TestCase):
    def test_consecutive_dates_are_one_period_and_gaps_break_it(self):
        flagged = pd.DataFrame({
            "building_id": ["A", "B", "A", "A", "A", "B"],
            "date": pd.to_datetime(["2017-01-04", "2017-01-01", "2017-01-01", "2017-01-02", "2017-01-07", "2017-01-02"]),
            "stable_baseline_shift": [False, False, True, True, False, False],
            "robust_z": [4.0, 5.0, np.nan, np.nan, 4.5, 6.0],
            "daily_reading": [100.0] * 6, "coverage": [1.0] * 6,
        })
        grouped = assign_review_periods(flagged)
        queue = summarize_review_queue(grouped).set_index("building_id")
        self.assertEqual(queue.loc["A", "review_days"], 4)
        self.assertEqual(queue.loc["A", "review_periods"], 3)
        self.assertEqual(queue.loc["A", "longest_period_days"], 2)
        self.assertEqual(queue.loc["B", "review_periods"], 1)
        self.assertEqual(summarize_review_periods(grouped)["review_days"].sum(), len(flagged))
        self.assertEqual(grouped["review_period_id"].nunique(), 4)

    def test_empty_queue_and_duplicate_dates(self):
        empty = pd.DataFrame({"building_id": pd.Series(dtype=str), "date": pd.Series(dtype="datetime64[ns]"),
                              "stable_baseline_shift": pd.Series(dtype=bool), "robust_z": pd.Series(dtype=float),
                              "daily_reading": pd.Series(dtype=float), "coverage": pd.Series(dtype=float)})
        grouped = assign_review_periods(empty)
        self.assertTrue(summarize_review_queue(grouped).empty)
        self.assertTrue(summarize_review_periods(grouped).empty)
        with self.assertRaises(ValueError):
            assign_review_periods(pd.DataFrame({"building_id": ["A", "A"], "date": ["2017-01-01"] * 2}))

    def test_area_is_positive_finite_and_zero_occupants_is_recorded(self):
        metadata = pd.DataFrame({"sqm": [100, 200, 0, -5, np.inf], "occupants": [0, 8, np.nan, np.nan, np.nan]}, index=list("ABCDE"))
        summary = pd.DataFrame({"building_id": list("ABCDE"), "mean_daily_reading": [200] * 5})
        result = add_area_comparison(summary, metadata)
        self.assertEqual(result["mean_daily_units_per_sqm"].iloc[:2].tolist(), [2.0, 1.0])
        self.assertTrue(result["mean_daily_units_per_sqm"].iloc[2:].isna().all())
        self.assertEqual(metadata_completeness(metadata, list("ABCDE")), {"buildings": 5, "area_available": 2, "occupants_available": 2})
        self.assertEqual(result["mean_daily_reading"].tolist(), [200] * 5)


if __name__ == "__main__":
    unittest.main()
