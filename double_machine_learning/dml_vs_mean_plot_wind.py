"""Causal effect (CATE) of wind next to the observed average price.

The paper's main figure, by wind penetration. Needs the results from
dml_overall_wind for the same zone and model version.

Run from the repo root:

    uv run python -m double_machine_learning.dml_vs_mean_plot_wind
        -> UK replication (paper data)
    ZONE=DE_LU MODEL=v5 uv run python -m double_machine_learning.dml_vs_mean_plot_wind
        -> Germany-Luxembourg, final model
"""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import bootstrap

from analysis_settings import filter_period, get_analysis_settings, smooth
from data_pipeline import schema

# Settings for the chosen zone.
S = get_analysis_settings()
c = S["cols"]
PENETRATION = c[schema.WIND_PENETRATION]
PRICE = c[schema.PRICE]
CURRENCY = S["currency"]

# Load the dataset.
df = pd.read_csv(S["data_path"])
df[S["index_col"]] = pd.to_datetime(df[S["index_col"]])
df.set_index(S["index_col"], inplace=True)
df = filter_period(df, S)
print(f"Period {S['period_start']} to {S['period_end']}: {len(df)} hours")

# Keep the necessary columns.
df = df[[PENETRATION, PRICE]]

# Sort the dataset by penetration for the sliding window.
df = df.sort_values(PENETRATION)

# Window size and step size.
window_size = S["window_size"]
step_size = S["step_size"]

# Results per window.
mean_penetrations = []
mean_prices = []
ci_lower = []
ci_upper = []


def apply_bootstrap(data, n_resamples=1000):
    """Return the 80% bootstrap interval and the mean of data."""
    res = bootstrap(
        (data,), np.mean, n_resamples=n_resamples, method="basic", confidence_level=0.80
    )
    return (res.confidence_interval.low, res.confidence_interval.high, np.mean(data))


# Slide over the dataset with the specified window and step.
for i in range(0, len(df) - window_size + 1, step_size):
    window = df.iloc[i : i + window_size]

    # Data for the bootstrap.
    penetration_data = window[PENETRATION].values
    price_data = window[PRICE].values

    # Bootstrap for wind penetration and price.
    penetration_ci_low, penetration_ci_high, penetration_mean = apply_bootstrap(penetration_data)
    price_ci_low, price_ci_high, price_mean = apply_bootstrap(price_data)

    # Store the results.
    mean_penetrations.append(penetration_mean)
    mean_prices.append(price_mean)
    ci_lower.append(price_ci_low)
    ci_upper.append(price_ci_high)

# Load the wind results.
results_dataset_wind = pd.read_csv(S["output_dir"] / f"results_wind{S['file_suffix']}.csv")

# Mean and 10th/90th percentiles of the CATE per window.
grouped = results_dataset_wind.groupby("mean_wind_penetration")["cate"]
mean_cate_df_wind = grouped.agg(["mean"]).reset_index()
mean_cate_df_wind["lower_ci"] = grouped.quantile(0.1).values
mean_cate_df_wind["upper_ci"] = grouped.quantile(0.9).values

# Gaussian smoothing for the plot (see analysis_settings).
sigma_smoothing = S["plot_smoothing_sigma"]
if sigma_smoothing is None:  # the original rule, kept for the UK
    sigma_smoothing = 1.5 * np.std(mean_cate_df_wind["mean"])
print(f"Smoothing sigma: {sigma_smoothing:.2f} windows")
for col in ["mean", "lower_ci", "upper_ci"]:
    mean_cate_df_wind[f"smoothed_{col}"] = smooth(mean_cate_df_wind[col], sigma_smoothing)

# Helvetica font throughout.
plt.rcParams.update(
    {
        "font.family": "Helvetica",
        "xtick.labelsize": 16,
        "ytick.labelsize": 16,
        "legend.fontsize": 16,
        "axes.labelsize": 16,
    }
)

# Plot with a shared y-axis for penetration.
fig, ax1 = plt.subplots(figsize=(6, 6), dpi=300)
ax1.plot(
    mean_cate_df_wind["smoothed_mean"],
    mean_cate_df_wind["mean_wind_penetration"],
    color="b",
    label="Causal estimate",
    lw=4,
)
ax1.fill_betweenx(
    mean_cate_df_wind["mean_wind_penetration"],
    mean_cate_df_wind["smoothed_lower_ci"],
    mean_cate_df_wind["smoothed_upper_ci"],
    color="c",
    alpha=0.3,
)
ax1.set_xlabel(f"CATE [{CURRENCY}/MWh]", color="b", fontsize=16, labelpad=10)
ax1.set_ylabel("Forecasted penetration [%]", fontsize=16, labelpad=10)
ax1.tick_params(axis="x", labelcolor="b", labelsize=14)
ax1.grid(axis="y", linestyle="--", alpha=0.4)
ax2 = ax1.twiny()  # a secondary x-axis sharing the same y-axis
ax2.plot(
    mean_prices, mean_penetrations, color="k", label="Observational mean", lw=1, alpha=0.5, ls="--"
)
ax2.fill_betweenx(mean_penetrations, ci_lower, ci_upper, color="gray", alpha=0.1)
ax2.set_xlabel(f"Price [{CURRENCY}/MWh]", color="gray", fontsize=16, labelpad=10)
ax2.tick_params(axis="x", labelcolor="gray", labelsize=14)
fig.legend(fontsize=14, ncol=1, bbox_to_anchor=(0.58, 0.365), frameon=True)
plt.tight_layout()
plt.savefig(S["output_dir"] / "mean_vs_cate_wind.png", format="png", dpi=600)
plt.show()
