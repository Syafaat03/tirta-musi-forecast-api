![TirtaForecast homescreen](docs/tirta-home.png)

# Tirta Musi Forecast API

FastAPI service for Syafaat's Kerja Praktik forecasting work at
Perumda Tirta Musi Palembang (Unit Pelayanan Rambutan):
monthly forecasting of customer count, permanent reconnections,
and new connections — ARIMA(1,1,1) vs Holt-Winters, scored with
MAE / RMSE on a holdout.

> Proyek portofolio pribadi, bukan produk resmi Perumda Tirta Musi.
> Data yang dipakai adalah agregat bulanan (jumlah pelanggan,
> pemasangan kembali, sambungan baru) dari laporan Kerja Praktik —
> tanpa data pribadi pelanggan. Nama perusahaan dicantumkan sebagai
> atribusi tempat Kerja Praktik, bukan sebagai endorsement.

## Endpoints

| Endpoint | What it does |
|---|---|
| `GET /` | Health + endpoint list |
| `GET /history` | The 12 clean months of data (Jan–Dec 2024) |
| `GET /stationarity` | Augmented Dickey-Fuller test per target |
| `GET /evaluate` | ARIMA vs Holt-Winters on the Nov–Dec 2024 holdout |
| `GET /forecast?target=...&model=...&months=...` | Forecast from the built-in data |
| `POST /forecast` | Same, or forecast from your own series (`values`) |

`target`: `customer_count` | `reconnect` | `new_connections`
`model`: `arima` | `holt_winters` | `best` (lowest holdout MAE)
`months`: 1–12

Example:

```bash
curl "http://127.0.0.1:8000/forecast?target=customer_count&model=best&months=3"
# {"target":"customer_count","model_requested":"best","model_used":"arima",
#  "months":3,"history_last_date":"2024-12-31",
#  "forecast":[{"date":"2025-01-31","value":31861.92},
#              {"date":"2025-02-28","value":31872.83},
#              {"date":"2025-03-31","value":31883.75}]}
```

## Web dashboard

Satu paket dengan API-nya — buka `/dashboard` di server yang sama:

- 3 kartu ringkasan (angka Des 2024 + prediksi Jan 2025, model best)
- Grafik historis + forecast (Chart.js) dengan pilihan target
  (pelanggan / pasang kembali / sambungan baru), model (Best / ARIMA /
  Holt-Winters), dan horizon (3 / 6 / 12 bulan), plus tabel forecast
- Tabel perbandingan model (MAE/RMSE, model terbaik per target)
- "Coba data sendiri": upload file CSV/Excel (kolom angka pertama dipakai,
  atau kolom target kalau namanya cocok), atau tempel kolom dari Excel —
  satu angka per baris, tidak perlu koma. Ada tombol "Isi contoh".
- Penjelasan cara kerja + disclaimer di footer

File: `app/static/index.html`, `app/static/app.js`, `app/static/style.css`
(disajikan FastAPI lewat `/static` + route `/dashboard`).

## Verified results (clean data)

Train Jan–Oct 2024, test Nov–Dec 2024:

| Target | ARIMA MAE / RMSE | Holt-Winters MAE / RMSE | Best |
|---|---|---|---|
| Customer_Count | 5.59 / 5.80 | 15.17 / 15.24 | ARIMA |
| Reconnect | 1.71 / 1.93 | 2.04 / 2.05 | ARIMA |
| New_Connections | 9.78 / 9.94 | 8.91 / 9.03 | Holt-Winters |

ADF test (clean data): Customer_Count p = 0.8516 (non-stationary),
Reconnect p = 0.0003 (stationary), New_Connections p = 0.0001 (stationary).

12-month forecast from the full data, best model per target:
Customer_Count rises ~11/month to 31,982 by Dec 2025 (ARIMA);
Reconnect stays ~9/month (ARIMA); New_Connections drifts down
from ~20 to ~11 (Holt-Winters).

## The data fix — read this before quoting the old numbers

The original notebook (`arima_holtwinter.ipynb`) and the KP report
quote different numbers: Customer_Count MAE 2.45, Reconnect MAE
46–47, New_Connections MAE 139.50. Those numbers are wrong, and
reproducing the notebook proves it.

`KONSUMEN.xlsx` has 12 months of data (Jan–Dec 2024) **plus a TOTAL
row (31851 / 102 / 294) and one blank row**. The notebook built dates
with `pd.date_range(start='2024-01-01', periods=len(sheet_data))`,
so the TOTAL row became a fake data point dated **2025-02-28**,
January 2025 went missing, and the test set became Dec 2024 +
the TOTAL row. Two more knock-ons:

- The "Feb 2025 spike" in the report (>300 new connections, 102
  reconnects) is not real data — 294 and 102 are the **yearly totals**.
- The Feb-2025 "forecast" in the notebook is not a forecast at all:
  the 2-step forecast lands on Dec 2024 + Jan 2025, so Feb 2025 is
  NaN, and `fillna(mean)` silently copied the Dec value over it.

This API drops the TOTAL and blank rows first (`data/konsumen.csv`
is the clean 12 months), so the holdout is the real Nov–Dec 2024
and the numbers above are the corrected ones. The old numbers
should not be quoted in a CV or portfolio anymore.

## Honest limits

- Only 12 monthly points, holdout only 2 months — the MAE/RMSE
  comparison is indicative, not a strong model selection.
- Holt-Winters here is Holt's trend-only method
  (`ExponentialSmoothing(trend='add', seasonal=None)`): 12 points
  are too few for a seasonal component. The name is kept to match
  the notebook.
- ARIMA(1,1,1) is fixed, not auto-selected (no auto-ARIMA search).

## Run it

```bash
# Windows (conda env Testapi, Python 3.10) — same setup as the starter
conda activate Testapi
pip install -r requirements.txt
uvicorn app.main:app --reload
# open http://127.0.0.1:8000/docs
```

```bash
# Tests (7 tests, all passing 2 Dec 2026)
python -m pytest tests/ -v
```

```bash
# Docker
docker build -t tirta-musi-forecast-api .
docker run -p 8000:8000 tirta-musi-forecast-api
```

### Deploy ke web (gratis)

Kontainer saja belum bikin API-nya bisa diakses dari internet —
kontainer itu perlu di-host di server. Yang paling gampang:

1. Buat repo GitHub `tirta-musi-forecast-api`, push kode ini.
2. Di [Render](https://render.com), New → Web Service → pilih repo itu.
   Render membaca `render.yaml` dan `Dockerfile` di repo ini, lalu
   deploy otomatis. URL-nya jadi seperti
   `https://tirta-musi-forecast-api.onrender.com` (+ `/docs`).
3. Alternatif: Railway atau Fly.io, caranya mirip — hubungkan repo,
   deploy dari Dockerfile.

Catatan free tier Render: kalau 15 menit tidak ada yang akses,
server tidur, request pertama jadi lambat (~30–60 detik) baru bangun.
Itu normal di free tier. GitHub Pages tidak bisa dipakai untuk ini —
Pages cuma hosting statis (HTML/CSS/JS), tidak bisa menjalankan Python/FastAPI.

## Files

- `app/main.py` — FastAPI app, endpoints
- `app/forecasting.py` — data loading, ADF, ARIMA / Holt-Winters, evaluation
- `data/konsumen.csv` — clean 12 months (source: `KONSUMEN.xlsx`, TOTAL/blank rows removed)
- `tests/test_api.py` — endpoint + verified-numbers tests
