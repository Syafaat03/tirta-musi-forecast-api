"""Tirta Musi customer forecasting API.

Turns Syafaat's Kerja Praktik notebook (ARIMA vs Holt-Winters on
Perumda Tirta Musi customer data, Jan-Dec 2024) into a FastAPI service.

Endpoints:
- GET  /               dashboard untuk browser, JSON untuk client API
- GET  /dashboard      web dashboard
- GET  /history        the 12 clean months of data
- GET  /stationarity   ADF test per target
- GET  /evaluate       ARIMA vs Holt-Winters on the Nov-Dec 2024 holdout
- GET  /forecast       forecast from the built-in data
- POST /forecast       forecast from your own series

Run: uvicorn app.main:app --reload, then open /docs.
"""
from enum import Enum

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import forecasting

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="Tirta Musi Forecast API",
    description=(
        "ARIMA(1,1,1) vs Holt-Winters forecasting for Perumda Tirta Musi "
        "customer count, permanent reconnections, and new connections "
        "(Kerja Praktik, Jan-Dec 2024). "
        "Holt-Winters here is Holt's trend-only method (seasonal=None) — "
        "12 monthly points are too few for a seasonal component."
    ),
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class Target(str, Enum):
    customer_count = "customer_count"
    reconnect = "reconnect"
    new_connections = "new_connections"


class Model(str, Enum):
    arima = "arima"
    holt_winters = "holt_winters"
    best = "best"


class ForecastRequest(BaseModel):
    target: Target = Target.customer_count
    model: Model = Model.best
    months: int = Field(default=6, ge=1, le=12)
    values: list[float] | None = Field(
        default=None,
        description="Optional custom series. If omitted, the built-in Tirta Musi data is used.",
        examples=[[31713, 31722, 31766, 31763, 31771, 31780, 31754, 31789, 31804, 31824, 31838, 31851]],
    )


@app.get("/")
def root(request: Request):
    # Browser yang membuka URL utama langsung diarahkan ke dashboard,
    # supaya teman yang mengetik URL-nya tidak malah melihat JSON mentah.
    # Client API (curl, Python, dsb.) tetap mendapat JSON seperti biasa.
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse(url="/dashboard", status_code=303)
    return {
        "service": "Tirta Musi Forecast API",
        "status": "ok",
        "data": "Perumda Tirta Musi, Unit Pelayanan Rambutan, Jan-Dec 2024 (12 months, cleaned)",
        "dashboard": "/dashboard",
        "endpoints": ["/history", "/stationarity", "/evaluate", "/forecast", "/docs"],
    }


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/history")
def history():
    df = forecasting.load_history()
    return {
        "source": "KONSUMEN.xlsx (Perumda Tirta Musi), cleaned: TOTAL and blank rows removed",
        "n_months": len(df),
        "months": [
            {
                "date": d.strftime("%Y-%m-%d"),
                "customer_count": int(row.customer_count),
                "reconnect": int(row.reconnect),
                "new_connections": int(row.new_connections),
            }
            for d, row in df.iterrows()
        ],
    }


@app.get("/stationarity")
def stationarity():
    df = forecasting.load_history()
    return {
        "method": "Augmented Dickey-Fuller test",
        "note": "p < 0.05 means stationary at the 5% level",
        "results": forecasting.adf_results(df),
    }


@app.get("/evaluate")
def evaluate():
    return {
        "method": "Train Jan-Oct 2024, test Nov-Dec 2024 (2 months holdout)",
        "metrics": "MAE and RMSE; best model = lowest MAE, ties by lowest RMSE",
        "results": forecasting.evaluate(),
    }


@app.get("/forecast")
def forecast_get(
    target: Target = Target.customer_count,
    model: Model = Model.best,
    months: int = Query(default=6, ge=1, le=12),
):
    return forecasting.forecast_builtin(target.value, model.value, months)


@app.post("/forecast")
def forecast_post(req: ForecastRequest):
    if req.values is not None:
        if len(req.values) < 6:
            raise HTTPException(
                status_code=422,
                detail="values needs at least 6 points to fit ARIMA(1,1,1) / Holt-Winters",
            )
        result = forecasting.forecast_custom(req.values, req.model.value, req.months)
        return {"target": req.target.value, "source": "custom series", **result}
    result = forecasting.forecast_builtin(req.target.value, req.model.value, req.months)
    return {"source": "built-in Tirta Musi data", **result}
