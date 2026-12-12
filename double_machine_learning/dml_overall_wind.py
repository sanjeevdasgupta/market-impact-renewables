"""Sliding window DML estimate of the effect of wind on prices.

The effect on day-ahead prices, per window of wind penetration.

Run from the repo root:

    uv run python -m double_machine_learning.dml_overall_wind
        -> UK replication (paper data)
    ZONE=DE_LU MODEL=v5 uv run python -m double_machine_learning.dml_overall_wind
        -> Germany-Luxembourg, final model
    ZONE=DE_LU N_ITER=5 uv run python -m double_machine_learning.dml_overall_wind
        -> quick test
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from tqdm import tqdm

from analysis_settings import filter_period, get_analysis_settings, smooth
from data_pipeline import schema
from double_machine_learning.dml_utils_wind import fit_residualized_model, residualize_data

# Settings for the chosen zone.
S = get_analysis_settings()
c = S["cols"]
PENETRATION = c[schema.WIND_PENETRATION]
CURRENCY = S["currency"]
S["output_dir"].mkdir(parents=True, exist_ok=True)
results_path = S["output_dir"] / f"results_wind{S['file_suffix']}.csv"
print(
    f"Zone {S['zone']}: window {S['window_size']} / step "
    f"{S['step_size']}, {S['n_iterations']} bootstraps per window "
    f"-> {results_path}"
)

# Load the data.
df = pd.read_csv(S["data_path"])
df[S["index_col"]] = pd.to_datetime(df[S["index_col"]])
df.set_index(S["index_col"], inplace=True)
df = filter_period(df, S)
print(f"Period {S['period_start']} to {S['period_end']}: {len(df)} hours")

# Scale the relevant columns (MW -> GW).
df[c[schema.LOAD_FORECAST]] = df[c[schema.LOAD_FORECAST]] / 1000
df[c[schema.WIND_FORECAST]] = df[c[schema.WIND_FORECAST]] / 1000
df[c[schema.SOLAR_FORECAST]] = df[c[schema.SOLAR_FORECAST]] / 1000

# Sort the DataFrame by wind penetration.
df = df.sort_values(by=PENETRATION)

# Parameters for the sliding window.
window_size = S["window_size"]
step_size = S["step_size"]
n_iterations = S["n_iterations"]  # number of bootstraps

# CATE and the corresponding penetration level for each window.
results = []

# Total number of windows.
total_windows = (len(df) - window_size) // step_size + 1


def bootstrap_window(window_data, start):
    """Return the CATE of each bootstrap draw for one window.

    Paired seeds: the draws depend only on the seed and the window's
    start, so every model version resamples the same rows. Windows run
    in parallel across CPU cores.
    """
    rng = np.random.RandomState([S["seed"], start])
    cates = []
    for _ in range(n_iterations):
        random_subset = window_data.sample(
            n=min(len(window_data), window_size), replace=True, random_state=rng
        )
        df_residualized = residualize_data(
            random_subset, cols=c, extra=S["extra_controls"], same_controls=S["same_controls"]
        )
        res = fit_residualized_model(df_residualized)
        cates.append(res[0])  # the first (and only) coefficient
    return cates


# Sliding window analysis.
starts = range(0, len(df) - window_size + 1, step_size)
window_cates = Parallel(n_jobs=-1, return_as="generator")(
    delayed(bootstrap_window)(df.iloc[start : start + window_size], start) for start in starts
)

for start, cates in tqdm(zip(starts, window_cates), total=total_windows, desc="Windows"):
    # Mean wind penetration of the current window.
    mean_wind_penetration = df.iloc[start : start + window_size][PENETRATION].mean()

    # Store the mean wind penetration and the CATE of each draw.
    for cate in cates:
        results.append(
            {
                "mean_wind_penetration": mean_wind_penetration,
                "cate": cate,
            }
        )

# Save the raw results.
results_df = pd.DataFrame(results)
results_df.to_csv(results_path, index=False)
results_dataset = pd.read_csv(results_path)

# Mean and 10th/90th percentiles of the CATE per window.
grouped = results_dataset.groupby("mean_wind_penetration")["cate"]
mean_cate_df = grouped.agg(["mean"]).reset_index()
mean_cate_df["lower_ci"] = grouped.quantile(0.1).values
mean_cate_df["upper_ci"] = grouped.quantile(0.9).values

# Gaussian smoothing for the plot (see analysis_settings).
sigma_smoothing = S["plot_smoothing_sigma"]
if sigma_smoothing is None:  # the original rule, kept for the UK
    sigma_smoothing = np.var(mean_cate_df["mean"])
print(f"Smoothing sigma: {sigma_smoothing:.2f} windows")
for col in ["mean", "lower_ci", "upper_ci"]:
    mean_cate_df[f"smoothed_{col}"] = smooth(mean_cate_df[col], sigma_smoothing)

# Plot the mean CATE against mean wind penetration with the 80% CI.
plt.figure(figsize=(6, 6), dpi=300)
plt.plot(
    mean_cate_df["smoothed_mean"],
    mean_cate_df["mean_wind_penetration"],
    marker="",
    linestyle="-",
    color="b",
    label="Mean",
    lw=3,
)
plt.fill_betweenx(
    mean_cate_df["mean_wind_penetration"],
    mean_cate_df["smoothed_lower_ci"],
    mean_cate_df["smoothed_upper_ci"],
    color="c",
    alpha=0.3,
    label="80% CI",
)
plt.ylabel("Forecasted wind penetration (%)", fontsize=16)
plt.xlabel(f"CATE ({CURRENCY}/MWh)", fontsize=16)
plt.axvline(0, color="gray", linestyle="-", lw=0.8)
plt.grid(axis="x", linestyle="-", alpha=0.3)
plt.xticks(fontsize=14)
plt.yticks(fontsize=14)
plt.legend(fontsize=14)
plt.tight_layout()
if S["zone"] == "UK":
    # Fixed range from the original UK figure; zones use their data.
    plt.xlim(-9, 0)
plt.savefig(S["output_dir"] / "cate_wind.png", dpi=300)
plt.show()

plt.figure(figsize=(6, 6), dpi=300)
plt.scatter(
    results_df["cate"],
    results_df["mean_wind_penetration"],
    alpha=0.2,
    color="c",
    label="Individual CATE estimates",
)
plt.axvline(0, color="k", linestyle="-", lw=1, alpha=0.5)
plt.xlabel(f"CATE ({CURRENCY}/MWh)", fontsize=16)
plt.ylabel("Forecasted wind penetration (%)", fontsize=16)
plt.grid(axis="x", linestyle="-", alpha=0.3)
plt.xticks(fontsize=14)
plt.yticks(fontsize=14)
plt.legend(fontsize=14)
plt.tight_layout()
plt.savefig(S["output_dir"] / "cate_wind_individual.png", dpi=300)
plt.show()
