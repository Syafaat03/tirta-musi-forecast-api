"""Tests for the Tirta Musi Forecast API.

Run: python -m pytest tests/ -v
Expected values come from the cleaned 12-month data (see README):
train Jan-Oct 2024, test Nov-Dec 2024.
"""
from fastapi.testclient import TestClient

import pytest

from app.main import app

client = TestClient(app)


def test_root():
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_root_redirects_browsers_to_dashboard():
    r = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/dashboard"
    # Mengikuti redirect-nya harus sampai ke dashboard.
    r = client.get("/", headers={"Accept": "text/html"})
    assert r.status_code == 200
    assert "Forecast Pelanggan" in r.text


def test_history_is_12_clean_months():
    r = client.get("/history")
    assert r.status_code == 200
    data = r.json()
    assert data["n_months"] == 12
    assert data["months"][0]["date"] == "2024-01-31"
    assert data["months"][0]["customer_count"] == 31713
    assert data["months"][-1]["date"] == "2024-12-31"
    assert data["months"][-1]["new_connections"] == 15
    # The TOTAL row (31851 / 102 / 294) must NOT appear as a month.
    assert all(m["reconnect"] < 50 for m in data["months"])
    assert all(m["new_connections"] < 100 for m in data["months"])


def test_stationarity():
    r = client.get("/stationarity")
    assert r.status_code == 200
    res = r.json()["results"]
    # Clean data: customer_count non-stationary, the other two stationary.
    assert res["customer_count"]["stationary_at_5pct"] is False
    assert res["reconnect"]["stationary_at_5pct"] is True
    assert res["new_connections"]["stationary_at_5pct"] is True


def test_evaluate_best_models_and_numbers():
    r = client.get("/evaluate")
    assert r.status_code == 200
    res = r.json()["results"]
    assert res["customer_count"]["best_model"] == "arima"
    assert res["reconnect"]["best_model"] == "arima"
    assert res["new_connections"]["best_model"] == "holt_winters"
    # Spot-check the corrected MAE values (rounded to 4 dp).
    assert res["customer_count"]["arima"]["mae"] == 5.5926
    assert res["reconnect"]["arima"]["mae"] == 1.705
    assert res["new_connections"]["holt_winters"]["mae"] == 8.9091


def test_forecast_get_best_and_arima():
    r = client.get("/forecast?target=customer_count&model=best&months=6")
    assert r.status_code == 200
    data = r.json()
    assert data["model_used"] == "arima"  # best for customer_count
    assert len(data["forecast"]) == 6
    assert data["forecast"][0]["date"] == "2025-01-31"
    assert data["forecast"][0]["value"] == 31861.92
    assert data["forecast"][-1]["date"] == "2025-06-30"

    r = client.get("/forecast?target=new_connections&model=holt_winters&months=3")
    assert r.status_code == 200
    assert r.json()["forecast"][0]["value"] == 19.64


def test_forecast_post_custom_series():
    r = client.post(
        "/forecast",
        json={"target": "customer_count", "model": "arima", "months": 3,
              "values": [31713, 31722, 31766, 31763, 31771, 31780, 31754, 31789, 31804, 31824, 31838, 31851]},
    )
    assert r.status_code == 200
    assert r.json()["source"] == "custom series"
    assert len(r.json()["forecast"]) == 3


def test_forecast_validation():
    r = client.get("/forecast?target=customer_count&months=99")
    assert r.status_code == 422
    r = client.post("/forecast", json={"target": "customer_count", "values": [1, 2, 3]})
    assert r.status_code == 422


def test_forecast_upload_csv():
    csv = "bulan,Jumlah Pelanggan Buku Rekening\nJanuari,31713\nFebruari,31722\nMaret,31766\nApril,31763\nMei,31771\nJuni,31780\nJuli,31754\nAgustus,31789\nSeptember,31804\nOktober,31824\nNovember,31838\nDesember,31851\n"
    r = client.post(
        "/forecast/upload",
        files={"file": ("data.csv", csv, "text/csv")},
        data={"target": "customer_count", "model": "arima", "months": 2},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["source"] == "uploaded file"
    assert data["column_used"] == "Jumlah Pelanggan Buku Rekening"
    assert data["n_input_points"] == 12
    assert len(data["forecast"]) == 2


def test_forecast_upload_xlsx_and_errors():
    import io
    import pandas as pd

    buf = io.BytesIO()
    pd.DataFrame({"nilai": [10, 12, 11, 13, 12, 14, 13, 15, 14, 16]}).to_excel(buf, index=False)
    r = client.post(
        "/forecast/upload",
        files={"file": ("data.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"months": 3},
    )
    assert r.status_code == 200
    assert r.json()["column_used"] == "nilai"
    assert len(r.json()["forecast"]) == 3

    r = client.post("/forecast/upload", files={"file": ("data.txt", "hello", "text/plain")})
    assert r.status_code == 422
    r = client.post(
        "/forecast/upload",
        files={"file": ("data.csv", "nilai\n1\n2\n3\n", "text/csv")},
    )
    assert r.status_code == 422


def test_warmup_caches_forecasts():
    from app import forecasting

    forecasting.warmup()
    assert forecasting._WARMED_UP is True
    assert len(forecasting._FULL_FORECASTS[("customer_count", "arima")]) == 12
    assert forecasting._FULL_FORECASTS[("customer_count", "arima")][0] == pytest.approx(31861.92, abs=0.01)


def test_dashboard_and_static():
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert "Forecast Pelanggan" in r.text
    assert "/static/app.js" in r.text
    for path in ("/static/app.js", "/static/style.css"):
        r = client.get(path)
        assert r.status_code == 200
    assert "loadChart" in client.get("/static/app.js").text
