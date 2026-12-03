from __future__ import annotations

from pathlib import Path
from functools import partial
import json
import math

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from prepare_data import SCORING_VERSION, compute_review_signals
from runtime_data import prepared_scores_current
from dashboard_logic import (
    building_plot_data, classify_review_status, no_flags_message,
    portfolio_trend, screening_summary,
)
from export_context import build_export_context, export_filename, with_export_context
from review_analysis import (
    ELECTRICITY_UNIT, UNIT_NOTE, UNIT_SOURCE_URL, add_area_comparison, assign_review_periods, floor_area_sqm,
    metadata_completeness, summarize_review_periods, summarize_review_queue,
    with_export_units,
)


ROOT = Path(__file__).resolve().parent
DAILY_FILE = ROOT / "data" / "processed" / "electricity_daily.parquet"
METADATA_FILE = ROOT / "data" / "metadata.csv"

st.set_page_config(page_title="Group 1 | Building Energy Review", page_icon="⚡", layout="wide")


@st.cache_data(max_entries=1, show_spinner="Loading prepared daily data...")
def load_data(
    daily_path: str,
    daily_mtime_ns: int,
    daily_size: int,
    metadata_path: str,
    metadata_mtime_ns: int,
    metadata_size: int,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, int]]:
    daily = pd.read_parquet(daily_path)
    metadata = pd.read_csv(metadata_path, low_memory=False)
    id_col = next((c for c in metadata.columns if c.strip().lower() in {"building_id", "building", "id"}), None)
    metadata_buildings = metadata[id_col].astype(str).nunique() if id_col else len(metadata)
    if id_col:
        metadata = metadata.set_index(id_col)
    metadata.index = metadata.index.astype(str)
    # Repeated building labels use integer codes instead of one string per day.
    daily["building_id"] = daily["building_id"].astype("category")
    daily["date"] = pd.to_datetime(daily["date"], errors="coerce")
    common = set(daily["building_id"]).intersection(metadata.index)
    if not common:
        raise ValueError("No building IDs overlap between prepared electricity data and metadata.")
    daily = daily[daily["building_id"].isin(common)].copy()
    metadata = metadata.loc[sorted(common)].copy()
    if "robust_z" in daily:
        daily["robust_z"] = pd.to_numeric(daily["robust_z"], errors="coerce")
        daily["robust_z"] = daily["robust_z"].where(np.isfinite(daily["robust_z"]))
    return daily, metadata, {"metadata_buildings": int(metadata_buildings), "matched_buildings": int(len(common))}


def find_column(frame: pd.DataFrame, options: tuple[str, ...]) -> str | None:
    normalize = lambda value: "".join(ch for ch in value.lower() if ch.isalnum())
    columns = {normalize(col): col for col in frame.columns}
    return next((columns[key] for option in options if (key := normalize(option)) in columns), None)


def compact_number(value: float | int | None) -> str:
    if value is None or pd.isna(value):
        return "N/A"
    value = float(value)
    for divisor, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "k")):
        if abs(value) >= divisor:
            return f"{value / divisor:,.2f}{suffix}"
    return f"{value:,.0f}"


def short_label(value: str, limit: int = 25) -> str:
    return value if len(value) <= limit else f"{value[:limit - 1]}…"


@st.cache_data(max_entries=12, show_spinner=False)
def verified_prepared_scores(daily_path, daily_version, manifest_version, prepare_version, scoring_version, minimum_hours):
    return prepared_scores_current(Path(daily_path), minimum_hours)


@st.cache_data(max_entries=1, show_spinner="Calculating coverage-adjusted review signals...")
def apply_coverage_scores(data: pd.DataFrame, minimum_hours: int, use_prepared: bool) -> pd.DataFrame:
    """Recalculate scores so the selected coverage rule controls the history."""
    if use_prepared and {"robust_z", "stable_baseline_shift", "history_count"}.issubset(data.columns):
        return data.copy()
    values = data.pivot(index="date", columns="building_id", values="daily_reading")
    hours = data.pivot(index="date", columns="building_id", values="valid_hours")
    scores, stable_shifts, history_counts = compute_review_signals(values, hours, minimum_hours)
    scored = data.copy()
    score_values = scores.stack(future_stack=True).rename("robust_z").reset_index()
    score_values["stable_baseline_shift"] = stable_shifts.stack(future_stack=True).to_numpy(dtype=bool)
    score_values["history_count"] = history_counts.stack(future_stack=True).to_numpy(dtype="uint8")
    scored = scored.drop(columns=["robust_z", "stable_baseline_shift", "history_count"], errors="ignore").merge(
        score_values, on=["date", "building_id"], how="left"
    )
    scored["robust_z"] = scored["robust_z"].astype("float32")
    scored["stable_baseline_shift"] = scored["stable_baseline_shift"].fillna(False).astype(bool)
    return scored


st.caption("CDS568 STRATEGIC VISUAL DATA ANALYTICS · GROUP 1")
st.title("Building Energy Review")
st.caption("Facilities-team decision support: identify buildings and dates that merit an electricity-use review.")
st.caption(UNIT_NOTE)

with st.sidebar.expander("Group 1 · Project and presentation"):
    st.markdown(
        "**Building electricity visual analysis and anomaly review**\n\n"
        "Our question: which buildings and dates should facilities managers inspect first?\n\n"
        "**ZHOU Ziqi** — Group leader; report and presentation integration; opening and closing.\n\n"
        "**YU Zhenrui** — Dashboard implementation, testing and demonstration.\n\n"
        "**LUO Tianrui** — Data provenance, preprocessing and independent verification.\n\n"
        "**ZHUANG Jiajun** — Decision context, visual design and interaction rationale.\n\n"
        "**LIANG Tao** — Case analysis, findings and recommendations."
    )
    for label, filename, mime in (
        ("Download group report (PDF)", "Group1_Report.pdf", "application/pdf"),
        ("Download group presentation (PPTX)", "Group1_Presentation.pptx",
         "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ):
        material = ROOT / "materials" / filename
        if material.is_file():
            st.download_button(label, material.read_bytes(), filename, mime, key=filename)

if not DAILY_FILE.exists() or not METADATA_FILE.exists():
    st.warning("The prepared BDG2 data is not ready yet.")
    st.markdown("Run `python download_data.py`, then `python prepare_data.py`, and refresh this page. See `README.md` for setup.")
    st.stop()

try:
    daily_stat = DAILY_FILE.stat()
    metadata_stat = METADATA_FILE.stat()
    data, metadata, audit_counts = load_data(
        str(DAILY_FILE), daily_stat.st_mtime_ns, daily_stat.st_size,
        str(METADATA_FILE), metadata_stat.st_mtime_ns, metadata_stat.st_size,
    )
except Exception as exc:
    st.error(f"Could not load the prepared dataset: {exc}")
    st.stop()

site_col = find_column(metadata, ("site_id", "site"))
use_col = find_column(metadata, ("primaryspaceusage", "primary_space_usage", "building_type", "use"))
site_values = metadata[site_col].fillna("Unknown").astype(str).str.strip().replace("", "Unknown") if site_col else None
use_values = metadata[use_col].fillna("Unknown").astype(str).str.strip().replace("", "Unknown") if use_col else None

with st.sidebar:
    st.header("Filters")
    st.caption("Leave a filter empty to include all values.")
    with st.expander("Dashboard guide"):
        st.markdown(
            "1. Start with **Portfolio** and keep filters empty for the overall picture.\n"
            "2. Use **Weekly** for seasonality; switch to **Daily** to inspect spikes.\n"
            "3. Open **Relationships** and switch **Compare readings as** to **Per m²** to compare by area.\n"
            "4. Use the **Priority review queue**; distinguish flagged days from consecutive review periods.\n"
            "5. Open **Building detail** and check red flagged dates against schedules and meter records.\n"
            "6. Use **Definitions & audit** to explain units, missing values, processing, and limits."
        )
    sites = sorted(site_values.unique()) if site_values is not None else []
    uses = sorted(use_values.unique()) if use_values is not None else []
    selected_sites = st.multiselect("Site", sites, default=[], placeholder="All sites", help="Limit analysis to buildings from selected BDG2 sites.") if sites else None
    selected_uses = st.multiselect("Primary use", uses, default=[], placeholder="All uses", help="Limit analysis to selected building-use categories. Unknown means metadata was missing.") if uses else None
    minimum_coverage = st.slider("Minimum daily meter coverage", 0.50, 1.00, 0.75, 0.05, help="Minimum fraction of the expected 24 hourly readings required for a building-day to be included. 0.75 means at least 18 hours.")
    threshold = st.slider("Outlier threshold (robust z-score)", 2.0, 8.0, 3.5, 0.5, help="Higher values flag fewer, more extreme days. This is a review screen, not a fault diagnosis.")

minimum_hours = max(1, min(24, math.ceil(24 * minimum_coverage)))
def file_version(path):
    if not path.exists():
        return None
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size


use_prepared = verified_prepared_scores(
    str(DAILY_FILE), file_version(DAILY_FILE), file_version(DAILY_FILE.with_suffix(".manifest.json")),
    file_version(ROOT / "prepare_data.py"), SCORING_VERSION, minimum_hours,
)
if not use_prepared:
    data = apply_coverage_scores(data, minimum_hours, use_prepared=False)
data["eligible_reading"] = data["valid_hours"] >= minimum_hours
data["Review status"] = classify_review_status(data, minimum_hours, threshold)
filtered_ids = metadata.index
if site_col and selected_sites:
    filtered_ids = filtered_ids[site_values.isin(selected_sites)]
if use_col and selected_uses:
    filtered_ids = filtered_ids[use_values.reindex(filtered_ids).isin(selected_uses)]
view = data[data["building_id"].isin(filtered_ids)].copy()
if view.empty:
    st.info("No buildings match the current filters.")
    st.stop()

min_date = view["date"].min().date()
max_date = view["date"].max().date()
selected_dates = st.sidebar.date_input("Date range", value=(min_date, max_date), min_value=min_date, max_value=max_date)
if isinstance(selected_dates, tuple) and len(selected_dates) == 2:
    start_date, end_date = selected_dates
elif isinstance(selected_dates, tuple) and len(selected_dates) == 1:
    start_date = end_date = selected_dates[0]
else:
    start_date = end_date = selected_dates
period = view[view["date"].between(pd.Timestamp(start_date), pd.Timestamp(end_date))].copy()
del data, view
if period.empty:
    st.info("No readings fall in the selected date range.")
    st.stop()

export_context = build_export_context(
    sites=selected_sites, uses=selected_uses, start_date=start_date, end_date=end_date,
    minimum_coverage=minimum_coverage, threshold=threshold,
)


def csv_download(label, table, name, measure=None, **measures):
    exported = with_export_context(table, export_context, **measures)
    st.download_button(label, exported.to_csv(index=False).encode("utf-8-sig"),
                       export_filename(name, export_context, measure), "text/csv")


st.caption(
    f"CSV export scope: {', '.join(selected_sites) if selected_sites else 'All sites'}; "
    f"{', '.join(selected_uses) if selected_uses else 'All uses'}; {start_date} to {end_date}; "
    f"coverage ≥ {minimum_coverage:.0%} ({minimum_hours}/24 hours); robust z ≥ {threshold:g} or a large-increase cue. "
    "Downloads save these filters and include the scope in the filename."
)

# Add stable metadata labels once so every view uses the same building-level keys.
period["Site"] = period["building_id"].map(site_values.to_dict()) if site_values is not None else "All sites"
period["Primary use"] = period["building_id"].map(use_values.to_dict()) if use_values is not None else "All buildings"
period["Site"] = period["Site"].astype("category")
period["Primary use"] = period["Primary use"].astype("category")
period["Month"] = period["date"].dt.month.astype("uint8")

valid = period[period["eligible_reading"] & period["daily_reading"].notna()].copy()
area_values = floor_area_sqm(metadata)
valid["floor_area_sqm"] = valid["building_id"].map(area_values).astype("float64")
valid["daily_units_per_sqm"] = valid["daily_reading"] / valid["floor_area_sqm"]
area_audit = metadata_completeness(metadata, valid["building_id"].unique())
building_count = valid["building_id"].nunique()
observed_coverage = period.groupby("building_id", observed=True)["coverage"].mean().mean()
events = valid[(valid["robust_z"] >= threshold) | valid["stable_baseline_shift"]].copy()
events["Review reason"] = np.where(
    events["stable_baseline_shift"], "Large-increase cue", "Robust z-score threshold"
)
events = assign_review_periods(events)
review_periods = summarize_review_periods(events)
queue = summarize_review_queue(events)
for table in (review_periods, queue):
    table["Site"] = table["building_id"].map(site_values) if site_values is not None else "All sites"
    table["Primary use"] = table["building_id"].map(use_values) if use_values is not None else "All uses"

k1, k2, k3, k4 = st.columns(4)
k1.metric("Buildings", f"{building_count:,}")
k2.metric("Recorded electricity (kWh)", compact_number(valid["daily_reading"].sum(min_count=1)))
k3.metric("Mean daily coverage", f"{observed_coverage:.1%}", help="Average across all selected days before coverage exclusion; not the average of eligible days only.")
k4.metric("Flagged building-days", f"{len(events):,}")
st.caption(
    f"Dataset scope: {audit_counts['metadata_buildings']:,} buildings in metadata; "
    f"{audit_counts['matched_buildings']:,} with matching electricity records; "
    f"{building_count:,} with eligible readings in the current filters."
)
st.caption(
    f"Current eligible buildings: {area_audit['area_available']:,}/{building_count:,} have usable floor area; "
    f"{area_audit['occupants_available']:,}/{building_count:,} have recorded occupants. "
    f"{len(events):,} flagged building-days form {len(review_periods):,} consecutive review periods. "
    "Days and periods are screening counts, not counts of independent faults."
)

with st.expander("Screening coverage & unscored days", expanded=events.empty):
    st.dataframe(screening_summary(period), width="stretch", hide_index=True)
    st.caption("Missing readings and days below coverage are excluded. History requires at least four valid observations in the preceding eight same-weekday slots. Low-variability baselines have no standardized score; the large-increase cue is tested separately. No flag does not establish normal operation.")
    if events.empty:
        st.info(no_flags_message(period))


def open_review_detail(rows, selection_key):
    selected = st.session_state[selection_key]["selection"]["rows"]
    if selected and 0 <= selected[0] < len(rows):
        chosen = rows[selected[0]]
        st.session_state["pending_review_detail"] = (chosen["building_id"], chosen["review_period_id"])


def reset_detail_period():
    st.session_state["detail_period_id"] = "All selected dates"


pending_detail = st.session_state.pop("pending_review_detail", None)
if pending_detail is not None:
    st.session_state["detail_building"], st.session_state["detail_period_id"] = pending_detail
    st.session_state["dashboard_view"] = "Building detail"


overview, relationships, detail, methods = st.tabs(
    ["Portfolio", "Relationships", "Building detail", "Definitions & audit"],
    key="dashboard_view", on_change="rerun",
)

with overview:
    left, right = st.columns([1.6, 1])
    with left:
        trend_period = st.radio("Trend detail", ["Weekly", "Daily"], horizontal=True, index=0)
        weekly = trend_period == "Weekly"
        trend = portfolio_trend(valid, start_date, end_date, weekly)
        trend["range_start"] = trend["period_start"].dt.strftime("%Y-%m-%d")
        trend["range_end"] = trend["period_end"].dt.strftime("%Y-%m-%d")
        period_label = "week" if trend_period == "Weekly" else "day"
        hover_columns = ["range_start", "range_end", "calendar_days", "recorded_days"]
        fig = px.line(trend, x="date", y="daily_reading", title=f"Portfolio electricity by {period_label}",
                      labels={"date": "Week ending (Sunday)" if weekly else "Date", "daily_reading": "Recorded electricity (kWh)"},
                      custom_data=hover_columns, markers=True)
        trend_hover = (
            "Selected dates: %{customdata[0]} to %{customdata[1]}"
            "<br>Recorded electricity: %{y:,.1f} kWh"
            "<br>Selected calendar days: %{customdata[2]}"
            "<br>Days with eligible readings: %{customdata[3]}<extra></extra>"
        )
        fig.update_traces(line_color="#087e8b", marker=dict(color="#087e8b", size=6 if weekly else 4, symbol="circle"),
                          connectgaps=False, hovertemplate=trend_hover)
        if weekly:
            partial_weeks = trend[trend["calendar_days"] < 7]
            if not partial_weeks.empty:
                fig.add_scatter(x=partial_weeks["date"], y=partial_weeks["daily_reading"], mode="markers",
                                name="Partial week (<7 days)", customdata=partial_weeks[hover_columns].to_numpy(),
                                marker=dict(color="#c56a10", size=11, symbol="diamond"), hovertemplate=trend_hover)
        fig.update_layout(height=360, margin=dict(l=8, r=8, t=50, b=8), hovermode="x unified")
        st.plotly_chart(fig, width="stretch")
        if weekly:
            st.caption("Weeks run Monday–Sunday. Orange diamonds mark weeks with fewer than 7 selected calendar days; compare their totals with care. Hover for the actual dates and days with eligible readings. A recorded day has at least one eligible building; the contributing buildings can vary. Missing readings are not filled or extrapolated.")
    with right:
        ranking = valid.groupby("building_id", observed=True, as_index=False).agg(
            recorded_reading=("daily_reading", "sum"),
            eligible_days=("daily_reading", "count"),
            mean_daily_reading=("daily_reading", "mean"),
            mean_coverage=("coverage", "mean"),
        )
        ranking["Site"] = ranking["building_id"].map(site_values) if site_values is not None else "All sites"
        if use_col:
            usage = use_values.to_dict()
            ranking["Primary use"] = ranking["building_id"].map(usage)
        ranking = add_area_comparison(ranking, metadata)
        rank_options = {"Total reading": "recorded_reading", "Mean per eligible day": "mean_daily_reading"}
        if ranking["mean_daily_units_per_sqm"].notna().any():
            rank_options["Mean per eligible day per m²"] = "mean_daily_units_per_sqm"
        rank_measure = st.radio("Rank buildings by", list(rank_options), horizontal=True)
        rank_column = rank_options[rank_measure]
        top = ranking.nlargest(12, rank_column).sort_values(rank_column).copy()
        top["display_building"] = top["building_id"].map(short_label)
        unit_label = {"recorded_reading": "Recorded electricity (kWh)", "mean_daily_reading": "kWh per eligible day", "mean_daily_units_per_sqm": "kWh/m² per eligible day"}[rank_column]
        fig = px.bar(top, x=rank_column, y="building_id", orientation="h", color="Primary use" if use_col else None,
                     title=f"Top buildings by {rank_measure.lower()}", labels={rank_column: unit_label, "building_id": "Building"},
                     custom_data=["building_id", "eligible_days", "mean_daily_reading", "floor_area_sqm"],
                     color_discrete_sequence=["#087e8b", "#ff5a5f", "#3c91e6", "#f4a259", "#72b7b2"])
        fig.update_traces(hovertemplate=f"<b>%{{customdata[0]}}</b><br>{unit_label}: %{{x:,.3f}}<br>Eligible days: %{{customdata[1]}}<br>Mean kWh per eligible day: %{{customdata[2]:,.1f}}<br>Floor area (m²): %{{customdata[3]:,.1f}}<extra></extra>")
        fig.update_yaxes(categoryorder="array", categoryarray=top["building_id"].tolist(),
                         tickmode="array", tickvals=top["building_id"].tolist(), ticktext=top["display_building"].tolist())
        fig.update_layout(height=520, margin=dict(l=160, r=8, t=50, b=100), legend_title_text="Primary use",
                          legend=dict(orientation="h", yanchor="top", y=-0.23, xanchor="left", x=0), yaxis_title=None)
        st.plotly_chart(fig, width="stretch")
        st.caption("Area comparison divides each building's mean eligible-day reading by its positive floor area in m². Area is available in metadata. Raw rankings are not normalized; none of these measures controls for occupancy, weather, or schedules.")

    st.subheader("Priority review queue")
    st.caption("Consecutive flagged calendar days for the same building form one review period within the selected date range. Missing, excluded, or unflagged dates break a period. Sort priority: longest period, flagged days, then highest score. A sustained change may produce many flagged days; neither count establishes independent faults.")
    if events.empty:
        st.info(no_flags_message(period))
    else:
        if use_col:
            queue["Primary use"] = queue["building_id"].map(use_values.to_dict())
        queue_display = queue.rename(columns={"building_id": "Building", "review_days": "Flagged days", "review_periods": "Review periods", "longest_period_days": "Longest period (days)", "stable_baseline_days": "Large-increase days", "highest_score": "Highest robust z-score", "highest_flagged_units": "Highest daily electricity (kWh)"})
        queue_display["Electricity unit"] = ELECTRICITY_UNIT
        queue_rows = queue.head(15).merge(
            review_periods.drop_duplicates("building_id")[["building_id", "review_period_id"]],
            on="building_id", how="left", validate="one_to_one",
        ).to_dict("records")
        st.caption("Select a queue row to open its building and longest review period in Building detail. Select a period row below to open that exact period.")
        st.dataframe(queue_display.head(15), width="stretch", hide_index=True, key="review_queue_selection",
                     on_select=partial(open_review_detail, queue_rows, "review_queue_selection"), selection_mode="single-row")
        csv_download("Download review queue (CSV)", queue_display, "priority_review_queue")
        period_display = review_periods.rename(columns={"stable_baseline_days": "large_increase_days"})
        st.dataframe(period_display.head(100), width="stretch", hide_index=True, key="review_period_selection",
                     on_select=partial(open_review_detail, review_periods.head(100).to_dict("records"), "review_period_selection"), selection_mode="single-row")
        st.caption("Review periods show start/end dates, duration, coverage, and peak readings. Date filters may truncate a period at the selected boundaries.")
        csv_download("Download review periods (CSV)", period_display, "review_periods")

    st.subheader("Review dates")
    st.caption("Candidates are screening cues, not diagnoses. Large-increase cues have no standardized z-score.")
    if events.empty:
        st.info(no_flags_message(period))
    else:
        event_table = events[["date", "building_id", "daily_reading", "coverage", "robust_z", "Review reason", "review_period_id", "period_start", "period_end", "period_days"]].copy()
        event_table["Electricity unit"] = ELECTRICITY_UNIT
        event_table = event_table.rename(columns={"date": "Date", "building_id": "Building", "daily_reading": "Recorded electricity (kWh)", "coverage": "Hourly coverage", "robust_z": "Robust z-score"})
        event_table = event_table.sort_values("Robust z-score", ascending=False)
        event_table["Site"] = event_table["Building"].map(site_values) if site_values is not None else "All sites"
        if use_col:
            event_table["Primary use"] = event_table["Building"].map(use_values.to_dict())
        display_events = event_table.head(500)
        st.dataframe(display_events, width="stretch", hide_index=True)
        st.caption(f"Showing the top {min(500, len(event_table)):,} of {len(event_table):,} flagged days. The download contains all flagged days.")
        csv_download("Download flagged days (CSV)", event_table, "flagged_building_days")

    if not ranking.empty:
        ranking = ranking.sort_values(rank_column, ascending=False)
        ranking["ranking_measure"] = rank_column
        ranking = with_export_units(ranking)
        csv_download("Download building ranking (CSV)", ranking, "building_ranking", rank_column)

with relationships:
    st.subheader("Relationships and comparisons")
    st.caption("Compare recorded electricity in kWh or divide it by each building's floor area. Occupancy, weather, schedules, and meter coverage of the building remain unadjusted, so these are descriptive comparisons.")

    comparison_basis = st.radio("Compare readings as", ["Recorded kWh", "Per m²"], horizontal=True)
    per_area = comparison_basis == "Per m²"
    comparison_label = "kWh/m² per eligible day" if per_area else "kWh per eligible day"
    relation_metric = st.radio("Measure", ["Mean daily reading", "Median daily reading"], horizontal=True)
    metric_name = "mean_daily_reading" if relation_metric.startswith("Mean") else "median_daily_reading"
    by_building = valid.groupby(["building_id", "Site", "Primary use"], observed=True, as_index=False).agg(
        mean_daily_reading=("daily_reading", "mean"),
        median_daily_reading=("daily_reading", "median"),
        eligible_days=("daily_reading", "count"),
    )
    by_building = add_area_comparison(by_building, metadata)
    by_building["median_daily_units_per_sqm"] = by_building["median_daily_reading"] / by_building["floor_area_sqm"]
    by_building = with_export_units(by_building)
    if per_area:
        metric_name = "mean_daily_units_per_sqm" if relation_metric.startswith("Mean") else "median_daily_units_per_sqm"
    comparison_buildings = by_building[by_building[metric_name].notna()]
    st.caption(f"Comparison includes {len(comparison_buildings):,} buildings with a valid selected measure. Area-normalized views omit missing, non-finite, or non-positive floor areas; no area or occupants are imputed.")

    use_summary = comparison_buildings.groupby("Primary use", observed=True, as_index=False).agg(
        typical_reading=(metric_name, "median"),
        buildings=("building_id", "nunique"),
        eligible_days=("eligible_days", "sum"),
    ).sort_values("typical_reading", ascending=False)
    site_summary = comparison_buildings.groupby("Site", observed=True, as_index=False).agg(
        typical_reading=(metric_name, "median"),
        buildings=("building_id", "nunique"),
    ).sort_values("typical_reading", ascending=False)

    min_use_buildings = 10
    min_site_buildings = 5
    use_plot_data = use_summary[use_summary["buildings"] >= min_use_buildings].copy()
    site_plot_data = site_summary[site_summary["buildings"] >= min_site_buildings].copy()

    r1, r2 = st.columns(2)
    with r1:
        st.markdown("**Building use and typical daily reading**")
        if use_col and not use_plot_data.empty:
            use_plot = use_plot_data.head(15).sort_values("typical_reading")
            fig = px.bar(use_plot, x="typical_reading", y="Primary use", orientation="h",
                         custom_data=["buildings"],
                         labels={"typical_reading": comparison_label, "buildings": "Buildings"},
                         color="typical_reading", color_continuous_scale="Teal")
            fig.update_traces(hovertemplate="%{y}<br>Typical: %{x:,.3f}<br>Buildings: %{customdata[0]}<extra></extra>")
            fig.update_layout(height=500, margin=dict(l=8, r=8, t=20, b=8), coloraxis_showscale=False, yaxis_title=None)
            st.plotly_chart(fig, width="stretch")
            st.caption(f"Bar length is the median of the selected mean/median daily measure across buildings; every building has equal weight. Categories with fewer than {min_use_buildings} buildings are hidden; hover for the building count.")
        else:
            st.info("No primary-use groups have enough buildings for comparison, or metadata does not contain a primary-use field.")
    with r2:
        st.markdown("**Site and typical daily reading**")
        if site_col and not site_plot_data.empty:
            site_plot = site_plot_data.head(20).sort_values("typical_reading")
            site_plot["display_site"] = site_plot["Site"].map(short_label)
            fig = px.bar(site_plot, x="typical_reading", y="display_site", orientation="h", custom_data=["Site", "buildings"],
                         labels={"typical_reading": comparison_label, "display_site": "Site", "buildings": "Buildings"},
                         color="typical_reading", color_continuous_scale="Teal")
            fig.update_traces(hovertemplate="%{customdata[0]}<br>Typical: %{x:,.3f}<br>Buildings: %{customdata[1]}<extra></extra>")
            fig.update_layout(height=500, margin=dict(l=100, r=8, t=20, b=8), coloraxis_showscale=False, yaxis_title=None)
            st.plotly_chart(fig, width="stretch")
            st.caption(f"Use this to locate sites with higher typical recorded use; it is not a site-efficiency ranking. Sites with fewer than {min_site_buildings} buildings are hidden.")
        else:
            st.info("No sites have enough buildings for comparison, or metadata does not contain a site field.")

    st.markdown("**Month and recorded use**")
    month_order = list(range(1, 13))
    monthly_input = valid[["Month", "Primary use", "building_id"]].assign(
        comparison_reading=valid["daily_units_per_sqm"] if per_area else valid["daily_reading"]
    )
    monthly_input = monthly_input[monthly_input["comparison_reading"].notna()]
    monthly = monthly_input.groupby(["Month", "Primary use"], observed=True, as_index=False).agg(
        mean_daily_reading=("comparison_reading", "mean"),
        building_days=("building_id", "count"),
    )
    monthly = monthly[monthly["Primary use"].isin(use_plot_data["Primary use"])]
    monthly["Month"] = pd.Categorical(monthly["Month"], categories=month_order, ordered=True)
    if use_col:
        fig = px.line(monthly.sort_values("Month"), x="Month", y="mean_daily_reading", color="Primary use", markers=True,
                      labels={"mean_daily_reading": comparison_label, "Month": "Month"},
                      title="Seasonal pattern by building use")
    else:
        overall_monthly = monthly_input.groupby("Month", observed=True, as_index=False)["comparison_reading"].mean()
        fig = px.line(overall_monthly, x="Month", y="comparison_reading", markers=True, labels={"comparison_reading": comparison_label}, title="Seasonal pattern")
    fig.update_layout(height=400, margin=dict(l=8, r=8, t=50, b=8), xaxis=dict(dtick=1))
    st.plotly_chart(fig, width="stretch")
    st.caption("Monthly points average eligible building-days; the contributing buildings may change by month. A seasonal peak alone does not identify its cause.")

    with st.expander("How to read these relationships"):
        st.markdown(
            "- A higher bar means a higher typical recorded reading per building-day in the selected period. It does not mean the building is less efficient.\n"
            "- A seasonal line shows whether recorded use changes by month and whether the pattern differs by primary use.\n"
            "- Site and use comparisons should be paired with coverage and building counts. Small groups can be unstable.\n"
            "- Use the filters on the left to compare a subset, then download the flagged-day and ranking CSVs for evidence in the report."
        )

with detail:
    available_buildings = sorted(period["building_id"].unique())
    if st.session_state.get("detail_building") not in available_buildings:
        st.session_state["detail_building"] = available_buildings[0]
        st.session_state["detail_period_id"] = "All selected dates"
    building = st.selectbox("Building", available_buildings, key="detail_building", on_change=reset_detail_period)
    building_data = period[period["building_id"] == building].sort_values("date")
    building_periods = review_periods[review_periods["building_id"] == building]
    period_lookup = building_periods.set_index("review_period_id")
    focus_options = ["All selected dates", *period_lookup.index.tolist()]
    if st.session_state.get("detail_period_id") not in focus_options:
        st.session_state["detail_period_id"] = "All selected dates"

    def period_label(period_id):
        if period_id == "All selected dates":
            return period_id
        row = period_lookup.loc[period_id]
        return f"{row['period_start']:%Y-%m-%d} to {row['period_end']:%Y-%m-%d} · {int(row['review_days'])} flagged days"

    focus_period = st.selectbox("Focus review period", focus_options, key="detail_period_id", format_func=period_label)
    detail_start, detail_end = pd.Timestamp(start_date), pd.Timestamp(end_date)
    if focus_period != "All selected dates":
        focused = period_lookup.loc[focus_period]
        detail_start = max(pd.Timestamp(start_date), focused["period_start"] - pd.Timedelta(days=14))
        detail_end = min(pd.Timestamp(end_date), focused["period_end"] + pd.Timedelta(days=14))
        building_data = building_data[building_data["date"].between(detail_start, detail_end)]
        st.caption(f"Detail range: {detail_start:%Y-%m-%d} to {detail_end:%Y-%m-%d}; selected review period plus up to 14 days of context on each side. Detail metrics describe this range. Portfolio filters and downloads keep their selected scope.")
    meta = metadata.loc[building]
    fields = [c for c in (site_col, use_col, find_column(metadata, ("sqm",)), find_column(metadata, ("occupants",))) if c]
    description = [f"{field}: {meta[field] if pd.notna(meta[field]) else 'Unknown'}" for field in fields if field in meta]
    if description:
        st.caption(" | ".join(description))
    chart_data = building_data[building_data["eligible_reading"] & building_data["daily_reading"].notna()]
    plot_data = building_plot_data(building_data, detail_start, detail_end)
    fig = px.line(plot_data, x="date", y="daily_reading", title=f"Daily electricity for {building}", markers=True,
                  labels={"date": "Date", "daily_reading": "Recorded electricity (kWh)"})
    fig.update_traces(line_color="#087e8b", marker=dict(color="#087e8b", size=4, symbol="circle"), connectgaps=False)
    flagged_dates = chart_data[chart_data["robust_z"] >= threshold]
    shift_dates = chart_data[chart_data["stable_baseline_shift"]]
    if not flagged_dates.empty:
        fig.add_scatter(x=flagged_dates["date"], y=flagged_dates["daily_reading"], mode="markers", name="Flagged day", marker=dict(color="#ff5a5f", size=8))
    if not shift_dates.empty:
        fig.add_scatter(x=shift_dates["date"], y=shift_dates["daily_reading"], mode="markers", name="Large-increase cue", marker=dict(color="#e39a2d", size=10, symbol="triangle-up"))
    if focus_period != "All selected dates":
        fig.add_vrect(x0=focused["period_start"], x1=focused["period_end"] + pd.Timedelta(days=1), fillcolor="#ff5a5f", opacity=0.12, line_width=0, layer="below")
    fig.update_layout(height=430, margin=dict(l=8, r=8, t=50, b=8))
    st.plotly_chart(fig, width="stretch")
    st.caption("Line breaks indicate missing readings or days below the selected coverage threshold. Dates remain on the daily axis; readings are not interpolated. Zero readings remain valid plotted values when coverage qualifies.")
    total = chart_data["daily_reading"].sum(min_count=1)
    building_events = events[(events["building_id"] == building) & events["date"].between(building_data["date"].min(), building_data["date"].max())]
    if building_events.empty:
        st.info(no_flags_message(building_data))
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Recorded electricity (kWh)", f"{total:,.1f}" if pd.notna(total) else "N/A")
    c2.metric("Eligible days", f"{len(chart_data):,}")
    c3.metric("Flagged days", f"{len(building_events):,}")
    c4.metric("Review periods", f"{building_events['review_period_id'].nunique():,}")
    if not chart_data.empty and pd.notna(area_values.get(building)):
        st.caption(f"Floor area: {area_values[building]:,.1f} m². Mean electricity per eligible day per m²: {chart_data['daily_reading'].mean() / area_values[building]:,.3f} kWh/m² per eligible day.")
    st.dataframe(screening_summary(building_data), width="stretch", hide_index=True)
    st.dataframe(building_periods.rename(columns={"stable_baseline_days": "large_increase_days"}), width="stretch", hide_index=True)
    detail_table = building_data[["date", "daily_reading", "valid_hours", "coverage", "history_count", "robust_z", "stable_baseline_shift", "Review status"]].rename(columns={
        "date": "Date", "daily_reading": "Recorded electricity (kWh)", "valid_hours": "Valid hours",
        "coverage": "Coverage", "robust_z": "Robust z-score", "stable_baseline_shift": "Large-increase cue",
        "history_count": "Valid prior same-weekday observations",
    })
    st.dataframe(detail_table, width="stretch", hide_index=True, height=360)

with methods:
    st.subheader("Metric definitions")
    st.markdown(
        "- **Daily electricity (kWh):** sum of available hourly energy readings. BDG2 already standardizes energy meters to kWh; this project applies no further conversion. Incomplete days retain only the recorded hours' energy.\n"
        "- **Coverage:** valid hourly readings divided by the expected 24 hours in a day. The dashboard excludes days below the selected minimum from totals and rankings.\n"
        "- **Outlier score:** one-sided robust z-score using prior observations for the same building and weekday. The baseline uses up to eight prior weeks and requires at least four valid observations meeting the coverage rule. Median and MAD ignore missing or excluded historical values. If historical MAD is at most 5% of baseline or the current value rises to more than ten times a positive baseline, the score is left blank. Large-increase cues are evaluated separately; low variability alone does not flag a day.\n"
        "- **Ranking:** total recorded kWh, mean kWh per eligible day, or mean kWh per eligible day divided by positive floor area in m². Only the third option adjusts for area. Occupancy, weather, and schedules are not adjusted.\n"
        "- **Review period:** consecutive flagged calendar days for one building within the selected range. A missing, excluded, or unflagged day breaks the period. Days and periods do not count independent faults. Queue priority uses longest duration, flagged days, and peak robust score."
    )
    st.subheader("Interpretation limits")
    st.markdown(
        "A flagged day may reflect weather, operating schedules, occupancy, a meter issue, or an operational change. Check the building context and meter records before recommending action. Missing readings are not imputed. Zero values are retained. This dashboard supports triage and does not estimate savings or prove equipment faults."
    )
    st.subheader("Data audit")
    st.markdown(
        "**Source.** Building Data Genome Project 2 (BDG2), using its cleaned electricity meter table and metadata. The dataset documentation describes hourly readings collected over 2016–2017.\n\n"
        f"**Units.** {UNIT_NOTE} See [Miller et al. (2020), Data Records and Usage Notes]({UNIT_SOURCE_URL}) and `UNIT_VERIFICATION.md` for the source evidence.\n\n"
        f"**Metadata availability.** Of the {building_count:,} current eligible buildings, {area_audit['area_available']:,} have positive finite floor area and {area_audit['occupants_available']:,} have recorded occupants (including zero). Area comes from BDG2's `sqm` field and is used by the optional area comparison. Missing occupancy is not filled.\n\n"
        "**Official cleaning.** The input is the repository's `electricity_cleaned.csv`. Its upstream cleaning is credited to BDG2; this project does not silently reproduce or claim those upstream rules. Our additional processing is timestamp parsing, numeric coercion, daily aggregation, coverage calculation, and historical outlier scoring.\n\n"
        f"**Missing values.** Missing/non-numeric hourly cells are treated as invalid readings and are not imputed. A day must have at least the selected minimum coverage (currently {minimum_coverage:.0%}, equivalent to {minimum_hours} of 24 hours) to enter totals, rankings, relationships, and outlier events."
    )
    record_path = ROOT / "data" / "download_record.json"
    if record_path.exists():
        try:
            record = json.loads(record_path.read_text(encoding="utf-8-sig"))
            st.caption(f"Download record: {record.get('downloaded_at') or 'Original download date unverified; see DATA_PROVENANCE.md'}. Source revision: {record.get('source_commit') or 'not recorded'}.")
        except (ValueError, OSError):
            st.caption("Download record could not be read; see DATA_PROVENANCE.md.")
    else:
        st.caption("Original download date unverified. See DATA_PROVENANCE.md for the recorded revision.")
    csv_download("Download filtered relationship table (CSV)", by_building, "building_relationships", metric_name,
                 comparison_basis=comparison_basis, comparison_measure=metric_name)

# Widgets retain their small rendered results; release the full daily tables
# between interactions so concurrent visitors do not keep duplicate datasets.
del period, valid, monthly_input, events
