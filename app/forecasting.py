"""Forecasting logic for the Tirta Musi customer data.

Methods are exactly the ones from Syafaat's Kerja Praktik notebook
(arima_holtwinter.ipynb):
- ARIMA(1, 1, 1) per target
- Holt-Winters as ExponentialSmoothing(trend='add', seasonal=None)
  -- i.e. Holt's trend-only method, no seasonal component, because
  12 monthly points are too few for a seasonal period. The name
  "holt_winters" is kept to match the notebook, and this is stated
  in the README and in the API responses.
- ADF stationarity test, train on all but the last 2 months,
  test on the last 2, scored with MAE / RMSE.

Data fix vs the notebook (see README for the full story): the source
Excel file KONSUMEN.xlsx has 12 months of data plus a TOTAL row
(31851 / 102 / 294) and one blank row. The notebook's date_range
turned the TOTAL row into a fake "Feb 2025" data point, so its
test set was Dec 2024 + the TOTAL row, and its Feb-2025 "forecast"
was really the Dec value copied by fillna(mean). This API drops the
TOTAL and blank rows first, so the data is the clean 12 months
Jan-Dec 2024, test is Nov-Dec 2024, and the numbers below are the
corrected ones.
"""
import warnings
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error
from statsmodels.tools.sm_exceptions import ValueWarning
from statsmodels.tsa.arima.model import ARIMA
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.stattools import adfuller

warnings.filterwarnings("ignore", category=ValueWarning)

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "konsumen.csv"

TARGETS = {
    "customer_count": "Customer Count (Jumlah Pelanggan)",
    "reconnect": "Reconnect (Pemasangan Kembali Permanen)",
    "new_connections": "New Connections (Sambungan Baru)",
}

MODELS = ("arima", "holt_winters")


def load_history() -> pd.DataFrame:
    """Clean 12 months, Jan-Dec 2024, indexed by month-end date."""
    df = pd.read_csv(DATA_PATH, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    return df


def adf_results(df: pd.DataFrame) -> dict[str, dict]:
    out = {}
    for target in TARGETS:
        stat, pvalue, *_ = adfuller(df[target])
        out[target] = {
            "test_statistic": round(float(stat), 4),
            "p_value": round(float(pvalue), 4),
            "stationary_at_5pct": bool(pvalue < 0.05),
        }
    return out


def _fit(series: pd.Series, model: str):
    if model == "arima":
        return ARIMA(series, order=(1, 1, 1)).fit()
    return ExponentialSmoothing(series, trend="add", seasonal=None).fit()


# Cache hasil fit di data lengkap (12 bulan), supaya tiap request /forecast
# tidak melatih ulang. Di server gratis Render (CPU kecil), sekali latih
# 6 model + evaluasi bisa makan ~15 detik — dashboard jadi "memuat data"
# terus. Setelah warmup, /forecast tinggal mengambil dari cache.
_FULL_FORECASTS: dict[tuple[str, str], list[float]] = {}
_WARMED_UP = False


def warmup() -> None:
    """Latih semua model di data lengkap sekali, simpan forecast 12 bulan.

    Dijalankan sekali saat server start (di background thread); kalau
    ada request yang datang sebelum warmup selesai, forecast_builtin
    tetap melatih sendiri (fallback) jadi tidak ada yang gagal.
    """
    global _WARMED_UP
    evaluate()  # mengisi cache evaluasi juga
    df = load_history()
    for target in TARGETS:
        for model in MODELS:
            fitted = _fit(df[target], model)
            _FULL_FORECASTS[(target, model)] = [float(v) for v in fitted.forecast(steps=12)]
    _WARMED_UP = True


def _score(actual: pd.Series, predicted) -> dict[str, float]:
    predicted = np.asarray(predicted, dtype=float)
    return {
        "mae": round(float(mean_absolute_error(actual, predicted)), 4),
        "rmse": round(float(np.sqrt(mean_squared_error(actual, predicted))), 4),
    }


@lru_cache(maxsize=1)
def evaluate() -> dict:
    """Train on Jan-Oct 2024, test on Nov-Dec 2024, both models.

    Best model per target = lowest MAE, ties broken by lowest RMSE.
    """
    df = load_history()
    train, test = df.iloc[:-2], df.iloc[-2:]
    results: dict[str, dict] = {}
    for target in TARGETS:
        entry: dict = {"actual_test": [float(v) for v in test[target]]}
        for model in MODELS:
            fitted = _fit(train[target], model)
            forecast = fitted.forecast(steps=2)
            entry[model] = {
                "forecast_test": [round(float(v), 2) for v in forecast],
                **_score(test[target], forecast),
            }
        best = min(MODELS, key=lambda m: (entry[m]["mae"], entry[m]["rmse"]))
        entry["best_model"] = best
        results[target] = entry
    return results


def best_model(target: str) -> str:
    return evaluate()[target]["best_model"]


def forecast_builtin(target: str, model: str, months: int) -> dict:
    """Forecast `months` ahead from the full 12 months of history."""
    requested = model
    if model == "best":
        model = best_model(target)
    df = load_history()
    cached = _FULL_FORECASTS.get((target, model))
    if cached is not None:
        values = cached[:months]
    else:
        fitted = _fit(df[target], model)
        values = [float(v) for v in fitted.forecast(steps=months)]
    last = df.index[-1]
    dates = pd.date_range(start=last + pd.offsets.MonthBegin(1), periods=months, freq="ME")
    return {
        "target": target,
        "model_requested": requested,
        "model_used": model,
        "months": months,
        "history_last_date": last.strftime("%Y-%m-%d"),
        "forecast": [
            {"date": d.strftime("%Y-%m-%d"), "value": round(float(v), 2)}
            for d, v in zip(dates, values)
        ],
    }


def forecast_custom(values: list[float], model: str, months: int) -> dict:
    """Forecast from a user-supplied series (no dates attached)."""
    if model == "best":
        model = "arima"
    series = pd.Series([float(v) for v in values])
    fitted = _fit(series, model)
    forecast = fitted.forecast(steps=months)
    return {
        "model_used": model,
        "months": months,
        "n_input_points": len(values),
        "forecast": [round(float(v), 2) for v in forecast],
    }
