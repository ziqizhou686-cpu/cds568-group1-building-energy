"""Shared definitions for area comparisons and consecutive review periods."""

from __future__ import annotations

import numpy as np
import pandas as pd


ELECTRICITY_UNIT = "kWh"
AREA_ENERGY_UNIT = "kWh/m² per eligible day"
UNIT_SOURCE_URL = "https://www.nature.com/articles/s41597-020-00712-x"
UNIT_STATUS = "verified_from_official_documentation"
UNIT_VERIFIED_ON = "2026-11-11"
UNIT_NOTE = (
    "BDG2 electricity is hourly energy in kWh (Miller et al., 2020). "
    "Daily values sum available hourly kWh; area comparisons use kWh/m² per eligible day. "
    "Missing hours are not filled or extrapolated."
)


def unit_provenance() -> dict[str, str]:
    return {
        "electricity_unit": ELECTRICITY_UNIT,
        "electricity_unit_status": UNIT_STATUS,
        "unit_verified_on": UNIT_VERIFIED_ON,
        "unit_source_url": UNIT_SOURCE_URL,
        "unit_source_sections": "Data Records: Raw meter data and Cleaned meter data; Usage Notes: Relation with GEPIII competition",
        "hourly_value_meaning": "Energy sum across the recorded hour, in kWh",
        "daily_aggregation": "Sum available hourly energy without rescaling or filling missing hours",
        "area_normalized_unit": AREA_ENERGY_UNIT,
    }


def with_export_units(table: pd.DataFrame) -> pd.DataFrame:
    """Keep existing column names while making their physical units explicit."""
    result = table.assign(electricity_unit=ELECTRICITY_UNIT)
    if any("per_sqm" in str(column) for column in result.columns):
        result["area_normalized_unit"] = AREA_ENERGY_UNIT
    return result


def find_column(frame: pd.DataFrame, options: tuple[str, ...]) -> str | None:
    normalize = lambda value: "".join(ch for ch in str(value).lower() if ch.isalnum())
    columns = {normalize(col): col for col in frame.columns}
    return next((columns[normalize(option)] for option in options if normalize(option) in columns), None)


def numeric_metadata(metadata: pd.DataFrame, options: tuple[str, ...]) -> pd.Series:
    column = find_column(metadata, options)
    values = pd.to_numeric(metadata[column], errors="coerce") if column else pd.Series(np.nan, index=metadata.index)
    return values.where(np.isfinite(values))


def floor_area_sqm(metadata: pd.DataFrame) -> pd.Series:
    # Only explicitly named square-metre fields are used; do not guess units.
    area = numeric_metadata(metadata, ("sqm", "floor_area_sqm", "area_sqm"))
    return area.where(area > 0).rename("floor_area_sqm")


def add_area_comparison(summary: pd.DataFrame, metadata: pd.DataFrame) -> pd.DataFrame:
    result = summary.copy()
    result["floor_area_sqm"] = result["building_id"].map(floor_area_sqm(metadata)).astype("float64")
    result["mean_daily_units_per_sqm"] = result["mean_daily_reading"] / result["floor_area_sqm"]
    return result


def metadata_completeness(metadata: pd.DataFrame, building_ids) -> dict[str, int]:
    selected = metadata.reindex(pd.Index(building_ids).unique())
    occupants = numeric_metadata(selected, ("occupants", "occupancy"))
    return {
        "buildings": len(selected),
        "area_available": int(floor_area_sqm(selected).notna().sum()),
        "occupants_available": int(occupants.notna().sum()),
    }


def assign_review_periods(flagged: pd.DataFrame) -> pd.DataFrame:
    """Group adjacent flagged calendar dates per building within the input range.

    An unflagged date, an excluded low-coverage date, or a missing date breaks
    a period. A period is an observed screening pattern, never a fault count.
    """
    result = flagged.sort_values(["building_id", "date"]).copy()
    result["date"] = pd.to_datetime(result["date"])
    if result.duplicated(["building_id", "date"]).any():
        raise ValueError("Review periods require one row per building and date")
    gaps = result.groupby("building_id", observed=True)["date"].diff().dt.days.ne(1)
    groups = gaps.cumsum()
    result["period_start"] = result.groupby(groups)["date"].transform("min")
    result["period_end"] = result.groupby(groups)["date"].transform("max")
    result["period_days"] = result.groupby(groups)["date"].transform("size").astype("int64")
    result["review_period_id"] = result["building_id"].astype(str) + ":" + result["period_start"].dt.strftime("%Y-%m-%d")
    return result


def summarize_review_periods(flagged: pd.DataFrame) -> pd.DataFrame:
    return flagged.groupby(["building_id", "review_period_id"], observed=True, as_index=False).agg(
        period_start=("date", "min"),
        period_end=("date", "max"),
        review_days=("date", "size"),
        stable_baseline_days=("stable_baseline_shift", "sum"),
        highest_score=("robust_z", "max"),
        highest_flagged_units=("daily_reading", "max"),
        minimum_coverage=("coverage", "min"),
    ).sort_values(["review_days", "highest_score"], ascending=False)


def summarize_review_queue(flagged: pd.DataFrame) -> pd.DataFrame:
    return flagged.groupby("building_id", observed=True, as_index=False).agg(
        review_days=("date", "size"),
        review_periods=("review_period_id", "nunique"),
        longest_period_days=("period_days", "max"),
        stable_baseline_days=("stable_baseline_shift", "sum"),
        highest_score=("robust_z", "max"),
        highest_flagged_units=("daily_reading", "max"),
    ).sort_values(["longest_period_days", "review_days", "highest_score", "building_id"], ascending=[False, False, False, True])
