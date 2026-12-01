# BDG2 electricity unit verification

Verified on **2026-11-11**. Electricity in this project's BDG2 cleaned input is **kWh per recorded hour**. Daily recorded energy is the sum of available hourly kWh. The existing numeric values require no additional conversion.

## Official definition and cleaned-data scope

Miller, C., Kathirgamanathan, A., Picchetti, B., et al. (2020). *The Building Data Genome Project 2, energy meter data from the ASHRAE Great Energy Predictor III competition*. Scientific Data, 7, 368. [Official article](https://www.nature.com/articles/s41597-020-00712-x), DOI: [10.1038/s41597-020-00712-x](https://doi.org/10.1038/s41597-020-00712-x).

- **Data Records - Raw meter data** defines the energy-meter unit as `kWh_sum` and explicitly states: **"Each row represents one hour, and the reading is the energy or water sum across that hour."** The `sum` notation describes the interval total; it is not a different physical unit from kWh.
- **Data Records - Cleaned meter data** states that `/data/meters/cleaned/` has similar content and structure to the raw folder, with additional cleaning. Thus the cleaned electricity table retains hourly kWh.
- **Data cleaning and normalization**, Table 4 and Table 5, describes standardizing the sites' original units before assembling BDG2. [Table 5: unit conversion process](https://www.nature.com/articles/s41597-020-00712-x/tables/6).
- **Usage Notes - Relation with GEPIII competition** explains that earlier unit-conversion errors in the competition data were fixed in BDG2 **raw and cleaned**, while the Kaggle version retained those errors. This project uses the cleaned BDG2 file, so competition-specific corrections must not be applied again.
- The [official cleaned-data notebook at the checked source revision](https://github.com/buds-lab/building-data-genome-project-2/blob/9b97ccbe90096aff42ed4fd6493bf7ae692d7118/notebooks/10_Cleaned-dataset.ipynb) reads the standardized raw electricity CSV and writes the cleaned electricity CSV after missing/outlier processing; it does not introduce another unit scale.

## Match to the actual local input

The original project names its local copy `data/electricity.csv`. The repository source is `data/meters/cleaned/electricity_cleaned.csv` at commit `9b97ccbe90096aff42ed4fd6493bf7ae692d7118`.

The Git LFS pointer, retrieved from [the official GitHub Git blob API](https://api.github.com/repos/buds-lab/building-data-genome-project-2/git/blobs/17f4f18c4e57c55313194d83398bd7775ca3531b), records:

```text
oid sha256:b6ffc9b4dfcefe5c753594730a08ae822b0d50fec6815abb8f185591e6c630a3
size 174977911
```

The local file's SHA-256 and byte count match both values exactly. The pointer's Git blob SHA-1 is `17f4f18c4e57c55313194d83398bd7775ca3531b`. `data/unit_verification.json` preserves the source, unit meaning, hash match, and verification date.

## Metric definitions and export compatibility

| Metric or existing numeric column | Unit and meaning |
|---|---|
| Hourly source value | kWh during that recorded hour |
| `daily_reading` | Sum of available hourly kWh for one building and date |
| `recorded_reading`, `recorded_units`, `total_recorded_units` | Sum of daily recorded kWh within the eligible selected scope |
| `mean_daily_reading`, `mean_daily_units` | Mean kWh per eligible day |
| `median_daily_reading`, `typical_daily_units` | Median kWh per eligible day |
| Daily measures ending in `per_sqm` | Daily kWh measure divided by positive floor area; kWh/m² per eligible day |
| `highest_flagged_units` | Maximum recorded daily kWh in the flagged days/period |
| `robust_z`, `highest_score` | Dimensionless robust score |
| `coverage`, `minimum_coverage` | Fraction of 24 expected hourly records |

Numeric column names are retained for compatibility. CSV exports explicitly include `electricity_unit=kWh`; area-comparison tables also include `area_normalized_unit=kWh/m² per eligible day`. `analysis_results/analysis_config.json` includes the unit source and verification status.

Missing hourly observations are not imputed or extrapolated. A day with 18 of 24 valid hours contains recorded energy for those 18 hours, even when it meets the default coverage threshold. Area adjustment does not control weather, occupancy, schedules, or the physical coverage of a meter; it is not a whole-building annual all-energy EUI or a causal efficiency estimate. Savings in money require tariffs and a validated savings baseline and are not calculated.

## 可用于报告的中文表述

本研究采用 Building Data Genome Project 2 的清洗电力数据。根据 Miller 等（2020）在 Data Records 中的定义，能源记录的单位为 kWh，每行代表该小时的能量总和，清洗数据沿用相同格式。BDG2 已完成来源站点的单位标准化，并在 raw 与 cleaned 数据中修正早期竞赛版本的单位换算问题。本项目将有效小时 kWh 按日求和，并通过小时覆盖率筛选有效建筑日；面积指标为有效日平均用电量除以建筑面积，单位为 kWh/m² per eligible day。缺失小时不补值、不外推至完整 24 小时。

单位核实日期与原始下载日期是两个独立记录。本次单位核实已完成；原始下载日期没有可靠日志，继续保留未知状态。
