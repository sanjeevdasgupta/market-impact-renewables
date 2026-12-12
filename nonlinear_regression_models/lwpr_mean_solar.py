"""Local weighted polynomial regression of price on solar and hour.

Part of the original UK paper: the mean day-ahead price by forecasted
solar penetration and hour of the day, as a 3D surface. Uses the paper
data.

The original script imported its helpers from a module that was never
shared (from LWPR_mean.utils_mean import *). The helpers below
reconstruct it from the LWPR code in lwpr_quantile_solar.py.

Run from the repo root:

    uv run python -m nonlinear_regression_models.lwpr_mean_solar
"""

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from scipy.interpolate import griddata
from sklearn.preprocessing import MinMaxScaler
from tqdm import tqdm

from zone_settings import ROOT

OUTPUT_DIR = ROOT / "outputs" / "UK"


def polynomial_features(x, order=2):
    """Return polynomial features up to order (as in lwpr_quantile)."""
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
    """Tri-cube weight function (as in lwpr_quantile)."""
    return torch.where(u < 1, (1 - u**3) ** 3, torch.zeros_like(u))


def weighted_least_squares(X, y, weights):
    """Weighted least squares regression (as in lwpr_quantile)."""
    weighted_X = X * weights.unsqueeze(1)
    XTWX = weighted_X.T @ X
    XTWy = weighted_X.T @ y
    beta = torch.linalg.pinv(XTWX) @ XTWy
    return beta.squeeze()


def calculate_weights(data_points, fitting_point, bandwidth):
    """Return the weights of all points (as in lwpr_quantile)."""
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


def process_data(data, covariates, response):
    """Scale the covariates to [-1, 1] and convert to tensors."""
    scaler = MinMaxScaler(feature_range=(-1, 1))
    features = torch.tensor(scaler.fit_transform(data[covariates]), dtype=torch.float32)
    target = torch.tensor(data[response].values, dtype=torch.float32)
    return features, target, scaler


def fit_model(features, target, n_fitting_points):
    """Fit a local weighted quadratic regression on a grid.

    The grid has n x n fitting points in [-1, 1]^2.
    """
    grid = torch.linspace(-1, 1, n_fitting_points)
    grid_x, grid_y = torch.meshgrid(grid, grid, indexing="ij")
    fitting_points = torch.stack([grid_x.ravel(), grid_y.ravel()], dim=1)
    X_poly_base = polynomial_features(features)
    predicted_values = torch.zeros(len(fitting_points))
    for i, fp in enumerate(tqdm(fitting_points, desc="Fitting points (mean)")):
        bandwidth = adaptive_bandwidth(features, fp, percentile=30)
        weights = calculate_weights(features, fp, bandwidth)
        beta = weighted_least_squares(X_poly_base, target, weights)
        predicted_values[i] = (polynomial_features(fp.unsqueeze(0)) @ beta).squeeze()
    return fitting_points, predicted_values


# Plot aesthetics.
mpl.rcParams.update(
    {
        "font.family": "Helvetica",
        "axes.labelsize": 16,
        "axes.titlesize": 16,
        "xtick.labelsize": 14,
        "ytick.labelsize": 14,
        "legend.fontsize": 14,
        "axes.grid": True,
        "grid.alpha": 0.1,
        "grid.linestyle": "--",
        "figure.dpi": 300,
        "savefig.dpi": 300,
    }
)

df = pd.read_csv(ROOT / "data" / "market_impact_renewables.csv")

# Covariates and response.
covariates = ["forecasted_solar_penetration", "Hour"]
response = "Day Ahead APX Price"

# Process the data and fit the model.
input_variables, target_variable, scaler = process_data(
    data=df, covariates=covariates, response=response
)
fitting_points, predicted_values = fit_model(
    features=input_variables, target=target_variable, n_fitting_points=24
)

# Interpolate the fitted values on a grid in the original units.
n_grid_points = 24
fitting_points = fitting_points.cpu()
predicted_values = predicted_values.cpu()

grid_y, grid_x = np.meshgrid(np.linspace(-1, 1, n_grid_points), np.linspace(-1, 1, n_grid_points))
grid_z = griddata(
    fitting_points.numpy(), predicted_values.numpy(), (grid_x, grid_y), method="cubic"
)

original_grid_x, original_grid_y = scaler.inverse_transform(
    np.column_stack([grid_x.ravel(), grid_y.ravel()])
).T
original_grid_x = original_grid_x.reshape(grid_x.shape)
original_grid_y = original_grid_y.reshape(grid_y.shape)

cmap = "magma"

# Plot.
fig = plt.figure(figsize=(8, 8), dpi=300)
ax = fig.add_subplot(111, projection="3d")
surface = ax.plot_surface(
    original_grid_x, original_grid_y, grid_z, cmap=cmap, edgecolor="k", linewidth=0.5
)
ax.contourf(
    original_grid_x, original_grid_y, grid_z, zdir="z", offset=np.min(grid_z), cmap=cmap, alpha=0.7
)
ax.contourf(
    original_grid_x,
    original_grid_y,
    grid_z,
    zdir="x",
    offset=np.min(original_grid_x),
    cmap=cmap,
    alpha=0.7,
)
ax.contourf(
    original_grid_x,
    original_grid_y,
    grid_z,
    zdir="y",
    offset=np.max(original_grid_y),
    cmap=cmap,
    alpha=0.7,
)

fig.colorbar(surface, orientation="horizontal", shrink=0.6, aspect=50, pad=0.05)
ax.xaxis.pane.fill = False
ax.yaxis.pane.fill = False
ax.zaxis.pane.fill = False
ax.set_xlabel("Forecasted penetration [%]", labelpad=10)
ax.set_ylabel("Hour of the day", labelpad=10)
ax.set_zlabel("Price [GBP/MWh]", labelpad=10)
plt.tight_layout()
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
plt.savefig(OUTPUT_DIR / "LWPR_solar.png", format="png", dpi=600)
plt.show()
