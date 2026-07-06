// 127.0.0.1 (not localhost): Docker Desktop forwards [::1]:8000, so the
// browser's IPv6-first localhost lookup would hit a container, not this API.
const API = "http://127.0.0.1:8000";

const state = {
  currency: "HKD", // display currency: "HKD" | "USD"
  portfolio: null,
  selectedTicker: null,
  chart: null,
};

const $ = (id) => document.getElementById(id);

// ---------- formatting ----------

function fmtMoney(both) {
  if (!both) return "–";
  const value = state.currency === "HKD" ? both.hkd : both.usd;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: state.currency,
    maximumFractionDigits: 2,
  }).format(value);
}

function fmtPct(both) {
  if (!both) return "–";
  const value = state.currency === "HKD" ? both.hkd : both.usd;
  return `${(value * 100).toFixed(2)}%`;
}

function gainLossClass(both) {
  if (!both) return "";
  const value = state.currency === "HKD" ? both.hkd : both.usd;
  return value > 0 ? "gain" : value < 0 ? "loss" : "";
}

// fixed-currency formatters for the Excel-style position columns
function fmtIn(both, currency) {
  if (!both) return "–";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(currency === "HKD" ? both.hkd : both.usd);
}

// ---------- api ----------

async function api(path, options = {}) {
  let resp;
  try {
    resp = await fetch(API + path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch (err) {
    throw new Error("Backend unreachable — is FastAPI running on :8000?");
  }
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(body.detail || `Request failed (${resp.status})`);
  }
  return body;
}

// ---------- toast ----------

let toastTimer;
function toast(message, isError = false) {
  const el = $("toast");
  el.textContent = message;
  el.className = `toast${isError ? " error" : ""}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 4000);
}

// ---------- rendering ----------

function renderTiles() {
  const p = state.portfolio;
  if (!p) return;
  $("tile-value").textContent = fmtMoney(p.totals.market_value);
  $("tile-cost").textContent = fmtMoney(p.totals.cost_basis);
  const pnlEl = $("tile-pnl");
  pnlEl.textContent = fmtMoney(p.totals.pnl);
  pnlEl.className = `tile-value ${gainLossClass(p.totals.pnl)}`;
  const pctEl = $("tile-pnl-pct");
  pctEl.textContent = fmtPct(p.totals.pnl_pct);
  pctEl.className = `tile-value ${gainLossClass(p.totals.pnl)}`;
  const fxTime = p.fx_fetched_at ? new Date(p.fx_fetched_at).toLocaleString() : "never";
  $("last-refreshed").textContent =
    `USD/HKD ${p.usdhkd.toFixed(4)} · prices to ${p.latest_price_date || "n/a"} · FX fetched ${fxTime}`;
}

function renderPositions() {
  const tbody = $("positions-body");
  tbody.innerHTML = "";
  const rows = state.portfolio ? state.portfolio.positions : [];
  for (const row of rows) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td>${row.ticker}</td>
      <td>${row.broker || "–"}</td>
      <td>${row.shares}</td>
      <td>${row.cost_per_share.toFixed(2)} ${row.cost_currency}</td>
      <td>${fmtIn(row.market_value, "USD")}</td>
      <td>${fmtIn(row.cost_basis, "HKD")}</td>
      <td class="${gainLossClass(row.pnl)}">${fmtIn(row.pnl, "USD")}</td>
      <td class="${gainLossClass(row.pnl)}">${fmtIn(row.pnl, "HKD")}</td>
      <td class="${gainLossClass(row.pnl)}">${fmtPct(row.pnl_pct)}</td>
      <td><button class="link-btn" data-delete="${row.id}">✕</button></td>
    `;
    tr.addEventListener("click", (event) => {
      if (event.target.dataset.delete) return;
      selectTicker(row.ticker);
    });
    tbody.appendChild(tr);
  }
  tbody.querySelectorAll("[data-delete]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try {
        await api(`/positions/${btn.dataset.delete}`, { method: "DELETE" });
        await loadPortfolio();
        toast("Position deleted");
      } catch (err) {
        toast(err.message, true);
      }
    })
  );
}

async function selectTicker(ticker) {
  state.selectedTicker = ticker;
  try {
    const series = await api(`/stocks/${ticker}/series`);
    renderChart(series);
  } catch (err) {
    toast(err.message, true);
  }
}

function renderChart(series) {
  $("chart-title").textContent =
    `${series.ticker} — price history & 30-day forecast (${series.currency})`;
  const historyLabels = series.history.map((p) => p.date);
  const forecastLabels = series.forecast.map((p) => p.date);
  const labels = [...historyLabels, ...forecastLabels];
  const historyData = series.history.map((p) => p.close);
  // pad forecast so it starts where history ends
  const forecastData = [
    ...Array(Math.max(historyLabels.length - 1, 0)).fill(null),
    historyData[historyData.length - 1],
    ...series.forecast.map((p) => p.predicted_close),
  ];
  if (state.chart) state.chart.destroy();
  state.chart = new Chart($("chart-canvas"), {
    type: "line",
    data: {
      labels,
      datasets: [
        {
          label: "Close",
          data: historyData,
          borderColor: "#2456a6",
          backgroundColor: "rgba(36,86,166,0.08)",
          pointRadius: 0,
          borderWidth: 2,
          fill: true,
        },
        {
          label: "Forecast",
          data: forecastData,
          borderColor: "#c77817",
          borderDash: [6, 4],
          pointRadius: 0,
          borderWidth: 2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: { x: { ticks: { maxTicksLimit: 12 } } },
    },
  });
}

// ---------- loading ----------

async function loadPortfolio() {
  try {
    state.portfolio = await api("/portfolio");
    renderTiles();
    renderPositions();
  } catch (err) {
    toast(err.message, true);
  }
}

// ---------- events ----------

$("currency-toggle").addEventListener("click", (event) => {
  const currency = event.target.dataset.currency;
  if (!currency || currency === state.currency) return;
  state.currency = currency;
  document
    .querySelectorAll("#currency-toggle button")
    .forEach((b) => b.classList.toggle("active", b.dataset.currency === currency));
  renderTiles();
  renderPositions();
});

$("add-ticker-btn").addEventListener("click", async () => {
  const input = $("ticker-input");
  const errEl = $("ticker-error");
  errEl.textContent = "";
  const ticker = input.value.trim();
  if (!ticker) return;
  const btn = $("add-ticker-btn");
  btn.disabled = true;
  try {
    const added = await api("/stocks", {
      method: "POST",
      body: JSON.stringify({ ticker }),
    });
    input.value = "";
    toast(`Added ${added.ticker} (${added.name})`);
    await loadPortfolio();
    selectTicker(added.ticker);
  } catch (err) {
    errEl.textContent = err.message;
  } finally {
    btn.disabled = false;
  }
});

$("add-position-btn").addEventListener("click", async () => {
  const errEl = $("position-error");
  errEl.textContent = "";
  const payload = {
    ticker: $("pos-ticker").value.trim(),
    shares: parseFloat($("pos-shares").value),
    cost_per_share: parseFloat($("pos-cost").value),
    cost_currency: $("pos-currency").value,
    broker: $("pos-broker").value,
  };
  if (!payload.ticker || !(payload.shares > 0) || !(payload.cost_per_share > 0)) {
    errEl.textContent = "Enter a ticker, positive shares, and positive cost.";
    return;
  }
  try {
    await api("/positions", { method: "POST", body: JSON.stringify(payload) });
    ["pos-ticker", "pos-shares", "pos-cost"].forEach((id) => ($(id).value = ""));
    toast("Position added");
    await loadPortfolio();
  } catch (err) {
    errEl.textContent = err.message;
  }
});

$("refresh-btn").addEventListener("click", async () => {
  const btn = $("refresh-btn");
  btn.disabled = true;
  btn.textContent = "Refreshing…";
  try {
    const result = await api("/refresh", { method: "POST" });
    const failures = result.errors.length + (result.fx_error ? 1 : 0);
    if (failures > 0) {
      toast(`Refreshed with ${failures} error(s) — showing last saved data`, true);
    } else {
      toast(`Refreshed ${result.refreshed.length} stock(s), USD/HKD ${result.usdhkd.toFixed(4)}`);
    }
    await loadPortfolio();
    if (state.selectedTicker) selectTicker(state.selectedTicker);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Refresh";
  }
});

// ---------- init ----------

loadPortfolio();
