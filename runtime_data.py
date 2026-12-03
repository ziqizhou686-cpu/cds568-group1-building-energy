"""Validate portable prepared data and rebuild only when local raw data is needed."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def prepared_scores_current(daily: Path, minimum_hours: int) -> bool:
    """Trust stored scores only when data, implementation and settings match."""
    from prepare_data import SCORING_VERSION
    try:
        record = json.loads(manifest_path(daily).read_text(encoding="utf-8"))
        return (
            record.get("schema_version") == 1
            and record.get("minimum_hours") == minimum_hours
            and record.get("scoring_version") == SCORING_VERSION
            and record.get("preparation_script_sha256") == sha256_file(ROOT / "prepare_data.py")
            and record.get("daily_sha256") == sha256_file(daily)
        )
    except (OSError, ValueError):
        return False


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_path(daily: Path) -> Path:
    return daily.with_suffix(".manifest.json")


def write_preparation_manifest(source, daily, minimum_hours, rows, scoring_version):
    record = {
        "schema_version": 1,
        "prepared_at": datetime.now(timezone.utc).isoformat(),
        "preparation_script_sha256": sha256_file(ROOT / "prepare_data.py"),
        "source_sha256": sha256_file(source),
        "daily_sha256": sha256_file(daily),
        "minimum_hours": minimum_hours,
        "scoring_version": scoring_version,
        "building_days": rows,
        "note": "Portable hashes; no absolute paths or file modification times are required.",
    }
    manifest_path(daily).write_text(json.dumps(record, indent=2), encoding="utf-8")


def ensure_prepared(daily, source, metadata):
    from prepare_data import SCORING_VERSION, build_daily
    import pandas as pd

    if not metadata.is_file():
        raise FileNotFoundError("Missing data/metadata.csv. Restore it from the submission ZIP or run python download_data.py.")
    try:
        record = json.loads(manifest_path(daily).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    valid = (
        daily.is_file() and record.get("schema_version") == 1
        and record.get("preparation_script_sha256") == sha256_file(ROOT / "prepare_data.py")
        and record.get("scoring_version") == SCORING_VERSION and record.get("minimum_hours") == 18
        and record.get("daily_sha256") == sha256_file(daily)
    )
    if valid and source.is_file():
        valid = record.get("source_sha256") == sha256_file(source)
    if not valid:
        if not source.is_file():
            raise ValueError(
                "Prepared data or its manifest is missing, changed, or belongs to different preparation rules. "
                "Restore data/processed and prepare_data.py from the same submission ZIP, "
                "or run python download_data.py then prepare_data.py to rebuild from hourly data."
            )
        print("Rebuilding daily data from local hourly readings...")
        build_daily(source, daily, chunksize=744, minimum_hours=18)
        record = json.loads(manifest_path(daily).read_text(encoding="utf-8"))
    required = {"date", "building_id", "daily_reading", "valid_hours", "coverage", "robust_z", "stable_baseline_shift"}
    table = pd.read_parquet(daily, columns=sorted(required))
    if len(table) != record.get("building_days") or table.empty:
        raise ValueError("Prepared data row count does not match its manifest.")
    if table.duplicated(["date", "building_id"]).any():
        raise ValueError("Prepared data contains duplicate building-days.")
    print(f"Prepared data ready: {len(table):,} building-days. No raw-data download required.")
    return record


if __name__ == "__main__":
    try:
        ensure_prepared(ROOT / "data/processed/electricity_daily.parquet", ROOT / "data/electricity.csv", ROOT / "data/metadata.csv")
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(f"Data check failed: {exc}")
