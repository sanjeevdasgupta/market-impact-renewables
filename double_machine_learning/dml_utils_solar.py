"""Nuisance models and final regression for the solar DML estimate."""

import lightgbm as lgb
import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import KFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from analysis_settings import UK_COLUMNS
from data_pipeline import schema

# Controls of the paper's price model (standard names).
BASE_CONTROLS = [
    schema.DAYLIGHT_HOURS,
    schema.HOUR,
    schema.YEAR,
    schema.MONTH,
    schema.DAY_OF_WEEK,
    schema.LOAD_FORECAST,
    schema.GAS_PRICE,
    schema.CO2_PRICE,
]


def residualize_variable_kfold(data, y_var, x_vars, n_folds=5):
    """Return out-of-fold residuals of y_var given x_vars (LightGBM)."""
    X = data[x_vars].values
    y = data[y_var].values
    kf = KFold(n_splits=n_folds, shuffle=True, random_state=42)

    residuals = np.zeros(len(y))

    for train_idx, test_idx in kf.split(X):
        # Split the data.
        X_train, X_test = X[train_idx], X[test_idx]
        y_train, y_test = y[train_idx], y[test_idx]

        # Train the model. A single thread is much faster on small data
        # and lets the windows run in parallel.
        params = {
            "objective": "regression",
            "metric": "mse",
            "learning_rate": 0.1,
            "max_depth": 5,
            "num_threads": 1,
            "verbose": -1,
        }
        lgb_train = lgb.Dataset(X_train, y_train)
        model = lgb.train(params, lgb_train, num_boost_round=100)

        # Predict and calculate the residuals.
        y_pred = model.predict(X_test)
        residuals[test_idx] = y_test - y_pred

    return residuals


def residualize_data(data, y=None, n_folds=5, cols=UK_COLUMNS, extra=None, same_controls=False):
    """Add the residualized solar forecast and price to data.

    cols maps standard names (schema.py) to the dataset's column names;
    the default is the original UK names. extra lists added controls
    (None or [] means the paper's controls only); solar's own ramp is
    never used. With same_controls=False (v1), the two models use the
    paper's different base controls, and extra controls, if any, are
    added to both. With same_controls=True (v2 to v5), both models use
    one shared list of base and extra controls.
    """
    c = cols
    y = y or c[schema.PRICE]
    extra = [x for x in (extra or []) if x != schema.SOLAR_RAMP]
    if same_controls:
        controls = [
            c[k] for k in BASE_CONTROLS + [schema.WIND_FORECAST, schema.SOLAR_CAPACITY]
        ] + extra
        treatment_controls = price_controls = controls
    else:
        treatment_controls = [
            c[schema.SOLAR_CAPACITY],
            c[schema.DAYLIGHT_HOURS],
            c[schema.HOUR],
            c[schema.MONTH],
        ] + extra
        price_controls = [c[k] for k in BASE_CONTROLS] + [c[schema.WIND_FORECAST]] + extra
    data["solar_production_resid"] = residualize_variable_kfold(
        data, c[schema.SOLAR_FORECAST], treatment_controls, n_folds=n_folds
    )
    data["spot_price_resid"] = residualize_variable_kfold(data, y, price_controls, n_folds=n_folds)
    return data


def fit_residualized_model(data):
    """Regress the price residual on the solar residual.

    Returns the coefficient in the units of the unscaled solar forecast.
    """
    scaler = StandardScaler()
    X_residualized = data[["solar_production_resid"]]
    y_residualized = data["spot_price_resid"]

    pipeline_residualized = Pipeline(
        [
            ("scaler", scaler),
            ("regressor", LinearRegression()),
        ]
    )

    pipeline_residualized.fit(X_residualized, y_residualized)
    coef_residualized = pipeline_residualized.named_steps["regressor"].coef_
    scale_residualized = pipeline_residualized.named_steps["scaler"].scale_

    return coef_residualized / scale_residualized
