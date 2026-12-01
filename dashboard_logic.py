"""Screening explanations and calendar-aware chart data for the dashboard."""

from __future__ import annotations

import numpy as np
import pandas as pd


STATUS_ORDER = [
    "Missing reading", "Below coverage threshold", "Insufficient history",
    "Low-variability baseline", "Scored, below threshold",
    "Robust z-score flag", "Stable-baseline increase",
]


def building_plot_data(data: pd.DataFrame, start, end) -> pd.DataFrame:
    """Keep every displayed day; missing or ineligible readings break the line."""
    calendar = pd.date_range(start, end, freq="D", name="date")
    readings = data.set_index("date")
    visible = readings["daily_reading"].where(readings["eligible_reading"])
    return visible.reindex(calendar).rename("daily_reading").reset_index()


def portfolio_trend(data: pd.DataFrame, start, end, weekly: bool) -> pd.DataFrame:
    """Aggregate eligible readings, retaining calendar and observed-day counts."""
    calendar = pd.date_range(start, end, freq="D", name="date")
    readings = data.groupby("date")["daily_reading"].sum(min_count=1).reindex(calendar)
    trend = readings.rename("daily_reading").to_frame()
    trend["period_start"] = calendar
    trend["period_end"] = calendar
    trend["calendar_days"] = 1
    trend["recorded_days"] = readings.notna().astype(int)
    if weekly:
        totals = trend["daily_reading"].resample("W-SUN").sum(min_count=1)
        trend = trend.resample("W-SUN").agg({
            "period_start": "min", "period_end": "max",
            "calendar_days": "sum", "recorded_days": "sum",
        })
        trend["daily_reading"] = totals
    return trend.reset_index()


def classify_review_status(data: pd.DataFrame, minimum_hours: int, threshold: float) -> pd.Series:
    missing = data["daily_reading"].isna()
    excluded = data["valid_hours"] < minimum_hours
    insufficient = data["history_count"] < 4
    shifts = data["stable_baseline_shift"].fillna(False)
    flagged = data["robust_z"] >= threshold
    labels = np.select(
        [missing, excluded, insufficient, shifts, flagged, data["robust_z"].notna()],
        [STATUS_ORDER[0], STATUS_ORDER[1], STATUS_ORDER[2], STATUS_ORDER[6], STATUS_ORDER[5], STATUS_ORDER[4]],
        default=STATUS_ORDER[3],
    )
    return pd.Series(labels, index=data.index, name="Review status")


def screening_summary(data: pd.DataFrame) -> pd.DataFrame:
    counts = data["Review status"].value_counts().reindex(STATUS_ORDER, fill_value=0)
    return counts.rename("Building-days").rename_axis("Screening status").reset_index()


def no_flags_message(data: pd.DataFrame) -> str:
    counts = data["Review status"].value_counts()
    eligible = ~data["Review status"].isin(STATUS_ORDER[:2])
    if not eligible.any():
        return "No recorded days meet the selected coverage rule. Missing and low-coverage days were not screened."
    scored = int(counts.get("Scored, below threshold", 0))
    history = int(counts.get("Insufficient history", 0))
    flat = int(counts.get("Low-variability baseline", 0))
    return (
        f"No review candidates: {scored:,} days had scores below the threshold; "
        f"{history:,} had fewer than four valid prior same-weekday observations; "
        f"{flat:,} had no standardized score because historical variability was too low. "
        "Days without a score have not been confirmed normal."
    )
