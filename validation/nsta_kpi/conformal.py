"""Split conformal prediction for soft-sensor residual screening."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.base import BaseEstimator, clone


@dataclass
class ConformalRegressor:
    """Absolute-residual split conformal intervals around a point predictor."""

    model: BaseEstimator
    alpha: float = 0.1
    qhat_: float | None = None

    def fit(self, x_train, y_train, x_cal, y_cal) -> "ConformalRegressor":
        self.model = clone(self.model)
        self.model.fit(x_train, y_train)
        resid = np.abs(y_cal - self.model.predict(x_cal))
        n = len(resid)
        if n == 0:
            raise ValueError("Calibration set is empty")
        # Finite-sample corrected quantile
        level = np.ceil((n + 1) * (1 - self.alpha)) / n
        level = min(level, 1.0)
        self.qhat_ = float(np.quantile(resid, level, method="higher"))
        return self

    def predict_interval(self, x) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if self.qhat_ is None:
            raise RuntimeError("Call fit() before predict_interval()")
        yhat = np.asarray(self.model.predict(x), dtype=float)
        lo = yhat - self.qhat_
        hi = yhat + self.qhat_
        return yhat, lo, hi

    def outside_flags(self, x, y) -> np.ndarray:
        _, lo, hi = self.predict_interval(x)
        y = np.asarray(y, dtype=float)
        return (y < lo) | (y > hi)
