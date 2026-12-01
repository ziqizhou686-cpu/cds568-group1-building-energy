from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd
import numpy as np

from prepare_data import build_daily, compute_robust_scores, compute_review_signals


class PrepareDataTests(unittest.TestCase):
    def test_batch_scores_match_rolling_reference_with_missing_history(self) -> None:
        rng = np.random.default_rng(568)
        dates = pd.date_range("2016-01-01", periods=160)
        values = pd.DataFrame(rng.uniform(10, 30, (len(dates), 6)), index=dates)
        values[rng.random(values.shape) < .18] = np.nan
        values.iloc[100:103, 0] = 500
        values.iloc[:, 1] = 1
        values.iloc[-1, 1] = 300
        hours = pd.DataFrame(rng.choice([0, 12, 18, 22, 24], values.shape), index=dates)
        for minimum in [12, 18, 22, 24]:
            scores, shifts, counts = compute_review_signals(values, hours, minimum)
            eligible = values.where(hours >= minimum)
            for weekday in range(7):
                current = eligible.loc[dates.dayofweek == weekday]
                history = current.shift(1)
                baseline = history.rolling(8, min_periods=4).median()
                mad = history.rolling(8, min_periods=4).apply(
                    lambda window: np.nanmedian(np.abs(window - np.nanmedian(window))), raw=True)
                expected_shift = baseline.notna() & current.notna() & (current > baseline + 9 * baseline.abs())
                usable_mad = mad.where(~((mad <= baseline.abs() * .05) | expected_shift))
                expected = (.6745 * (current - baseline) / usable_mad.replace(0, np.nan)).astype("float32")
                pd.testing.assert_frame_equal(scores.loc[current.index], expected, check_freq=False)
                pd.testing.assert_frame_equal(shifts.loc[current.index], expected_shift, check_freq=False)
                expected_count = history.notna().rolling(8, min_periods=1).sum().fillna(0).astype("uint8")
                pd.testing.assert_frame_equal(counts.loc[current.index], expected_count, check_freq=False)

    def test_missing_history_keeps_score_when_four_or_more_values_are_valid(self) -> None:
        dates = pd.date_range("2020-01-06", periods=9, freq="7D")
        values = pd.DataFrame({"A": [10, 12, 10, 12, None, 10, 12, None, 30]}, index=dates)
        hours = values.notna().astype(int) * 24
        scores, shifts = compute_robust_scores(values, hours, minimum_hours=18)
        self.assertAlmostEqual(scores.iloc[-1, 0], 0.6745 * (30 - 11) / 1, places=5)
        self.assertFalse(shifts.iloc[-1, 0])

    def test_low_coverage_history_does_not_poison_valid_mad(self) -> None:
        dates = pd.date_range("2020-01-06", periods=9, freq="7D")
        values = pd.DataFrame({"A": [10, 12, 10, 12, 500, 10, 12, 500, 30]}, index=dates)
        hours = pd.DataFrame({"A": [24, 24, 24, 24, 8, 24, 24, 8, 24]}, index=dates)
        scores, shifts = compute_robust_scores(values, hours, minimum_hours=18)
        self.assertAlmostEqual(scores.iloc[-1, 0], 12.8155, places=5)
        self.assertFalse(shifts.iloc[-1, 0])
        self.assertTrue(scores.iloc[[4, 7], 0].isna().all())

    def test_fewer_than_four_valid_history_values_has_no_score_or_shift(self) -> None:
        dates = pd.date_range("2020-01-06", periods=9, freq="7D")
        values = pd.DataFrame({"A": [10, None, 12, None, None, 10, None, None, 300]}, index=dates)
        hours = values.notna().astype(int) * 24
        scores, shifts = compute_robust_scores(values, hours, minimum_hours=18)
        self.assertTrue(pd.isna(scores.iloc[-1, 0]))
        self.assertFalse(shifts.iloc[-1, 0])

    def test_daily_sum_coverage_and_weekday_outlier(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "hourly.csv"
            output = root / "daily.parquet"
            timestamps = pd.date_range("2020-01-06", periods=70 * 24, freq="h")
            data = pd.DataFrame({"timestamp": timestamps, "A": 1.0, "B": 2.0})
            spike_day = pd.Timestamp("2020-03-09")
            data.loc[data["timestamp"].dt.floor("D") == spike_day, "A"] = 20.0
            missing_day = pd.Timestamp("2020-01-08")
            missing_rows = data.index[data["timestamp"].dt.floor("D") == missing_day][:8]
            data.loc[missing_rows, "B"] = None
            data.to_csv(source, index=False)

            result = build_daily(source, output, chunksize=1000, minimum_hours=18)
            spike = result[(result["date"] == spike_day) & (result["building_id"] == "A")].iloc[0]
            missing = result[(result["date"] == missing_day) & (result["building_id"] == "B")].iloc[0]

            self.assertEqual(spike["daily_reading"], 480.0)
            self.assertTrue(pd.isna(spike["robust_z"]))
            self.assertTrue(spike["stable_baseline_shift"])
            self.assertEqual(missing["valid_hours"], 16)
            self.assertEqual(missing["daily_reading"], 32.0)
            self.assertAlmostEqual(missing["coverage"], 16 / 24)
            self.assertTrue(output.exists())

    def test_robust_score_uses_only_days_meeting_coverage_rule(self) -> None:
        dates = pd.date_range("2020-01-06", periods=71, freq="D")
        values = pd.DataFrame({"A": 10.0}, index=dates)
        hours = pd.DataFrame({"A": 24}, index=dates)
        mondays = dates[dates.dayofweek == 0]
        values.loc[mondays[:-1], "A"] = [10.0, 12.0] * 5
        low_coverage_day = mondays[-2]
        values.loc[low_coverage_day, "A"] = 500.0
        hours.loc[low_coverage_day, "A"] = 8
        values.loc[dates[-1], "A"] = 100.0
        scores, shifts = compute_robust_scores(values, hours, minimum_hours=18)
        comparison_values = values.copy()
        comparison_values.loc[low_coverage_day, "A"] = 12.0
        comparison_scores, comparison_shifts = compute_robust_scores(comparison_values, hours, minimum_hours=18)
        if pd.isna(comparison_scores.loc[dates[-1], "A"]):
            self.assertTrue(pd.isna(scores.loc[dates[-1], "A"]))
        else:
            self.assertAlmostEqual(scores.loc[dates[-1], "A"], comparison_scores.loc[dates[-1], "A"])
        self.assertEqual(shifts.loc[dates[-1], "A"], comparison_shifts.loc[dates[-1], "A"])
        self.assertTrue(pd.isna(scores.loc[low_coverage_day, "A"]))
        self.assertFalse(shifts.loc[low_coverage_day, "A"])

    def test_variable_history_produces_robust_score(self) -> None:
        dates = pd.date_range("2020-01-06", periods=71, freq="D")
        values = pd.DataFrame({"A": 10.0}, index=dates)
        hours = pd.DataFrame({"A": 24}, index=dates)
        mondays = dates[dates.dayofweek == 0]
        values.loc[mondays[:-1], "A"] = [10.0, 12.0] * 5
        values.loc[dates[-1], "A"] = 100.0

        scores, shifts = compute_robust_scores(values, hours, minimum_hours=18)

        self.assertGreaterEqual(scores.loc[dates[-1], "A"], 3.5)
        self.assertFalse(shifts.loc[dates[-1], "A"])

    def test_near_zero_stable_baseline_does_not_create_huge_score(self) -> None:
        dates = pd.date_range("2020-01-06", periods=70, freq="D")
        values = pd.DataFrame({"A": 0.0048}, index=dates)
        hours = pd.DataFrame({"A": 24}, index=dates)
        values.loc[dates[-2], "A"] = 0.0168
        values.loc[dates[-1], "A"] = 652.3

        scores, shifts = compute_robust_scores(values, hours, minimum_hours=18)

        self.assertTrue(pd.isna(scores.loc[dates[-1], "A"]))
        self.assertTrue(shifts.loc[dates[-1], "A"])
        self.assertFalse(shifts.loc[dates[-2], "A"])

    def test_low_dispersion_change_is_not_scaled_into_extreme_score(self) -> None:
        dates = pd.date_range("2020-01-06", periods=71, freq="D")
        mondays = dates[dates.dayofweek == 0]
        values = pd.DataFrame({"A": 0.972}, index=dates)
        hours = pd.DataFrame({"A": 24}, index=dates)
        values.loc[mondays[-8:], "A"] = [
            0.972, 0.972, 0.972, 0.972, 0.9518, 2402.9495, 2554.0752, 2334.6667
        ]
        values.loc[dates[-1], "A"] = 3137.6667

        scores, shifts = compute_robust_scores(values, hours, minimum_hours=18)

        self.assertTrue(pd.isna(scores.loc[dates[-1], "A"]))
        self.assertTrue(shifts.loc[dates[-1], "A"])

    def test_tenfold_increase_is_reviewed_without_z_score(self) -> None:
        dates = pd.date_range("2020-01-06", periods=71, freq="D")
        mondays = dates[dates.dayofweek == 0]
        values = pd.DataFrame({"A": 1.0}, index=dates)
        hours = pd.DataFrame({"A": 24}, index=dates)
        values.loc[mondays[-8:-1], "A"] = [1.0, 2.0, 1.0, 2.0, 1.0, 2.0, 1.0]
        values.loc[dates[-1], "A"] = 200.0

        scores, shifts = compute_robust_scores(values, hours, minimum_hours=18)

        self.assertTrue(pd.isna(scores.loc[dates[-1], "A"]))
        self.assertTrue(shifts.loc[dates[-1], "A"])


if __name__ == "__main__":
    unittest.main()
