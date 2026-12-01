# Data provenance and processing record

This file separates the official dataset material from the transformations made by this project. Keep it with the code when you submit the dashboard.

## Official source

- Dataset repository: <https://github.com/buds-lab/building-data-genome-project-2>
- Dataset description and citation: <https://github.com/buds-lab/building-data-genome-project-2#the-building-data-genome-2-bdg2-data-set>
- Scientific Data article: Miller, C., Kathirgamanathan, A., Picchetti, B., et al. (2020). *The Building Data Genome Project 2, energy meter data from the ASHRAE Great Energy Predictor III competition*. Scientific Data, 7, 368. <https://doi.org/10.1038/s41597-020-00712-x>
- Repository license: <https://github.com/buds-lab/building-data-genome-project-2/blob/master/LICENSE>

The download script selects `data/meters/cleaned/electricity_cleaned.csv` and `data/metadata/metadata.csv`. Record the date on which your group downloaded them in the final report.

### Local acquisition audit (2026-11-11)

- Checked-out source revision: `9b97ccbe90096aff42ed4fd6493bf7ae692d7118`.
- The original successful download date was not logged and remains **unverified**. Local source file timestamps are around 2026-11-07, but these may reflect copying or modification and must not be presented as a confirmed download date. The team should supply the actual date from its own records if available.
- `data/download_record.json` stores the checked revision, SHA-256 hashes, observed timestamps, and an explicit null original download date. The audit date is not the download date.
- Future successful runs of `download_data.ps1` automatically record a timestamp, revision, and hashes. That timestamp describes the script's successful retrieval/copy operation and may use a Git LFS cache; it does not establish a first-ever download date.

## Building-count scope

The published BDG2 total of 1,636 refers to the full collection across available energy types. This project intentionally uses the cleaned electricity table, intersects its building IDs with metadata, and normally obtains 1,578 matched electricity buildings. The dashboard's current building count may be lower because it is calculated after the selected date range, site/use filters, and minimum daily coverage rule.

## What the official data documentation says

BDG2 describes hourly meter data covering 2016 and 2017, together with building metadata. The repository distinguishes raw and cleaned meter folders and provides notebooks for constructing combined meter tables. The cleaned electricity CSV is therefore treated as the official cleaned input for this project.

**Electricity unit verified on 2026-11-11: kWh per recorded hourly interval.** The official paper's **Data Records - Raw meter data** defines energy-meter units as `kWh_sum` and states: "Each row represents one hour, and the reading is the energy or water sum across that hour." **Cleaned meter data** describes the cleaned folder as using the same structure with further cleaning. Its **Usage Notes - Relation with GEPIII competition** states that earlier competition unit-conversion mistakes were corrected in BDG2 `raw` and `cleaned` data. See [the official paper](https://www.nature.com/articles/s41597-020-00712-x).

The local `data/electricity.csv` has SHA-256 `b6ffc9b4dfcefe5c753594730a08ae822b0d50fec6815abb8f185591e6c630a3` and size 174,977,911 bytes, exactly matching the Git LFS pointer for `data/meters/cleaned/electricity_cleaned.csv` at source revision `9b97ccbe90096aff42ed4fd6493bf7ae692d7118`. The Git blob for the pointer is `17f4f18c4e57c55313194d83398bd7775ca3531b`. This ties the unit definition to the actual file used, rather than relying on its filename alone. Evidence and source links are preserved in `UNIT_VERIFICATION.md` and `data/unit_verification.json`.

Daily energy is the sum of available hourly kWh. No additional conversion, cumulative-meter differencing, or power integration is required for this BDG2 input. The area-adjusted daily measure uses **kWh/m² per eligible day**. Incomplete days represent the recorded hours only; no extrapolation to 24 hours is applied. Confirmed energy units do not supply tariffs or a counterfactual savings baseline, so no monetary savings are estimated.

## Transformations made by this project

1. Parse the first CSV column as timestamps; unparseable timestamps are discarded.
2. Coerce meter cells to numeric; non-numeric cells become missing.
3. Aggregate valid hourly values by building and calendar day.
4. Count valid hourly observations and compute `coverage = valid_hours / 24`.
5. Keep the daily row and its sum whenever at least one valid hourly reading exists; coverage filtering is applied by each consumer.
6. Compute a one-sided same-weekday robust score from up to eight prior same-weekday slots, requiring at least four valid observations meeting the selected coverage rule. Both the baseline and MAD use missing-aware medians (`nanmedian`); missing or coverage-excluded history is omitted, without imputation or extending the window. Leave the score unavailable when historical MAD is at most 5% of the absolute baseline or the current value exceeds `baseline + 9 * abs(baseline)`. Only the latter increase creates a separate review cue (more than tenfold for a positive baseline); low variability alone does not flag a day.
7. Save the long daily table as `data/processed/electricity_daily.parquet` and its portable SHA-256 manifest as `electricity_daily.manifest.json`. The submission includes both and the source metadata; the raw hourly CSV can be retrieved separately.
8. In the dashboard/report generator, intersect building IDs with metadata and apply the selected hourly-coverage threshold (default 18/24 hours). Recalculate historical scores with that coverage rule before applying the robust-score threshold (default 3.5) or stable-baseline cue.
9. Group consecutive flagged calendar days per building into review periods. Missing, low-coverage, or unflagged dates split periods. Report flagged days, period count, start/end dates, and longest duration separately. A selected date range can truncate a period. Neither days nor periods establish independent faults.
10. For the optional area comparison, divide each building's mean/median eligible-day kWh by its positive finite `sqm` value. Missing, non-finite, zero, or negative areas are excluded from area comparisons. The unit is kWh/m² per eligible day. No occupancy normalization is applied.

## Missing values

Missing hourly values are not imputed. They remain missing in the daily aggregation, and coverage is shown to prevent a short day from being interpreted as low consumption. Zero readings are retained as recorded values.

The dashboard performance update batches historical windows using NumPy. It does not change the historical span, minimum valid count, median/MAD definition, or review safeguards. `history_count` in the prepared table records the valid historical count at its prepared coverage setting; the dashboard and report generator recalculate it with scores whenever coverage changes. It distinguishes unavailable history from eligible dates with an actual score below threshold. The dashboard only reuses prepared scores when hashes, scoring version and minimum hours match the preparation manifest.

The missing-aware MAD correction was verified by rebuilding from the original hourly file on 2026-11-11. Under the default settings it recovers 2,542 flags (21,489 to 24,031), removes none, and gives 12,279 review periods across 1,150 candidate buildings. Daily sums and valid-hour coverage are unchanged. Rebuilt manifests describe preparation time, not the unknown original download date. Source attribution and the repository's supplied license are retained in `data/LICENSE_BDG2.txt`; the daily table is an adaptation through the transformations listed above.

## Metadata availability and extra data

At the default settings, 1,571 electricity buildings have eligible readings. All 1,571 have positive finite floor area in the BDG2 `sqm` field, while 228 have non-missing recorded `occupants` values (including zeros). The system recomputes these counts for the current eligible scope. It would be inaccurate to say the dataset has no floor-area information.

Floor area, occupancy, site, and primary-use fields come from the supplied BDG2 metadata. Area is now used by optional comparison views and exported building summaries. Occupancy remains a sparsely available descriptive field and is not filled or used as a denominator. No external weather or pricing data is added. Electricity is standardized to kWh by BDG2. Area comparison controls only for recorded floor area; weather, schedules, occupancy, and meter coverage of the building remain unadjusted. The system supports screening and descriptive comparisons, not causal attribution or verified efficiency benchmarking.
