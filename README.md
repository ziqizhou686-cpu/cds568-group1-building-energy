# Building Energy Review

Python project code for the CDS568 group project. The dashboard helps a facilities manager screen building electricity readings and decide which building-days merit investigation.

## What is included

- `download_data.ps1`: retrieves the cleaned BDG2 electricity file and building metadata with Git LFS.
- `inspect_data.py`: checks file schema, timestamps, and sample building-ID overlap.
- `prepare_data.py`: streams the wide hourly CSV in chunks, creates daily readings, coverage, and weekday-adjusted outlier scores, and saves a compact Parquet file.
- `app.py`: interactive Streamlit dashboard with site/use/date filters, portfolio trends, building rankings, outlier review, building drill-down, and CSV exports.
- `generate_findings.py`: computes data-derived findings, comparison tables, a priority queue, and report-ready recommendations from the prepared table.
- `review_analysis.py`: shared area-comparison and consecutive-review-period definitions used by the dashboard and report generator.
- `export_context.py`: shared filter columns and descriptive browser-download filenames.
- `runtime_data.py`: validates portable prepared-data hashes and rebuilds from local hourly data when necessary.
- `dashboard_logic.py`: explains screening outcomes and distinguishes excluded or unscored dates from scored dates below threshold.
- `DATA_PROVENANCE.md`: records the official source, what is verified, and the transformations made by this project.
- `UNIT_VERIFICATION.md`: cites the official hourly-kWh definition and verifies the local electricity file against the repository's Git LFS SHA-256.

## Requirements

- Windows PowerShell. Git and Git LFS are needed only to acquire the original hourly data again.
- Python 3.10 or newer.

## Setup and run the submission package

Extract the ZIP and double-click `start_dashboard.bat`, or run:

```powershell
powershell -ExecutionPolicy Bypass -File .\start_dashboard.ps1
```

The submission includes `data/metadata.csv`, `data/processed/electricity_daily.parquet`, and its preparation manifest. The launcher uses these files first: it does not require Git, download hourly data, or redo preprocessing when the packaged data is valid. The first dependency installation needs internet; the ZIP does not bundle Python or dependency wheels. Later launches reuse the environment and prepared data.

To check setup without starting the server, add `-CheckOnly`. To use an existing environment, pass `-PythonExecutable "C:\path\to\python.exe"`; that environment must already contain the required dependencies.

## Rebuild from the original hourly data (optional)

Install Git for Windows and Git LFS, then open PowerShell in this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
git lfs install
.\download_data.ps1
python inspect_data.py
python prepare_data.py
python generate_findings.py
streamlit run app.py
```

The raw hourly CSV is omitted from the submission ZIP to keep it compact. Data and analysis outputs are excluded from Git by `.gitignore`, but the release ZIP explicitly includes the prepared runtime data and current analysis outputs. The app expects the maintained BDG2 wide format: timestamp in the first column and building IDs in the remaining columns. Metadata is expected to have building IDs in its first column. The inspection command checks this before preparation.

The BDG2 documentation reports 1,636 buildings across the full multi-energy collection. This project analyzes the electricity table only and then keeps the intersection with metadata; the expected matched count is therefore about 1,578 buildings. The dashboard reports both counts, and the headline building count can be smaller after date, site/use, and coverage filters are applied.

For a quicker smoke test on a small CSV, run `python prepare_data.py --input path\to\small.csv --output data\processed\smoke.parquet --minimum-hours 1`.

## Data source and citation

The [Building Data Genome Project 2 (BDG2)](https://github.com/buds-lab/building-data-genome-project-2) provides hourly meter readings for non-residential buildings over 2016 and 2017. This project uses the repository's cleaned electricity meter table and metadata. Review the repository license and dataset documentation before redistribution.

Miller, C., Kathirgamanathan, A., Picchetti, B., et al. (2020). The Building Data Genome Project 2, energy meter data from the ASHRAE Great Energy Predictor III competition. *Scientific Data*, 7, 368. https://doi.org/10.1038/s41597-020-00712-x

## Analysis definitions

- The official BDG2 paper defines each energy-meter row as the energy sum across that hour in **kWh**; its cleaned data uses the same units. Daily recorded electricity is the sum of available hourly kWh. BDG2 has already standardized site units, so this project applies no further unit conversion or missing-hour extrapolation. See [Data Records and Usage Notes](https://www.nature.com/articles/s41597-020-00712-x) and `UNIT_VERIFICATION.md`.
- Daily coverage is the valid reading count divided by 24. The prepared table preserves the sum whenever at least one valid hourly reading exists; the dashboard and report apply the selected minimum coverage to totals, rankings, and outlier events.
- The outlier score is a one-sided robust z-score against up to eight preceding same-weekday slots. At least four valid, coverage-eligible historical values are required; both the baseline median and MAD ignore missing or coverage-excluded values (`nanmedian`). It does not search farther back to fill eight valid values. If historical MAD is at most 5% of the absolute baseline, or the current value exceeds `baseline + 9 * abs(baseline)`, the standardized score is left blank. The latter rise is a separate `stable_baseline_shift` review cue (more than tenfold for a positive baseline); low variability alone does not flag a day. Scores use historical values only, including history before the selected display range.
- Floor area is available: at the default 75% coverage, all 1,571 eligible buildings have positive `sqm`; 228 have recorded `occupants` (including zero). Raw totals and means are not area-normalized. The optional **Mean per eligible day per m²** ranking and **Per m²** relationship view divide each building's daily measure by its positive finite `sqm`. Invalid areas are omitted from that comparison; no area or occupancy values are imputed.
- The area measure is **kWh/m² per eligible day**. It describes recorded electricity per floor area. Occupancy, weather, schedules, and meter coverage of the building remain unadjusted; use site/use filters to choose peers. This daily electricity measure is not a whole-building annual all-energy EUI or an efficiency rating.
- Consecutive flagged calendar days for one building form one **review period** within the selected range. Missing, excluded, and unflagged dates break periods; date filters may truncate boundaries. The queue reports flagged days, periods, and longest duration, ordered by longest period, flagged days, then highest score. These are screening patterns, not independent fault counts.
- A flagged value is a triage cue. It can result from weather, schedules, occupancy, meter issues, or operations and does not establish a fault or energy waste.

The CSV is designed for research and teaching. Preserve the verified unit definition, cleaning provenance, source URLs, access date, and preprocessing command in the report. Monetary savings require a validated savings baseline and tariffs; this project does not estimate them.

## How to use the dashboard

1. Start on **Portfolio**. Use the weekly trend for the overall pattern and Daily for specific peaks.
2. Open **Relationships** to compare typical building-day electricity by primary use, site, and month. Switch **Compare readings as** between **Recorded kWh** and **Per m²**. The use/site bars take the median of the selected building-level mean/median measure; monthly lines average eligible building-days. These are descriptive comparisons.
3. Use **Priority review queue** to choose a small number of buildings for manual investigation, then inspect them in **Building detail**.
4. Open **Definitions & audit** during the presentation to explain units, cleaning, missing values, and limitations.
5. Run `python generate_findings.py` after changing preprocessing or its `--minimum-coverage` / `--threshold` options. `analysis_results/` contains raw and area comparisons, `review_periods.csv`, `flagged_building_days.csv`, the queue, reproducibility settings in `analysis_config.json`, and findings with concrete date-based cases. The generator covers the full daily table; browser filters apply only to dashboard views and their downloads. Every generated CSV includes `electricity_unit=kWh`; area-comparison tables also include `area_normalized_unit=kWh/m² per eligible day`. Existing numeric column names such as `daily_reading` and `recorded_units` are retained for compatibility and now have this explicit unit contract.

The electricity unit was verified on **2026-11-11** from the official paper and the exact local file was matched to the repository's Git LFS SHA-256. `data/unit_verification.json` records this evidence. The original download date remains unknown: it cannot be verified from local file timestamps. `data/download_record.json` preserves that uncertainty separately from the verified unit. Future runs of `download_data.ps1` automatically record the successful retrieval/copy time and hashes (Git LFS may reuse a cached file).

Run the numerical regression checks with `python -m unittest discover -v`. See `SUBMISSION_NOTES_中文.md` for the revised reporting wording and evidence to select for the course report.

If `prepare_data.py` or its rules change, rerun it to replace `data/processed/electricity_daily.parquet` before starting Streamlit. The dashboard reads that Parquet file and recalculates coverage-adjusted scores when the selected coverage changes.

`prepare_data.py` writes `electricity_daily.manifest.json` beside the daily table, recording the preparation script hash, source and Parquet SHA-256, scoring version, and default minimum hours. It uses no machine-specific paths or modification times. The launcher verifies it through `runtime_data.py`. If local hourly data is available and its hash or the preparation rules change, the table is rebuilt once. Without hourly data, changed/missing prepared files or rules produce a restore/rebuild instruction. The legacy `.electricity_daily.prepare.stamp` is no longer used.

## Exports and current default results

Every browser CSV saves `filter_sites`, `filter_primary_uses`, `filter_date_start/end`, `filter_minimum_coverage`, `filter_minimum_hours`, `filter_robust_z_threshold`, export time (+08:00), and scoring version alongside its existing data columns and units. Selected lists are JSON; empty selections are explicitly `All sites` / `All uses`. Rankings save `ranking_measure`; relationship exports save `comparison_basis` and `comparison_measure`. History is calculated before display-date filtering. Empty CSVs retain the headers; their filename carries the scope.

Browser filenames include site/use scope, date range, coverage, and threshold, for example `building_ranking_site-Bear_all-uses_20160101-20171231_cov75_z3p5_....csv`. Multiple selections use a compact count/hash token; the complete selection is retained inside the CSV. Static `generate_findings.py` outputs keep canonical names for reproducibility and explicitly save their full-table scope in the same columns and `analysis_config.json`.

At default settings (all sites/uses, 2016–2017, coverage 75%, threshold 3.5), the corrected result is **24,031 flagged building-days, 12,279 review periods, 1,150 buildings with candidates**. Of these days, 20,578 meet the robust-score rule and 3,453 are separate stable-baseline cues. The MAD fix recovers 2,542 flags; daily readings, coverage, total recorded kWh, and area rankings are unchanged. Re-export older downloads and update report screenshots/counts.

The included BDG2 metadata and daily-data adaptation retain the source attribution and ShareAlike terms in `data/LICENSE_BDG2.txt`. The daily aggregation and historical-score transformations are documented in `DATA_PROVENANCE.md`.

## Faster scoring and linked review

The dashboard reuses prepared default scores only after checking the daily-file hash, preparation-script hash, scoring version, and minimum hours against the manifest. Unmatched settings use batched NumPy historical windows, preserving exactly eight preceding same-weekday slots, four valid observations, and all existing safeguards. The daily table now includes `history_count`; this counts valid, coverage-eligible prior observations and is not a count of previous flags. Score results and the default 24,031 flags are unchanged. Up to three coverage results are cached to limit memory use.

Select a row in **Priority review queue** to switch to **Building detail**, select that building, and focus its longest review period. Select a row in the period table to focus that exact period. **Focus review period** highlights the interval with up to 14 days of context on each side, bounded by the portfolio date filter. Detail metrics describe that visible range. Choose **All selected dates** to restore the full building range; changing the building also clears period focus. Portfolio filters and CSV exports retain their selected scope. These linked tabs require Streamlit 1.65 or newer; the launcher installs the updated requirement.

The ranking chart uses a fixed category order based on the selected numeric measure, with the largest bar at the top, while retaining use-based colors. Full building IDs define the axis categories so shortened display labels cannot merge distinct buildings.

**Screening coverage & unscored days** reports missing readings, insufficient coverage, insufficient history, low-variability baselines, scores below threshold, and the two review-cue types. It opens when no candidates exist. Building details also show each date's status and valid-history count. A zero-flag result is not a confirmation of normal operation, especially when history is unavailable. Low-variability baselines remain unscored except for the separate large-increase review cue.

## Calendar-aware trends

Building-detail lines retain every calendar date in the visible range. Missing readings and coverage-excluded dates have no plotted value and break the line; recorded values in tables and exports remain intact. Eligible zero readings are retained. A focused review period uses the same rule within its context range.

Portfolio daily trends and building-detail lines show small teal circles at each eligible recorded point. A single selected day or an isolated valid reading remains visible even when no line segment can be drawn. Missing values have no marker and still break the line; the larger red and orange review markers retain their existing meaning.

Portfolio weeks run Monday–Sunday. Orange diamonds identify weeks containing fewer than seven selected calendar days, including either filter boundary. Hover shows the actual clipped dates, selected calendar days, and days with at least one eligible building reading. A full selected week with missing readings still has seven calendar days; its recorded-day count is separate. Missing daily or weekly totals remain blank. Partial-week totals cover different durations and should be compared with care; contributing buildings can also vary. These chart changes do not alter scoring, totals, review periods, or CSV exports.

