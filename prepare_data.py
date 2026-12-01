"""Stream BDG2's wide hourly electricity CSV into a compact daily Parquet table."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from runtime_data import write_preparation_manifest


ROOT = Path(__file__).resolve().parent
DEFAULT_INPUT = ROOT / "data" / "electricity.csv"
DEFAULT_OUTPUT = ROOT / "data" / "processed" / "electricity_daily.parquet"
SCORING_VERSION = "weekday-mad-nan-aware-v2"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Wide hourly BDG2 electricity CSV")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output daily Parquet path")
    parser.add_argument("--chunksize", type=int, default=744, help="Hourly rows read per chunk")
    parser.add_argument("--minimum-hours", type=int, default=18, help="Minimum valid hourly readings used for the prepared default outlier score")
    parser.add_argument("--threshold", type=float, default=3.5, help="One-sided robust z-score threshold stored for convenience")
    return parser.parse_args()


def aggregate_chunk(chunk: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    timestamp_col = chunk.columns[0]
    timestamps = pd.to_datetime(chunk.pop(timestamp_col), errors="coerce")
    valid_rows = timestamps.notna()
    timestamps = timestamps.loc[valid_rows].dt.floor("D")
    values = chunk.loc[valid_rows].apply(pd.to_numeric, errors="coerce")
    values.index = timestamps.to_numpy()
    sums = values.groupby(level=0, sort=True).sum(min_count=1)
    counts = values.groupby(level=0, sort=True).count()
    return sums, counts


def compute_robust_scores(
    daily_sum: pd.DataFrame, valid_hours: pd.DataFrame, minimum_hours: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    scores, shifts, _ = compute_review_signals(daily_sum, valid_hours, minimum_hours)
    return scores, shifts


def compute_review_signals(
    daily_sum: pd.DataFrame, valid_hours: pd.DataFrame, minimum_hours: int
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Use up to eight prior same-weekday slots, with four valid values required."""
    if not 1 <= minimum_hours <= 24:
        raise ValueError("minimum-hours must be between 1 and 24")
    eligible_sum = daily_sum.where(valid_hours >= minimum_hours)
    scores = pd.DataFrame(np.nan, index=daily_sum.index, columns=daily_sum.columns, dtype="float32")
    stable_baseline_shift = pd.DataFrame(False, index=daily_sum.index, columns=daily_sum.columns)
    history_counts = pd.DataFrame(0, index=daily_sum.index, columns=daily_sum.columns, dtype="uint8")
    for weekday in range(7):
        dates = daily_sum.index[daily_sum.index.dayofweek == weekday]
        current = eligible_sum.loc[dates]
        if current.empty:
            continue
        values = current.to_numpy(dtype="float64")
        history_values = np.where(np.isfinite(values), values, np.nan)
        padded = np.pad(history_values, ((8, 0), (0, 0)), constant_values=np.nan)
        # Each window contains exactly the preceding eight weekday slots.
        windows = np.lib.stride_tricks.sliding_window_view(padded, 8, axis=0)[:-1]
        counts = np.isfinite(windows).sum(axis=2)
        sufficient = counts >= 4
        baseline_values = np.full(values.shape, np.nan)
        mad_values = np.full(values.shape, np.nan)
        active_windows = windows[sufficient]
        if len(active_windows):
            medians = np.nanmedian(active_windows, axis=1)
            baseline_values[sufficient] = medians
            mad_values[sufficient] = np.nanmedian(np.abs(active_windows - medians[:, None]), axis=1)
        baseline = pd.DataFrame(baseline_values, index=dates, columns=current.columns)
        mad = pd.DataFrame(mad_values, index=dates, columns=current.columns)
        history_counts.loc[dates] = counts.astype("uint8")
        delta = current - baseline
        stable_shift_floor = baseline.abs() * 0.05
        degenerate_scale = baseline.notna() & mad.notna() & (mad <= stable_shift_floor)
        stable_baseline_shift.loc[dates] = (
            baseline.notna() & current.notna() & (current > baseline + 9.0 * baseline.abs())
        )
        # Flat baselines and tenfold jumps are review cues, not comparable
        # standardized scores. Do not divide by tiny MAD values or rank a
        # level shift as if it were an ordinary point outlier.
        unusable_score = degenerate_scale | stable_baseline_shift.loc[dates]
        usable_mad = mad.where(~unusable_score)
        score = 0.6745 * delta / usable_mad.replace(0, np.nan)
        scores.loc[dates] = score.astype("float32")
    return scores, stable_baseline_shift, history_counts


def build_daily(input_path: Path, output_path: Path, chunksize: int, minimum_hours: int) -> pd.DataFrame:
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if not 1 <= minimum_hours <= 24:
        raise ValueError("minimum-hours must be between 1 and 24")
    if chunksize < 1:
        raise ValueError("chunksize must be at least 1")

    sums_parts: list[pd.DataFrame] = []
    counts_parts: list[pd.DataFrame] = []
    columns: list[str] | None = None
    for number, chunk in enumerate(pd.read_csv(input_path, chunksize=chunksize, low_memory=False), start=1):
        if columns is None:
            columns = [str(c) for c in chunk.columns[1:]]
            chunk.columns = [chunk.columns[0], *columns]
        sums, counts = aggregate_chunk(chunk)
        sums_parts.append(sums)
        counts_parts.append(counts)
        if number % 10 == 0:
            print(f"Read {number * chunksize:,} hourly rows...")

    if not sums_parts or columns is None:
        raise ValueError("The input CSV contains no data rows")

    daily_sum = pd.concat(sums_parts).groupby(level=0, sort=True).sum(min_count=1)
    valid_hours = pd.concat(counts_parts).groupby(level=0, sort=True).sum()
    daily_sum = daily_sum.reindex(columns=columns)
    valid_hours = valid_hours.reindex(index=daily_sum.index, columns=columns, fill_value=0)

    # Preserve every day with at least one valid reading. Consumers apply the
    # selected coverage threshold when calculating totals and scores.
    coverage = valid_hours / 24.0
    scores, stable_baseline_shift, history_counts = compute_review_signals(daily_sum, valid_hours, minimum_hours)

    value_long = daily_sum.stack(future_stack=True).rename("daily_reading").reset_index()
    value_long.columns = ["date", "building_id", "daily_reading"]
    coverage_long = coverage.stack(future_stack=True).rename("coverage").reset_index(drop=True)
    hours_long = valid_hours.stack(future_stack=True).rename("valid_hours").reset_index(drop=True)
    score_long = scores.stack(future_stack=True).rename("robust_z").reset_index(drop=True)
    shift_long = stable_baseline_shift.stack(future_stack=True).rename("stable_baseline_shift").reset_index(drop=True)
    result = value_long
    result["valid_hours"] = hours_long.astype("int16")
    result["coverage"] = coverage_long.astype("float32")
    result["robust_z"] = score_long.astype("float32")
    result["stable_baseline_shift"] = shift_long.astype(bool)
    result["history_count"] = history_counts.stack(future_stack=True).to_numpy(dtype="uint8")
    result["building_id"] = result["building_id"].astype(str)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_parquet(output_path, index=False, compression="zstd")
    write_preparation_manifest(input_path, output_path, minimum_hours, len(result), SCORING_VERSION)
    return result


def main() -> None:
    args = parse_args()
    if not np.isfinite(args.threshold) or args.threshold <= 0:
        raise SystemExit("--threshold must be a finite number greater than 0")
    result = build_daily(args.input, args.output, args.chunksize, args.minimum_hours)
    robust_candidates = result["robust_z"] >= args.threshold
    review_candidates = robust_candidates | result["stable_baseline_shift"]
    print(f"Saved {len(result):,} building-days to {args.output}")
    print(f"Buildings: {result['building_id'].nunique():,}")
    print(f"Date range: {result['date'].min()} to {result['date'].max()}")
    print(f"Daily readings with at least one valid hour: {result['daily_reading'].notna().sum():,}")
    print(f"Building-days above robust z-score {args.threshold:g}: {int(robust_candidates.sum()):,}")
    print(f"Stable-baseline increase cues: {int(result['stable_baseline_shift'].sum()):,}")
    print(f"Total review candidates: {int(review_candidates.sum()):,}")


if __name__ == "__main__":
    main()
