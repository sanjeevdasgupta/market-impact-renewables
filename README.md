# Market impact of renewables: a European extension

This repository extends the study *Do we actually understand the impact
of renewables on electricity prices? A causal inference approach*
(Cacciarelli, Pinson, Panagiotopoulos, Dixon and Blaxland, iEnergy 4,
2025, doi:10.23919/IEN.2025.0027; preprint on
[arXiv](https://www.arxiv.org/abs/2501.10423)) from the UK to
seven European bidding zones: Germany-Luxembourg (DE_LU), France (FR),
Denmark West (DK_1), Poland (PL), Spain (ES), Finland (FI) and Great
Britain (GB), for 2020 to 2025.

The method is the paper's local partially linear double machine learning
(DML): the effect of the day-ahead wind or solar forecast on the
day-ahead price is estimated in sliding windows of hours sorted by
forecasted penetration, with LightGBM nuisance models and bootstrap
draws in each window.

## Model versions

The extension estimates five versions that change one thing at a time,
all on the same hours of each zone (`MODEL=v1` to `v5`):

| Version | Change |
|---|---|
| v1 | the paper's model (different controls in the two nuisance models) |
| v2 | the same controls in both nuisance models |
| v3 | + the zone's own technologies (nuclear, batteries, coal, hydro reservoirs) |
| v4 | + neighbours' residual load |
| v5 | + public holidays and ramps (final model) |

GB runs v1 to v5; the other zones run v3 to v5. Bootstrap draws are
paired across versions, so the change at each step has its own
interval.

## Repository structure

```
├── analysis_settings.py      settings for the analysis (zone, version, paths)
├── zone_settings.py          reads config/zones.yaml
├── config/zones.yaml         one entry per zone: sources, controls, neighbours
├── data/
│   ├── market_impact_renewables.csv   the paper's UK data
│   ├── data_description.txt           description of the paper's data
│   ├── processed/{zone}.csv           hourly dataset per zone (built by data_pipeline)
│   └── external/SOURCES.md            where every external source comes from
├── data_pipeline/            downloads raw data and builds data/processed/
├── double_machine_learning/  DML estimates, normalisation and figures
├── nonlinear_regression_models/   the paper's LWPR figures (UK)
├── notebooks/workbook.ipynb  exploratory analysis of the paper's data
├── outputs/                  final figures (see below)
├── iEnergy.pdf               the original paper
└── mean_vs_cate_*.png        the original paper's figures
```

Raw data (`data/raw/`), external source files (`data/external/`) and
results files in `outputs/` are kept locally and not committed.

## Setup

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.13:

```bash
uv sync
```

Downloading ENTSO-E data needs an API key in a `.env` file in the repo
root: `ENTSOE_API_KEY=...`.

## Running the analysis

All commands run from the repo root.

### UK replication (the paper's data)

```bash
uv run python -m double_machine_learning.dml_overall_wind
uv run python -m double_machine_learning.dml_overall_solar
uv run python -m double_machine_learning.dml_vs_mean_plot_wind
uv run python -m double_machine_learning.dml_vs_mean_plot_solar
uv run python -m nonlinear_regression_models.lwpr_mean_wind
uv run python -m nonlinear_regression_models.lwpr_mean_solar
uv run python -m nonlinear_regression_models.lwpr_quantile_wind   # needs an Apple GPU (MPS)
uv run python -m nonlinear_regression_models.lwpr_quantile_solar  # needs an Apple GPU (MPS)
```

### European zones

For each zone and version: the wind and solar estimates, then the
normalisation (effects per 1% of the zone's average load).

```bash
for m in v1 v2; do
  for s in dml_overall_wind dml_overall_solar normalize_results; do
    ZONE=GB MODEL=$m uv run python -m double_machine_learning.$s
  done
done
for m in v3 v4 v5; do
  for z in DE_LU FR DK_1 PL ES FI GB; do
    for s in dml_overall_wind dml_overall_solar normalize_results; do
      ZONE=$z MODEL=$m uv run python -m double_machine_learning.$s
    done
  done
done
uv run python -m double_machine_learning.plot_versions
```

`N_ITER=5` in front of a command gives a quick test run (the default is
100 bootstrap draws per window).

### Rebuilding the datasets

The processed datasets are committed, so this is only needed to rebuild
them. The external source files listed in `data/external/SOURCES.md`
must be downloaded by hand first. Then:

```bash
uv run python -m data_pipeline.download_entsoe --zone DE_LU   # each zone
uv run python -m data_pipeline.download_extras
uv run python -m data_pipeline.download_neighbours
uv run python -m data_pipeline.download_energinet             # DK_1 capacity
uv run python -m data_pipeline.download_elexon_dgws           # GB forecasts
uv run python -m data_pipeline.merge_gb_wind_solar
uv run python -m data_pipeline.download_elexon_remit          # GB nuclear
uv run python -m data_pipeline.extract_neso_embedded          # GB load
uv run python -m data_pipeline.build_dataset --zone DE_LU     # each zone
```

## Outputs

- `outputs/UK/`: the replication of the paper's UK figures
  (`mean_vs_cate_*`, `LWPR_*`, `quantile_*`).
- `outputs/{zone}/versions_2020-2025_w5000.png`: per zone, the curves
  of each step (version before and after, with 80% bands) and the
  average effect by version. GB has two parts: v1 to v3 and v3 to v5.
- `outputs/comparison/2020-2025_w5000_versions/dumbbell_*.png`: the
  average effect in v3 and v5 for all zones (solar also without
  Finland).

## File names from the original repository

The original scripts were renamed to lowercase module names (PEP 8):
`DML_overall_*` to `dml_overall_*`, `DML_utils_*` to `dml_utils_*` and
`LWPR_*` to `lwpr_*`.

## Code style

PEP 8, with code lines up to 99 characters and comments and docstrings
up to 72, formatted with black and isort (settings in
`pyproject.toml`).

## Original paper and code

Davide Cacciarelli, Pierre Pinson, Filip Panagiotopoulos, David Dixon
and Lizzie Blaxland. The original code and the UK data come from their
repository; the extension builds on it.
