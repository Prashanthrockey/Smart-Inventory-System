// ============================================================================
// app.js — Smart Inventory dashboard frontend logic
// Talks to the Flask API (same origin) and renders the dashboard, inventory
// table, reorder recommendations, anomaly feed, and the AI chat console.
// ============================================================================

const API = "/api";
let stockChart = null;
let currentItems = [];
let chatHistory = [];

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------
const VIEW_META = {
  dashboard: { title: "Dashboard", subtitle: "Live read on stock health, demand, and anomalies." },
  inventory: { title: "Inventory", subtitle: "Every SKU currently tracked in the system." },
  reorders: { title: "Reorders", subtitle: "AI-generated reorder recommendations, ranked by urgency." },
  anomalies: { title: "Anomalies", subtitle: "Unusual sales and stock movements flagged for review." },
};

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});

function switchView(view) {
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("is-active", b.dataset.view === view));
  document.querySelectorAll(".view").forEach((v) => v.classList.add("is-hidden"));
  document.getElementById(`view-${view}`).classList.remove("is-hidden");
  document.getElementById("view-title").textContent = VIEW_META[view].title;
  document.getElementById("view-subtitle").textContent = VIEW_META[view].subtitle;
}

// ---------------------------------------------------------------------------
// Data loading
// ---------------------------------------------------------------------------
async function loadAll() {
  const [summary, items, recs, anomalies] = await Promise.all([
    fetchJSON(`${API}/dashboard-summary`),
    fetchJSON(`${API}/inventory`),
    fetchJSON(`${API}/reorder-recommendations`),
    fetchJSON(`${API}/anomalies`),
  ]);
  currentItems = items;
  safeRender("stats", () => renderStats(summary));
  safeRender("chart", () => renderChart(items));
  safeRender("dashboard reorders", () => renderDashboardReorders(recs));
  safeRender("inventory table", () => renderInventoryTable(items));
  safeRender("reorder list", () => renderReorderList(recs));
  safeRender("anomaly list", () => renderAnomalyList(anomalies));
}

function safeRender(label, fn) {
  try {
    fn();
  } catch (err) {
    console.error(`Failed to render ${label}:`, err);
  }
}

async function fetchJSON(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.error || `Request to ${url} failed (${res.status})`);
  }
  return res.json();
}

// ---------------------------------------------------------------------------
// Dashboard: stats + chart + top reorders
// ---------------------------------------------------------------------------
function renderStats(summary) {
  document.getElementById("stat-total-items").textContent = summary.total_items;
  document.getElementById("stat-total-units").textContent = summary.total_units;
  document.getElementById("stat-inventory-value").textContent = `$${summary.total_inventory_value.toLocaleString()}`;
  document.getElementById("stat-low-stock").textContent = summary.low_stock_count;
  document.getElementById("stat-anomalies").textContent = summary.anomaly_count;
}

function renderChart(items) {
  if (typeof Chart === "undefined") {
    document.getElementById("stock-chart").replaceWith(
      Object.assign(document.createElement("div"), {
        className: "empty-state",
        textContent: "Chart.js failed to load (likely blocked by your network/firewall). The rest of the dashboard still works.",
      })
    );
    return;
  }
  const ctx = document.getElementById("stock-chart");
  const labels = items.map((i) => i.sku);
  const stock = items.map((i) => i.current_stock);
  const reorderPts = items.map((i) => i.reorder_point);

  if (stockChart) stockChart.destroy();
  stockChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Current stock",
          data: stock,
          backgroundColor: "#35D0C0",
          borderRadius: 4,
        },
        {
          label: "Reorder point",
          data: reorderPts,
          backgroundColor: "rgba(245,166,35,0.35)",
          borderRadius: 4,
        },
      ],
    },
    options: {
      responsive: true,
      plugins: {
        legend: { labels: { color: "#A8B0D3", font: { family: "Inter", size: 11 } } },
      },
      scales: {
        x: { ticks: { color: "#A8B0D3", font: { family: "IBM Plex Mono", size: 10 } }, grid: { color: "#2E3660" } },
        y: { ticks: { color: "#A8B0D3" }, grid: { color: "#2E3660" }, beginAtZero: true },
      },
    },
  });
}

function renderDashboardReorders(recs) {
  const urgent = recs.filter((r) => r.urgency !== "ok");
  document.getElementById("dash-reorder-count").textContent = `${urgent.length} flagged`;
  const container = document.getElementById("dash-reorder-list");
  container.innerHTML = "";
  if (!urgent.length) {
    container.innerHTML = `<div class="empty-state">Nothing needs reordering right now.</div>`;
    return;
  }
  urgent.slice(0, 6).forEach((r) => container.appendChild(recCard(r)));
}

// ---------------------------------------------------------------------------
// Inventory table
// ---------------------------------------------------------------------------
function renderInventoryTable(items) {
  const tbody = document.getElementById("inventory-tbody");
  tbody.innerHTML = "";
  items.forEach((item) => {
    const ratio = item.reorder_point > 0 ? item.current_stock / (item.reorder_point * 2) : 1;
    const pct = Math.max(4, Math.min(100, Math.round(ratio * 100)));
    let status = "ok";
    if (item.current_stock <= item.reorder_point) status = "critical";
    else if (item.current_stock <= item.reorder_point * 1.5) status = "warning";

    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="mono">${item.sku}</td>
      <td>${item.name}</td>
      <td>${item.category}</td>
      <td class="mono">${item.current_stock}</td>
      <td><div class="pulse-bar"><div class="pulse-fill ${status}" style="width:${pct}%"></div></div></td>
      <td class="mono">${item.reorder_point}</td>
      <td class="mono">$${item.unit_price.toFixed(2)}</td>
      <td></td>
    `;
    tr.addEventListener("click", () => openItemModal(item));
    tbody.appendChild(tr);
  });
}

// ---------------------------------------------------------------------------
// Reorder recommendations
// ---------------------------------------------------------------------------
function renderReorderList(recs) {
  const container = document.getElementById("reorder-list");
  container.innerHTML = "";
  recs.forEach((r) => container.appendChild(recCard(r)));
}

function recCard(r) {
  const div = document.createElement("div");
  div.className = `rec-card ${r.urgency}`;
  div.innerHTML = `
    <div class="rec-card-top">
      <span>${r.sku}</span>
      <span class="badge ${r.urgency}">${r.urgency}</span>
    </div>
    <div class="rec-card-title">${r.name}</div>
    <div class="rec-card-reason">
      ${r.reasoning}
      ${r.should_reorder ? `<br/><strong>Suggested order: ${r.recommended_quantity} units</strong>` : ""}
    </div>
  `;
  return div;
}

// ---------------------------------------------------------------------------
// Anomalies
// ---------------------------------------------------------------------------
function renderAnomalyList(anomalySummary) {
  const container = document.getElementById("anomaly-list");
  container.innerHTML = "";
  if (!anomalySummary.length) {
    container.innerHTML = `<div class="empty-state">No unusual activity detected.</div>`;
    return;
  }
  anomalySummary.forEach((product) => {
    product.anomalies.forEach((a) => {
      const div = document.createElement("div");
      div.className = "rec-card warning";
      div.innerHTML = `
        <div class="rec-card-top">
          <span>${product.sku} — ${a.date}</span>
          <span class="badge warning">score ${a.anomaly_score}</span>
        </div>
        <div class="rec-card-title">${product.name}</div>
        <div class="rec-card-reason">${a.reason}, ${a.units_sold} units sold that day.</div>
      `;
      container.appendChild(div);
    });
  });
}

// ---------------------------------------------------------------------------
// Item modal (create / edit / delete)
// ---------------------------------------------------------------------------
const modalBackdrop = document.getElementById("modal-backdrop");
const itemForm = document.getElementById("item-form");

document.getElementById("add-item-btn").addEventListener("click", () => openItemModal(null));
document.getElementById("modal-close").addEventListener("click", closeItemModal);
modalBackdrop.addEventListener("click", (e) => { if (e.target === modalBackdrop) closeItemModal(); });

function openItemModal(item) {
  document.getElementById("modal-title").textContent = item ? "Edit item" : "New item";
  document.getElementById("item-id").value = item ? item.id : "";
  document.getElementById("item-sku").value = item ? item.sku : "";
  document.getElementById("item-name").value = item ? item.name : "";
  document.getElementById("item-category").value = item ? item.category : "";
  document.getElementById("item-stock").value = item ? item.current_stock : 0;
  document.getElementById("item-reorder-point").value = item ? item.reorder_point : 10;
  document.getElementById("item-reorder-qty").value = item ? item.reorder_quantity : 20;
  document.getElementById("item-cost").value = item ? item.unit_cost : 0;
  document.getElementById("item-price").value = item ? item.unit_price : 0;
  document.getElementById("item-supplier").value = item ? item.supplier : "";
  document.getElementById("item-lead-time").value = item ? item.lead_time_days : 5;
  document.getElementById("delete-item-btn").style.display = item ? "inline-block" : "none";
  modalBackdrop.classList.remove("is-hidden");
}

function closeItemModal() {
  modalBackdrop.classList.add("is-hidden");
}

itemForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = document.getElementById("item-id").value;
  const payload = {
    sku: document.getElementById("item-sku").value,
    name: document.getElementById("item-name").value,
    category: document.getElementById("item-category").value,
    current_stock: Number(document.getElementById("item-stock").value),
    reorder_point: Number(document.getElementById("item-reorder-point").value),
    reorder_quantity: Number(document.getElementById("item-reorder-qty").value),
    unit_cost: Number(document.getElementById("item-cost").value),
    unit_price: Number(document.getElementById("item-price").value),
    supplier: document.getElementById("item-supplier").value,
    lead_time_days: Number(document.getElementById("item-lead-time").value),
  };
  try {
    if (id) {
      await fetchJSON(`${API}/inventory/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    } else {
      await fetchJSON(`${API}/inventory`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    }
    closeItemModal();
    await loadAll();
  } catch (err) {
    alert(err.message);
  }
});

document.getElementById("delete-item-btn").addEventListener("click", async () => {
  const id = document.getElementById("item-id").value;
  if (!id || !confirm("Delete this item?")) return;
  await fetchJSON(`${API}/inventory/${id}`, { method: "DELETE" });
  closeItemModal();
  await loadAll();
});

// ---------------------------------------------------------------------------
// AI chat console
// ---------------------------------------------------------------------------
const consoleToggle = document.getElementById("console-toggle");
const consolePanel = document.getElementById("console-panel");
const consoleLog = document.getElementById("console-log");
const consoleForm = document.getElementById("console-form");
const consoleInput = document.getElementById("console-input");

consoleToggle.addEventListener("click", () => consolePanel.classList.toggle("is-hidden"));
document.getElementById("console-close").addEventListener("click", () => consolePanel.classList.add("is-hidden"));

consoleForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = consoleInput.value.trim();
  if (!message) return;
  appendConsoleLine(message, "user");
  consoleInput.value = "";
  consoleInput.disabled = true;

  try {
    const result = await fetchJSON(`${API}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, history: chatHistory }),
    });
    appendConsoleLine(result.reply, result.ok ? "assistant" : "error");
    if (result.ok) {
      chatHistory.push({ role: "user", content: message });
      chatHistory.push({ role: "assistant", content: result.reply });
    }
  } catch (err) {
    appendConsoleLine(err.message, "error");
  } finally {
    consoleInput.disabled = false;
    consoleInput.focus();
  }
});

function appendConsoleLine(text, kind) {
  const div = document.createElement("div");
  div.className = `console-line console-line-${kind}`;
  div.textContent = text;
  consoleLog.appendChild(div);
  consoleLog.scrollTop = consoleLog.scrollHeight;
}

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------
loadAll().catch((err) => {
  console.error(err);
  document.getElementById("view-subtitle").textContent = `Couldn't load data: ${err.message}`;
});
