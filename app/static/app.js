// Dashboard Tirta Musi — memanggil API yang sudah jadi, lalu menggambar grafik.
const fmt = new Intl.NumberFormat("id-ID");
const fmtMonth = (iso) =>
  new Date(iso + "T00:00:00").toLocaleDateString("id-ID", { month: "short", year: "numeric" });

const TARGET_LABELS = {
  customer_count: "Jumlah Pelanggan",
  reconnect: "Pemasangan Kembali",
  new_connections: "Sambungan Baru",
};

const state = { target: "customer_count", model: "best", months: 6 };
let chart = null;
let historyCache = null;

async function getJSON(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) throw new Error(`HTTP ${res.status} dari ${url}`);
  return res.json();
}

function setActive(containerId, attr, value) {
  document.querySelectorAll(`#${containerId} button`).forEach((b) =>
    b.classList.toggle("active", b.dataset[attr] === value)
  );
}

// --- Kartu ringkasan: angka Des 2024 + forecast 1 bulan (model best) ---
async function loadSummary() {
  const hist = await getJSON("/history");
  const last = hist.months[hist.months.length - 1];
  for (const target of Object.keys(TARGET_LABELS)) {
    document.getElementById(`sum-${target}`).textContent = fmt.format(last[target]);
    try {
      const fc = await getJSON(`/forecast?target=${target}&model=best&months=1`);
      const v = fc.forecast[0];
      document.getElementById(`next-${target}`).textContent =
        `Jan 2025 (prediksi): ${fmt.format(v.value)} · ${fc.model_used === "arima" ? "ARIMA" : "Holt-Winters"}`;
    } catch {
      document.getElementById(`next-${target}`).textContent = "Prediksi tidak tersedia";
    }
  }
}

// --- Grafik + tabel forecast ---
async function loadChart() {
  const status = document.getElementById("chart-status");
  status.textContent = "Memuat data…";
  status.className = "loading";
  try {
    if (!historyCache) historyCache = await getJSON("/history");
    const fc = await getJSON(
      `/forecast?target=${state.target}&model=${state.model}&months=${state.months}`
    );
    const hist = historyCache.months;
    const labels = [...hist.map((m) => fmtMonth(m.date)), ...fc.forecast.map((f) => fmtMonth(f.date))];
    const histValues = hist.map((m) => m[state.target]);
    const fcValues = [
      ...new Array(hist.length - 1).fill(null),
      histValues[histValues.length - 1],
      ...fc.forecast.map((f) => f.value),
    ];
    const tbody = document.querySelector("#forecast-table tbody");
    tbody.innerHTML = fc.forecast
      .map((f) => `<tr><td>${fmtMonth(f.date)}</td><td class="num">${fmt.format(f.value)}</td><td>${fc.model_used === "arima" ? "ARIMA" : "Holt-Winters"}</td></tr>`)
      .join("");
    status.textContent = `Model dipakai: ${fc.model_used === "arima" ? "ARIMA" : "Holt-Winters"} (pilihan: ${state.model}) · Data terakhir ${hist[hist.length - 1].date}`;
    if (typeof Chart === "undefined") {
      status.textContent += " · Grafik butuh internet (Chart.js CDN tidak termuat), tabel di atas tetap bisa dipakai.";
      return;
    }
    const data = {
      labels,
      datasets: [
        { label: "Aktual", data: [...histValues, ...new Array(fc.forecast.length).fill(null)], borderColor: "#0369a1", backgroundColor: "#0369a1", tension: 0.2, pointRadius: 3 },
        { label: "Forecast", data: fcValues, borderColor: "#d97706", backgroundColor: "#d97706", borderDash: [6, 4], tension: 0.2, pointRadius: 3 },
      ],
    };
    if (chart) { chart.data = data; chart.update(); }
    else {
      chart = new Chart(document.getElementById("chart"), {
        type: "line",
        data,
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "bottom" } } },
      });
    }
  } catch (err) {
    status.textContent = `Gagal memuat data: ${err.message}`;
    status.className = "error";
  }
}

// --- Tabel evaluasi ---
async function loadEval() {
  const data = await getJSON("/evaluate");
  const tbody = document.querySelector("#eval-table tbody");
  tbody.innerHTML = Object.entries(data.results)
    .map(([target, r]) => {
      const best = r.best_model === "arima" ? "ARIMA" : "Holt-Winters";
      return `<tr><td>${TARGET_LABELS[target]}</td><td class="num">${r.arima.mae}</td><td class="num">${r.holt_winters.mae}</td><td><span class="badge">${best}</span></td></tr>`;
    })
    .join("");
}

// --- Coba data sendiri ---
// Selama request jalan, tombol dimatikan + tulisannya diganti "Menghitung…"
// supaya jelas sedang proses, bukan rusak. Selesai/gagal: tombol nyala lagi.
function setBusy(busy, label) {
  const runBtn = document.getElementById("custom-run");
  const uploadBtn = document.getElementById("custom-upload");
  runBtn.disabled = busy;
  uploadBtn.disabled = busy;
  runBtn.textContent = busy && label === "run" ? "Menghitung…" : "Hitung forecast 3 bulan";
  uploadBtn.textContent = busy && label === "upload" ? "Menghitung…" : "Upload & forecast 3 bulan";
  if (busy) {
    document.getElementById("custom-error").textContent = "";
    document.getElementById("custom-result").innerHTML = "";
    document.getElementById("custom-source").textContent = "Menghitung, tunggu sebentar…";
  }
}

function showCustomResult(res, sourceText) {
  document.getElementById("custom-source").textContent = sourceText;
  document.getElementById("custom-result").innerHTML =
    res.forecast.map((v, i) => `<li>Bulan ke-${i + 1}: ${fmt.format(v)}</li>`).join("");
}

async function runCustom() {
  const errEl = document.getElementById("custom-error");
  const list = document.getElementById("custom-result");
  errEl.textContent = "";
  list.innerHTML = "";
  document.getElementById("custom-source").textContent = "";
  const raw = document.getElementById("custom-values").value.trim();
  const values = raw.split(/[,;\s]+/).filter(Boolean).map(Number);
  if (values.length < 6 || values.some((v) => !Number.isFinite(v))) {
    errEl.textContent = "Masukkan minimal 6 angka yang valid — pisahkan dengan koma, spasi, atau baris baru.";
    return;
  }
  setBusy(true, "run");
  try {
    const res = await getJSON("/forecast", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        target: "customer_count",
        model: document.getElementById("custom-model").value,
        months: 3,
        values,
      }),
    });
    showCustomResult(res, `Dari ${values.length} angka yang ditempel (model: ${res.model_used === "arima" ? "ARIMA" : "Holt-Winters"}).`);
  } catch (err) {
    document.getElementById("custom-source").textContent = "";
    errEl.textContent = `Gagal menghitung: ${err.message}`;
  } finally {
    setBusy(false);
  }
}

async function runUpload() {
  const errEl = document.getElementById("custom-error");
  const list = document.getElementById("custom-result");
  errEl.textContent = "";
  list.innerHTML = "";
  document.getElementById("custom-source").textContent = "";
  const input = document.getElementById("custom-file");
  if (!input.files.length) {
    errEl.textContent = "Pilih dulu file CSV atau Excel-nya.";
    return;
  }
  const form = new FormData();
  form.append("file", input.files[0]);
  form.append("target", "customer_count");
  form.append("model", document.getElementById("custom-model").value);
  form.append("months", "3");
  setBusy(true, "upload");
  try {
    const res = await fetch("/forecast/upload", { method: "POST", body: form }).then(async (r) => {
      if (!r.ok) {
        const body = await r.json().catch(() => ({}));
        throw new Error(body.detail || `HTTP ${r.status}`);
      }
      return r.json();
    });
    showCustomResult(res, `Dari file ${res.filename}, kolom "${res.column_used}" (${res.n_input_points} angka, model: ${res.model_used === "arima" ? "ARIMA" : "Holt-Winters"}).`);
  } catch (err) {
    document.getElementById("custom-source").textContent = "";
    errEl.textContent = `Gagal menghitung: ${err.message}`;
  } finally {
    setBusy(false);
  }
}

// --- Wiring ---
document.querySelectorAll("#target-buttons button").forEach((b) =>
  b.addEventListener("click", () => {
    state.target = b.dataset.target;
    setActive("target-buttons", "target", state.target);
    loadChart();
  })
);
document.querySelectorAll("#model-buttons button").forEach((b) =>
  b.addEventListener("click", () => {
    state.model = b.dataset.model;
    setActive("model-buttons", "model", state.model);
    loadChart();
  })
);
document.getElementById("months").addEventListener("change", (e) => {
  state.months = Number(e.target.value);
  loadChart();
});
document.getElementById("custom-run").addEventListener("click", runCustom);
document.getElementById("custom-upload").addEventListener("click", runUpload);
document.getElementById("custom-example").addEventListener("click", () => {
  document.getElementById("custom-values").value = [31713, 31722, 31766, 31763, 31771, 31780, 31754, 31789, 31804, 31824, 31838, 31851].join("\n");
});

// Slideshow foto dokumentasi KP di background landing: ganti tiap 6 detik.
const slides = document.querySelectorAll(".slide");
if (slides.length > 1) {
  let current = 0;
  setInterval(() => {
    slides[current].classList.remove("active");
    current = (current + 1) % slides.length;
    slides[current].classList.add("active");
  }, 6000);
}

// Landing: dashboard (ringkasan, grafik, dst.) baru dimuat & ditampilkan
// setelah pengguna menekan tombol / menu. Grafik harus digambar saat
// kanvasnya sudah terlihat, jadi pemuatan data ditunda sampai di sini.
let dashboardLoaded = false;
function showDashboard(anchorId) {
  document.getElementById("landing").hidden = true;
  document.getElementById("dashboard").hidden = false;
  if (!dashboardLoaded) {
    dashboardLoaded = true;
    loadSummary();
    loadEval();
    loadChart();
  }
  if (anchorId) {
    document.getElementById(anchorId).scrollIntoView({ behavior: "smooth" });
  } else {
    window.scrollTo({ top: 0 });
  }
}
function showLanding() {
  document.getElementById("dashboard").hidden = true;
  document.getElementById("landing").hidden = false;
  window.scrollTo({ top: 0 });
}
document.getElementById("enter-dashboard").addEventListener("click", () => showDashboard());
document.getElementById("brand-home").addEventListener("click", (e) => {
  e.preventDefault();
  showLanding();
});
document.getElementById("nav-home").addEventListener("click", (e) => {
  e.preventDefault();
  showLanding();
});
document.getElementById("back-home").addEventListener("click", () => showLanding());
document.querySelectorAll(".topnav a").forEach((a) =>
  a.addEventListener("click", (e) => {
    if (a.id === "nav-home") return; // sudah ditangani di atas (kembali ke Beranda)
    e.preventDefault();
    showDashboard(a.getAttribute("href").slice(1));
  })
);
