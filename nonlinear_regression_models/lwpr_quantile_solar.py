"""Local weighted polynomial (quantile) regression of price on solar.

Part of the original UK paper: the mean and the 10th and 90th
percentiles of the day-ahead price by forecasted solar penetration,
shaded by data density. Uses the paper data and needs an Apple GPU
(MPS), as in the original script.

Run from the repo root:

    uv run python -m nonlinear_regression_models.lwpr_quantile_solar
"""

import sys

import matplotlib as mpl
import matplotlib.cm as cm
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from matplotlib.collections import LineCollection
from matplotlib.colors import Normalize
from sklearn.preprocessing import MinMaxScaler
from tqdm import tqdm

from zone_settings import ROOT

OUTPUT_DIR = ROOT / "outputs" / "UK"

# Plot aesthetics.
mpl.rcParams.update(
    {
        "font.family": "Helvetica",
        "axes.labelsize": 16,
        "axes.titlesize": 16,
        "xtick.labelsize": 14,
        "ytick.labelsize": 14,
        "legend.fontsize": 14,
        "figure.dpi": 300,
        "savefig.dpi": 300,
    }
)


def get_alpha_colormap(base_cmap, start=0, stop=1, alpha_start=0.1, alpha_stop=0.9):
    """Return a colormap whose transparency rises along the scale."""
    colormap = plt.colormaps[base_cmap]
    colors = colormap(np.linspace(start, stop, 256))
    colors[:, 3] = np.linspace(alpha_start, alpha_stop, 256)
    return mcolors.ListedColormap(colors)


def create_line_segments(x, y, density, color):
    """Return a line whose opacity follows the data density.

    Density is mapped to an alpha between 0.1 (transparent) and 1
    (opaque); all segments use the given color.
    """
    points = np.array([x, y]).T.reshape(-1, 1, 2)
    segments = np.concatenate([points[:-1], points[1:]], axis=1)
    alphas = np.interp(density, [density.min(), density.max()], [0.1, 1.0])
    colors = [(color[0], color[1], color[2], alpha) for alpha in alphas]
    return LineCollection(segments, colors=colors, linewidths=3)


def polynomial_features(x, order=2):
    """Return polynomial features up to order, for one or two inputs."""
    n = x.size(0)
    features = [torch.ones(n)]
    if x.shape[1] == 1:
        for i in range(1, order + 1):
            features.append(x[:, 0] ** i)
    if x.shape[1] == 2:
        for i in range(1, order + 1):
            for j in range(i + 1):
                features.append((x[:, 0] ** (i - j)) * (x[:, 1] ** j))
    return torch.cat([f.unsqueeze(1) for f in features], dim=1)


def tri_cube(u):
    """Tri-cube weight function."""
    return torch.where(u < 1, (1 - u**3) ** 3, torch.zeros_like(u))


def weighted_least_squares(X, y, weights):
    """Weighted least squares without building the weight matrix.

    X is n x m and weights has length n.
    """
    weighted_X = X * weights.unsqueeze(1)  # weight each row
    XTWX = weighted_X.T @ X
    XTWy = weighted_X.T @ y
    beta = torch.linalg.pinv(XTWX) @ XTWy
    return beta.squeeze()


def calculate_weights(data_points, fitting_point, bandwidth):
    """Return the weights of all points for one fitting point."""
    if fitting_point.dim() == 1:
        fitting_point = fitting_point.unsqueeze(0)
    distances = torch.sqrt(torch.sum((data_points - fitting_point) ** 2, axis=1))
    return tri_cube(distances / bandwidth)


def adaptive_bandwidth(data_points, fitting_point, percentile=30):
    """Return a bandwidth at a percentile of the distances."""
    if fitting_point.dim() == 1:
        fitting_point = fitting_point.unsqueeze(0)
    distances = torch.sqrt(torch.sum((data_points - fitting_point) ** 2, axis=1))
    return torch.quantile(distances, percentile / 100.0)


def quantile_loss(predictions, targets, quantiles, weights):
    """Return the weighted quantile (pinball) loss."""
    assert (
        len(quantiles) == predictions.shape[1]
    ), "Each prediction column should correspond to a quantile"
    residuals = targets.unsqueeze(1) - predictions
    losses = torch.max(quantiles * residuals, (quantiles - 1) * residuals)
    weighted_losses = weights.unsqueeze(1) * losses
    return weighted_losses.mean()


# The original script runs on an Apple GPU (MPS) only.
if torch.backends.mps.is_available():
    print("MPS device is available.")
    mps_device = torch.device("mps")
else:
    sys.exit("MPS device not available.")

# Data setup.
df = pd.read_csv(ROOT / "data" / "market_impact_renewables.csv")
df["Date"] = pd.to_datetime(df["Date"])
df.set_index("Date", inplace=True)
covariates = ["forecasted_solar_penetration"]
response = "Day Ahead APX Price"
scaler = MinMaxScaler(feature_range=(-1, 1))
df[covariates] = scaler.fit_transform(df[covariates])
features = torch.tensor(df[covariates].values, dtype=torch.float32)
target = torch.tensor(df[response].values, dtype=torch.float32)

X_poly_base = polynomial_features(features)

n_fitting_points = 100
fitting_points = torch.linspace(-1, 1, n_fitting_points).reshape(-1, 1)
quantiles = torch.tensor([0.1, 0.9])

# Mean prediction.
coefficients = torch.zeros(
    len(fitting_points), X_poly_base.size(1), dtype=torch.float32, device=mps_device
)
predicted_values = torch.zeros(len(fitting_points), dtype=torch.float32, device=mps_device)

for i, fp in enumerate(tqdm(fitting_points, desc="Fitting points (mean)")):
    bandwidth = adaptive_bandwidth(features, fp, percentile=30)
    weights = calculate_weights(features, fp, bandwidth)
    X_poly = polynomial_features(fp.clone().detach().unsqueeze(0))
    beta = weighted_least_squares(X_poly_base, target, weights)
    coefficients[i] = beta
    predicted_values[i] = torch.matmul(X_poly, beta)

# Transfer the results back to the CPU.
predicted_values = predicted_values.cpu()
coefficients = coefficients.cpu()

# Quantile prediction.
coefficients = torch.zeros(
    (len(fitting_points), X_poly_base.size(1), len(quantiles)), dtype=torch.float32
)
predicted_quantiles = torch.zeros((len(fitting_points), len(quantiles)), dtype=torch.float32)
n_iterations = 100
for i, fp in enumerate(tqdm(fitting_points, desc="Fitting points (quantiles)")):
    bandwidth = adaptive_bandwidth(features, fp, percentile=30)
    weights = calculate_weights(features, fp, bandwidth)
    beta = torch.randn((X_poly_base.size(1), len(quantiles)), requires_grad=True)
    learning_rate = 10
    optimizer = torch.optim.Adam([beta], lr=learning_rate)

    for epoch in range(n_iterations):
        optimizer.zero_grad()
        predictions = X_poly_base @ beta
        loss = quantile_loss(predictions, target, quantiles, weights)
        loss.backward()
        optimizer.step()
        learning_rate = 0.1 / n_iterations * (epoch + 1) ** (-0.55)

    coefficients[i] = beta.detach()
    X_poly = polynomial_features(fp.clone().detach().unsqueeze(0))
    predicted_quantiles[i] = (X_poly @ beta.detach()).squeeze()

# Prepare the figure.
x = scaler.inverse_transform(features.cpu()).flatten()
x_values = scaler.inverse_transform(fitting_points.cpu()).flatten()
predicted_values_cpu = predicted_values.cpu().flatten()
y_lower = predicted_quantiles.cpu()[:, 0].flatten()
y_upper = predicted_quantiles.cpu()[:, 1].flatten()

# Fifth-order polynomials through the fitted values, evaluated on a
# finer grid for smoother lines.
fine_x_values = np.linspace(x_values.min(), x_values.max(), 1000)
poly_mean = np.polyfit(x_values, predicted_values_cpu, 5)
poly_lower = np.polyfit(x_values, y_lower, 5)
poly_upper = np.polyfit(x_values, y_upper, 5)
fine_predicted_values = np.polyval(poly_mean, fine_x_values)
fine_y_lower = np.polyval(poly_lower, fine_x_values)
fine_y_upper = np.polyval(poly_upper, fine_x_values)

# Data density along penetration, normalised to [0, 1].
hist, bins = np.histogram(x, bins=100, density=True)
density = hist / hist.max()
fine_density = np.interp(fine_x_values, (bins[:-1] + bins[1:]) / 2, density)

# Colormap for the density.
cmap = get_alpha_colormap("RdPu")
norm = Normalize(vmin=fine_density.min(), vmax=fine_density.max())
sm = cm.ScalarMappable(cmap=cmap, norm=norm)
sm.set_array([])  # only needed for older versions of matplotlib

# Plot.
fig, ax = plt.subplots(figsize=(8, 6), dpi=300)
line_mean = create_line_segments(
    fine_x_values, fine_predicted_values, fine_density, color=(0.092949, 0.059904, 0.239164, 1.0)
)
ax.add_collection(line_mean)
ax.autoscale()

plt.plot(fine_x_values, fine_predicted_values, c="k", lw=3)
for i in range(len(fine_x_values) - 1):
    x_segment = fine_x_values[i : i + 2]
    y_lower_segment = fine_y_lower[i : i + 2]
    y_upper_segment = fine_y_upper[i : i + 2]
    color = cmap(norm(fine_density[i]))
    ax.fill_between(x_segment, y_lower_segment, y_upper_segment, color=color, alpha=0.2)

cbar = fig.colorbar(sm, ax=ax)
cbar.set_label("Data density", fontsize=18, labelpad=10)
cbar.ax.tick_params(labelsize=16)

ax.tick_params(axis="both", labelsize=16)
plt.grid(axis="y", linestyle="--", alpha=0.2)
ax.set_xlabel("Forecasted penetration [%]", fontsize=18, labelpad=10)
ax.set_ylabel("Price [GBP/MWh]", fontsize=18, labelpad=10)
plt.tight_layout()
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
plt.savefig(OUTPUT_DIR / "quantile_solar.png", format="png", dpi=600)
plt.show()
