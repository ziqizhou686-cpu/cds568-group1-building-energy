from __future__ import annotations

import unittest
import numpy as np
import pandas as pd

from dashboard_logic import (
    STATUS_ORDER, building_plot_data, classify_review_status, no_flags_message,
    portfolio_trend, screening_summary,
)


class DashboardStatusTests(unittest.TestCase):
    def table(self):
        data = pd.DataFrame({
            "daily_reading": [np.nan, 10, 10, 10, 10, 100, 200],
            "valid_hours": [0, 12, 24, 24, 24, 24, 24],
            "history_count": [0, 5, 3, 5, 5, 5, 5],
            "robust_z": [np.nan, np.nan, np.nan, np.nan, 1, 4, np.nan],
            "stable_baseline_shift": [False] * 6 + [True],
        })
        data["Review status"] = classify_review_status(data, 18, 3.5)
        return data

    def test_statuses_distinguish_excluded_history_unscored_and_actual_flags(self):
        data = self.table()
        self.assertEqual(data["Review status"].tolist(), STATUS_ORDER)
        self.assertEqual(screening_summary(data)["Building-days"].sum(), len(data))

    def test_zero_flags_with_history_missing_is_not_claimed_normal(self):
        message = no_flags_message(self.table().iloc[[2, 3, 4]])
        self.assertIn("1 days had scores below", message)
        self.assertIn("1 had fewer than four", message)
        self.assertIn("1 had no standardized score", message)
        self.assertIn("not been confirmed normal", message)

    def test_no_eligible_readings_and_empty_scope_have_clear_messages(self):
        data = self.table()
        self.assertIn("not screened", no_flags_message(data.iloc[:2]))
        self.assertIn("No recorded days", no_flags_message(data.iloc[:0]))

    def test_changing_threshold_changes_only_scored_classification(self):
        data = self.table()
        statuses = classify_review_status(data, 18, 5)
        self.assertEqual(statuses.iloc[5], "Scored, below threshold")
        self.assertEqual(statuses.iloc[6], "Stable-baseline increase")


class CalendarChartTests(unittest.TestCase):
    def test_building_line_keeps_missing_and_excluded_dates_and_valid_zero(self):
        data = pd.DataFrame({
            "date": pd.to_datetime(["2016-06-05", "2016-06-06", "2016-06-08", "2016-06-09"]),
            "daily_reading": [100.0, 80.0, np.nan, 0.0],
            "eligible_reading": [True, False, True, True],
        })
        original = data.copy(deep=True)
        plotted = building_plot_data(data, "2016-06-04", "2016-06-10").set_index("date")
        self.assertEqual(len(plotted), 7)
        self.assertEqual(plotted.loc["2016-06-05", "daily_reading"], 100)
        self.assertEqual(plotted.loc["2016-06-09", "daily_reading"], 0)
        self.assertTrue(plotted.loc["2016-06-06":"2016-06-08", "daily_reading"].isna().all())
        self.assertTrue(pd.isna(plotted.iloc[0, 0]))
        self.assertTrue(pd.isna(plotted.iloc[-1, 0]))
        pd.testing.assert_frame_equal(data, original)

    def test_week_boundaries_count_selected_calendar_days_and_preserve_totals(self):
        data = pd.DataFrame({
            "date": pd.date_range("2016-01-01", "2016-01-12").repeat(2),
            "daily_reading": [10.0, 5.0] * 12,
        })
        trend = portfolio_trend(data, "2016-01-01", "2016-01-12", weekly=True)
        self.assertEqual(trend["calendar_days"].tolist(), [3, 7, 2])
        self.assertEqual(trend["recorded_days"].tolist(), [3, 7, 2])
        self.assertEqual(trend["daily_reading"].tolist(), [45, 105, 30])
        self.assertEqual(trend.iloc[0].period_start, pd.Timestamp("2016-01-01"))
        self.assertEqual(trend.iloc[-1].period_end, pd.Timestamp("2016-01-12"))
        self.assertEqual(trend.daily_reading.sum(), data.daily_reading.sum())

    def test_missing_readings_do_not_shorten_calendar_weeks_or_become_zero(self):
        data = pd.DataFrame({
            "date": pd.to_datetime(["2016-01-04", "2016-01-05", "2016-01-06", "2016-01-12"]),
            "daily_reading": [10.0, 0.0, 20.0, np.nan],
        })
        trend = portfolio_trend(data, "2016-01-04", "2016-01-17", weekly=True)
        self.assertEqual(trend["calendar_days"].tolist(), [7, 7])
        self.assertEqual(trend["recorded_days"].tolist(), [3, 0])
        self.assertEqual(trend.iloc[0].daily_reading, 30)
        self.assertTrue(pd.isna(trend.iloc[1].daily_reading))

    def test_daily_portfolio_retains_gaps_and_eligible_zero(self):
        data = pd.DataFrame({"date": pd.to_datetime(["2016-01-04", "2016-01-06"]), "daily_reading": [0.0, 15.0]})
        trend = portfolio_trend(data, "2016-01-04", "2016-01-06", weekly=False)
        self.assertEqual(len(trend), 3)
        self.assertEqual(trend.iloc[0].daily_reading, 0)
        self.assertTrue(pd.isna(trend.iloc[1].daily_reading))
        self.assertEqual(trend.iloc[2].daily_reading, 15)

    def test_no_eligible_readings_keeps_selected_calendar_without_fabricating_totals(self):
        data = pd.DataFrame({"date": pd.to_datetime([]), "daily_reading": pd.Series(dtype=float)})
        for weekly in (True, False):
            trend = portfolio_trend(data, "2016-01-01", "2016-01-10", weekly=weekly)
            self.assertEqual(trend.calendar_days.sum(), 10)
            self.assertEqual(trend.recorded_days.sum(), 0)
            self.assertTrue(trend.daily_reading.isna().all())


if __name__ == "__main__":
    unittest.main()
