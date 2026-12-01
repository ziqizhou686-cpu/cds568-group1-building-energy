"""Generate report-ready findings from the prepared BDG2 daily table."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from prepare_data import compute_review_signals
from export_context import build_export_context, with_export_context
from review_analysis import (
    UNIT_NOTE, add_area_comparison, assign_review_periods, metadata_completeness,
    summarize_review_periods, summarize_review_queue, unit_provenance,
)


ROOT = Path(__file__).resolve().parent
DEFAULT_DAILY = ROOT / "data" / "processed" / "electricity_daily.parquet"
DEFAULT_METADATA = ROOT / "data" / "metadata.csv"
DEFAULT_OUTPUT = ROOT / "analysis_results"


def find_column(frame: pd.DataFrame, options: tuple[str, ...]) -> str | None:
    normalize = lambda value: "".join(ch for ch in str(value).lower() if ch.isalnum())
    columns = {normalize(col): col for col in frame.columns}
    return next((columns[normalize(option)] for option in options if normalize(option) in columns), None)


def args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", type=Path, default=DEFAULT_DAILY)
    parser.add_argument("--metadata", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--minimum-coverage", type=float, default=0.75)
    parser.add_argument("--threshold", type=float, default=3.5)
    return parser.parse_args()


def fmt(value: float | int | None) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    return f"{float(value):,.2f}"


def main() -> None:
    config = args()
    if not 0 < config.minimum_coverage <= 1:
        raise SystemExit("--minimum-coverage must be greater than 0 and at most 1")
    if not np.isfinite(config.threshold) or config.threshold <= 0:
        raise SystemExit("--threshold must be a finite number greater than 0")
    if not config.daily.exists():
        raise SystemExit(f"Missing prepared table: {config.daily}. Run prepare_data.py first.")
    if not config.metadata.exists():
        raise SystemExit(f"Missing metadata file: {config.metadata}")

    daily = pd.read_parquet(config.daily)
    metadata = pd.read_csv(config.metadata, low_memory=False)
    id_col = find_column(metadata, ("building_id", "building", "id"))
    if id_col:
        metadata = metadata.set_index(id_col)
    metadata.index = metadata.index.astype(str)
    daily["building_id"] = daily["building_id"].astype(str)
    daily["date"] = pd.to_datetime(daily["date"], errors="coerce")
    daily = daily[daily["building_id"].isin(metadata.index)].copy()
    minimum_hours = max(1, min(24, int(np.ceil(24 * config.minimum_coverage))))
    values = daily.pivot(index="date", columns="building_id", values="daily_reading")
    hours = daily.pivot(index="date", columns="building_id", values="valid_hours")
    scores, stable_shifts, history_counts = compute_review_signals(values, hours, minimum_hours)
    score_values = scores.stack(future_stack=True).rename("robust_z").reset_index()
    score_values["stable_baseline_shift"] = stable_shifts.stack(future_stack=True).to_numpy(dtype=bool)
    score_values["history_count"] = history_counts.stack(future_stack=True).to_numpy(dtype="uint8")
    daily = daily.drop(columns=["robust_z", "stable_baseline_shift", "history_count"], errors="ignore").merge(
        score_values, on=["date", "building_id"], how="left"
    )
    daily["stable_baseline_shift"] = daily["stable_baseline_shift"].fillna(False).astype(bool)

    site_col = find_column(metadata, ("site_id", "site"))
    use_col = find_column(metadata, ("primaryspaceusage", "primary_space_usage", "building_type", "use"))
    def labels(column: str | None, fallback: str) -> pd.Series | str:
        if not column:
            return fallback
        values = metadata[column].fillna("Unknown").astype(str).str.strip().replace("", "Unknown")
        return daily["building_id"].map(values)

    daily["Site"] = labels(site_col, "All sites")
    daily["Primary use"] = labels(use_col, "All buildings")
    daily["robust_z"] = pd.to_numeric(daily.get("robust_z"), errors="coerce")
    daily["robust_z"] = daily["robust_z"].where(np.isfinite(daily["robust_z"]))
    eligible = daily[(daily["coverage"] >= config.minimum_coverage) & daily["daily_reading"].notna()].copy()
    flagged = eligible[(eligible["robust_z"] >= config.threshold) | eligible["stable_baseline_shift"]].copy()
    flagged["review_reason"] = np.where(
        flagged["stable_baseline_shift"], "Increase from stable baseline", "Robust z-score threshold"
    )
    flagged = assign_review_periods(flagged)
    review_periods = summarize_review_periods(flagged)
    label_table = daily.drop_duplicates("building_id").set_index("building_id")
    for column in ("Site", "Primary use"):
        review_periods[column] = review_periods["building_id"].map(label_table[column])
    audit = metadata_completeness(metadata, eligible["building_id"].unique())

    building = eligible.groupby("building_id", as_index=False).agg(
        recorded_units=("daily_reading", "sum"),
        mean_daily_units=("daily_reading", "mean"),
        typical_daily_units=("daily_reading", "median"),
        eligible_days=("daily_reading", "count"),
        mean_coverage=("coverage", "mean"),
    ).sort_values("recorded_units", ascending=False)
    building["Site"] = building["building_id"].map(daily.drop_duplicates("building_id").set_index("building_id")["Site"])
    building["Primary use"] = building["building_id"].map(daily.drop_duplicates("building_id").set_index("building_id")["Primary use"])
    building = add_area_comparison(building.rename(columns={"mean_daily_units": "mean_daily_reading"}), metadata).rename(columns={"mean_daily_reading": "mean_daily_units"})
    building["typical_daily_units_per_sqm"] = building["typical_daily_units"] / building["floor_area_sqm"]
    building["raw_total_rank"] = building["recorded_units"].rank(method="min", ascending=False)
    building["area_mean_rank"] = building["mean_daily_units_per_sqm"].rank(method="min", ascending=False)

    use_summary = building.groupby("Primary use", as_index=False).agg(
        buildings=("building_id", "nunique"),
        median_building_daily_units=("typical_daily_units", "median"),
        total_recorded_units=("recorded_units", "sum"),
    ).sort_values("median_building_daily_units", ascending=False)
    site_summary = building.groupby("Site", as_index=False).agg(
        buildings=("building_id", "nunique"),
        median_building_daily_units=("typical_daily_units", "median"),
        total_recorded_units=("recorded_units", "sum"),
    ).sort_values("median_building_daily_units", ascending=False)
    monthly = eligible.assign(month=eligible["date"].dt.month).groupby("month", as_index=False)["daily_reading"].mean()
    peak_month = monthly.loc[monthly["daily_reading"].idxmax()] if not monthly.empty else None
    queue = summarize_review_queue(flagged)
    queue["Site"] = queue["building_id"].map(building.set_index("building_id")["Site"])
    queue["Primary use"] = queue["building_id"].map(building.set_index("building_id")["Primary use"])
    area_use = building[building["typical_daily_units_per_sqm"].notna()].groupby("Primary use", as_index=False).agg(
        buildings=("building_id", "nunique"),
        median_building_daily_units_per_sqm=("typical_daily_units_per_sqm", "median"),
    ).sort_values("median_building_daily_units_per_sqm", ascending=False)

    config.output_dir.mkdir(parents=True, exist_ok=True)
    export_context = build_export_context(
        sites=None, uses=None, start_date=daily["date"].min(), end_date=daily["date"].max(),
        minimum_coverage=config.minimum_coverage, threshold=config.threshold,
    )
    for name, table in {
        "building_summary": building, "use_summary": use_summary, "site_summary": site_summary,
        "monthly_summary": monthly, "priority_review_queue": queue, "review_periods": review_periods,
        "flagged_building_days": flagged, "area_use_summary": area_use,
    }.items():
        with_export_context(table, export_context, export_table=name).to_csv(config.output_dir / f"{name}.csv", index=False)

    record_path = config.metadata.parent / "download_record.json"
    record = json.loads(record_path.read_text(encoding="utf-8-sig")) if record_path.exists() else {}
    analysis_config = {
        **export_context,
        "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(),
        "minimum_coverage": config.minimum_coverage, "minimum_hours": minimum_hours,
        "robust_z_threshold": config.threshold, **unit_provenance(),
        "area_field": "sqm", "area_measure": "mean eligible-day reading / positive floor area in square metres",
        "metadata_completeness_eligible_buildings": audit,
        "review_candidate_building_days": len(flagged), "review_periods": len(review_periods),
        "buildings_with_candidates": len(queue),
        "downloaded_at": record.get("downloaded_at"), "source_commit": record.get("source_commit"),
        "review_period_definition": "Consecutive flagged calendar dates per building; any missing, excluded, or unflagged date breaks a period. Periods do not count independent faults.",
    }
    (config.output_dir / "analysis_config.json").write_text(json.dumps(analysis_config, indent=2), encoding="utf-8")

    top_building = building.iloc[0] if not building.empty else None
    top_use = use_summary.iloc[0] if not use_summary.empty else None
    top_site = site_summary.iloc[0] if not site_summary.empty else None
    lines = [
        "# BDG2 Building Energy Review: data-derived findings",
        "",
        f"This file is generated from the local prepared Parquet table. {UNIT_NOTE}",
        "Unit source: [Miller et al. (2020), Data Records: Raw meter data / Cleaned meter data; Usage Notes: Relation with GEPIII competition](https://www.nature.com/articles/s41597-020-00712-x). See UNIT_VERIFICATION.md for the exact file verification.",
        "",
        "## Audience and decisions",
        "The facilities manager uses this system to choose buildings and date ranges for manual meter and operating-schedule review. Questions: which changes persist, which buildings differ after accounting for area, and which apparent differences may reflect coverage or building context?",
        "",
        "## Scope and quality",
        f"- Date range: {eligible['date'].min()} to {eligible['date'].max()}",
        f"- Settings: minimum coverage {config.minimum_coverage:.0%} ({minimum_hours}/24 hours); robust z-score threshold {config.threshold:g}",
        "- Historical scoring: up to eight prior same-weekday slots, at least four valid coverage-eligible values; missing values excluded from both median and MAD.",
        "- Scope: all sites and all uses; browser filters are not read by this generator. CSVs retain the scope and scoring version in each row.",
        f"- Buildings with eligible readings: {eligible['building_id'].nunique():,}",
        f"- Eligible building-days: {len(eligible):,}",
        f"- Mean coverage among eligible rows: {eligible['coverage'].mean():.1%}",
        f"- Review candidate building-days: {len(flagged):,}",
        f"- Consecutive review periods: {len(review_periods):,}; these are not independent fault counts",
        f"- Eligible buildings with positive finite floor area: {audit['area_available']:,}/{audit['buildings']:,}; with recorded occupants (including zero): {audit['occupants_available']:,}/{audit['buildings']:,}",
        f"- Original download date: {record.get('downloaded_at') or 'unverified; local file timestamps are not proof of download date'}",
        f"- Candidates from a stable-baseline increase: {int(flagged['stable_baseline_shift'].sum()):,}",
        f"- Candidates at robust z-score >= {config.threshold:g}: {int((flagged['robust_z'] >= config.threshold).sum()):,}",
        "",
        "## Findings",
    ]
    if top_building is not None:
        lines.append(f"- **Highest recorded total:** building `{top_building['building_id']}` has {fmt(top_building['recorded_units'])} kWh across {int(top_building['eligible_days']):,} eligible days (use: {top_building['Primary use']}; site: {top_building['Site']}).")
    if top_use is not None:
        lines.append(f"- **Highest typical building-day by use:** `{top_use['Primary use']}` has a median building typical daily electricity of {fmt(top_use['median_building_daily_units'])} kWh per eligible day across {int(top_use['buildings']):,} buildings.")
    if top_site is not None:
        lines.append(f"- **Highest typical building-day by site:** `{top_site['Site']}` has a median building typical daily electricity of {fmt(top_site['median_building_daily_units'])} kWh per eligible day across {int(top_site['buildings']):,} buildings.")
    if peak_month is not None:
        lines.append(f"- **Seasonality:** month {int(peak_month['month'])} has the highest mean eligible building-day electricity at {fmt(peak_month['daily_reading'])} kWh per eligible day in the selected period.")
    else:
        lines.append("- **Seasonality:** no eligible monthly readings were available.")
    lines.append(f"- **Review queue:** {len(queue):,} buildings have at least one review candidate. Rank by longest consecutive period, flagged-day count, then peak robust score. A persistent change may generate many daily flags; a period may also contain several causes.")
    area_ranked = building.dropna(subset=["mean_daily_units_per_sqm"]).sort_values("mean_daily_units_per_sqm", ascending=False)
    lines += ["", "## Concrete cases and decision value"]
    if top_building is not None and pd.notna(top_building["floor_area_sqm"]):
        lines.append(
            f"- **Area comparison:** `{top_building['building_id']}` is raw-total rank {int(top_building['raw_total_rank'])}, "
            f"with {fmt(top_building['floor_area_sqm'])} m² and {fmt(top_building['mean_daily_units_per_sqm'])} kWh/m² per eligible day "
            f"(area-mean rank {int(top_building['area_mean_rank'])}). Raw totals combine building size and eligible duration; the area comparison helps choose peers, but does not establish inefficiency."
        )
    if not area_ranked.empty:
        area_top = area_ranked.iloc[0]
        lines.append(f"- **Highest area-adjusted daily reading:** `{area_top['building_id']}` has {fmt(area_top['mean_daily_units_per_sqm'])} kWh/m² per eligible day across {int(area_top['eligible_days'])} days and {fmt(area_top['floor_area_sqm'])} m². Compare within its site `{area_top['Site']}` and use `{area_top['Primary use']}`; verify the meter's building coverage and operating context before acting.")
    for _, case in review_periods.drop_duplicates("building_id").head(2).iterrows():
        before = eligible[(eligible["building_id"] == case["building_id"]) & eligible["date"].between(case["period_start"] - pd.Timedelta(days=28), case["period_start"] - pd.Timedelta(days=1))]
        lines.append(
            f"- **Sustained-change review:** `{case['building_id']}`, {case['period_start']:%Y-%m-%d} to {case['period_end']:%Y-%m-%d}: "
            f"{int(case['review_days'])} flagged days grouped into one review period; minimum daily coverage {case['minimum_coverage']:.0%}; "
            f"peak daily electricity {fmt(case['highest_flagged_units'])} kWh; highest available robust z-score {fmt(case['highest_score'])}; "
            f"{int(case['stable_baseline_days'])} stable-baseline flagged days. The preceding 28 calendar days contain {len(before)} eligible days "
            f"with median {fmt(before['daily_reading'].median())} kWh per eligible day (descriptive context, not the scoring baseline). "
            "Check the onset against meter records and schedule/control changes before considering equipment inspection. This is evidence for one sustained-pattern review, not proof of that many faults."
        )
    lines += [
        "",
        "## Recommendations",
        "1. Start with the longest consecutive review periods, using start/end dates and coverage to plan manual investigation. Review days and periods separately; neither is a fault count.",
        "2. Use the optional area-adjusted view and use/site peer groups. Floor area is available and used; occupancy is sparsely recorded and is not normalized. Weather, schedules, and meter coverage of each building remain unadjusted, so a high value does not establish inefficiency.",
        "3. Review low-coverage rows and meter quality before interpreting a low reading as low consumption; missing hourly values are not imputed.",
        "4. If a repeated pattern is confirmed, ask the facilities team to check schedules, HVAC setpoints, control overrides, and meter calibration for the relevant building.",
        "",
        "## Data and processing note",
        "- Source: Building Data Genome Project 2 cleaned electricity table and metadata.",
        "- Additional processing: timestamp parsing, numeric coercion, daily sum, valid-hour coverage, same-weekday robust score, and coverage filtering.",
        "- Missing values: invalid hourly readings are not imputed; days below the selected coverage threshold are excluded from primary summaries.",
        "- Robust scores are unavailable when same-weekday historical MAD is at most 5% of the absolute baseline. Only values above baseline + 9 * abs(baseline) create a separate stable-baseline review cue; low variability alone does not flag a day.",
        "- Area comparison: mean daily reading / positive finite `sqm`. Missing, non-finite, or non-positive areas are excluded from this comparison; occupancy is not imputed. Area is from BDG2 metadata, not an additional external dataset.",
        "- Consecutive flagged dates are grouped per building; missing, low-coverage, and unflagged dates split periods. Period boundaries refer to the analyzed date range.",
        "- Electricity is hourly energy in kWh according to the official BDG2 paper; sum available hourly values to obtain recorded daily kWh. The dataset has already converted site units, so no further rescaling is applied. Values are not extrapolated to missing hours.",
        "- Monetary savings are not estimated: the analysis contains neither a validated savings baseline nor electricity tariffs. Verified energy units alone do not establish savings.",
        "- The findings are screening evidence, not causal estimates or proof of equipment faults.",
    ]
    (config.output_dir / "findings_and_recommendations.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote findings to {config.output_dir}")
    print(f"Top building: {top_building['building_id'] if top_building is not None else 'N/A'}")
    print(f"Peak month: {int(peak_month['month']) if peak_month is not None else 'N/A'}")
    print(f"Priority buildings: {len(queue):,}")


if __name__ == "__main__":
    main()
