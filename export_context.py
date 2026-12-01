"""Reproducible scope columns and portable names for dashboard/report CSVs."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone

import pandas as pd

from prepare_data import SCORING_VERSION
from review_analysis import UNIT_STATUS, with_export_units


def build_export_context(*, sites, uses, start_date, end_date, minimum_coverage, threshold):
    return {
        "exported_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "filter_sites": json.dumps(sorted(sites), ensure_ascii=False) if sites else "All sites",
        "filter_primary_uses": json.dumps(sorted(uses), ensure_ascii=False) if uses else "All uses",
        "filter_date_start": pd.Timestamp(start_date).date().isoformat(),
        "filter_date_end": pd.Timestamp(end_date).date().isoformat(),
        "filter_minimum_coverage": float(minimum_coverage),
        "filter_minimum_hours": math.ceil(24 * minimum_coverage),
        "filter_robust_z_threshold": float(threshold),
        "scoring_version": SCORING_VERSION,
        "electricity_unit_status": UNIT_STATUS,
        "score_history_scope": "Prior full-table history; site/use/date filters applied after scoring",
    }


def with_export_context(table, context, **measures):
    """Repeat scope on every data row; an empty table retains all column headers."""
    return with_export_units(table).assign(**context, **measures)


def _token(value, limit=28):
    raw = str(value)
    safe = re.sub(r"[^A-Za-z0-9-]+", "-", raw).strip("-") or "selection"
    if safe != raw or len(safe) > limit:
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
        safe = safe[:limit - 9].rstrip("-") + "-" + digest
    return safe


def _selection_token(value, kind):
    if value == f"All {kind}s":
        return f"all-{kind}s"
    selected = json.loads(value)
    if len(selected) == 1:
        return f"{kind}-{_token(selected[0], 22)}"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]
    return f"{kind}s{len(selected)}-{digest}"


def export_filename(name, context, measure=None):
    coverage = f"{context['filter_minimum_coverage'] * 100:g}".replace(".", "p")
    threshold = f"{context['filter_robust_z_threshold']:g}".replace(".", "p")
    parts = [name, _selection_token(context["filter_sites"], "site"),
             _selection_token(context["filter_primary_uses"], "use"),
             context["filter_date_start"].replace("-", "") + "-" + context["filter_date_end"].replace("-", ""),
             f"cov{coverage}", f"z{threshold}"]
    if measure:
        parts.append(_token(measure))
    return "_".join(parts) + ".csv"
