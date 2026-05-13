const API = "http://127.0.0.1:7432/api";
let currentPage = 1;

function showView(name, el) {
  document.querySelectorAll(".view").forEach((view) => view.classList.remove("active"));
  document.querySelectorAll(".nav-item").forEach((item) => item.classList.remove("active"));
  document.getElementById(`view-${name}`).classList.add("active");

  const activeNav = el || document.querySelector(`.nav-item[data-view="${name}"]`);
  if (activeNav) activeNav.classList.add("active");

  if (name === "orders") loadOrders(1);
  if (name === "settings") loadSettings();
}

async function refreshAll() {
  await Promise.all([refreshStatus(), refreshStats(), refreshDashTable()]);
}

async function refreshStatus() {
  try {
    const status = await get("/status");
    const dot = document.querySelector(".dot");
    const label = document.getElementById("serviceLabel");
    const lastSync = document.getElementById("lastSync");
    const syncBtn = document.getElementById("syncBtn");

    if (status.is_syncing) {
      dot.className = "dot green";
      label.textContent = "Syncing";
      syncBtn.disabled = true;
      syncBtn.innerHTML = '<span class="spinning">↻</span> Syncing';
    } else if (status.service_running) {
      dot.className = "dot green";
      label.textContent = "Running";
      syncBtn.disabled = false;
      syncBtn.textContent = "Sync Now";
    } else {
      dot.className = "dot red";
      label.textContent = "Stopped";
      syncBtn.disabled = false;
      syncBtn.textContent = "Sync Now";
    }

    lastSync.textContent = status.last_sync_at ? `Last sync: ${status.last_sync_at}` : "Last sync: never";
    document.getElementById("authBanner").hidden = status.authenticated;
    document.getElementById("configBanner").hidden = status.configured;
    document.getElementById("statInterval").textContent = status.sync_interval || "-";

    const link = document.getElementById("sheetLink");
    if (status.sheet_url) {
      link.href = status.sheet_url;
      link.hidden = false;
    } else {
      link.hidden = true;
    }
  } catch (error) {
    console.warn("Status refresh failed", error);
  }
}

async function refreshStats() {
  try {
    const stats = await get("/stats");
    document.getElementById("statTotal").textContent = stats.total_orders ?? "-";
    document.getElementById("statSynced").textContent = stats.synced ?? "-";
    document.getElementById("statErrors").textContent = stats.errors ?? "-";
  } catch (error) {
    console.warn("Stats refresh failed", error);
  }
}

async function refreshDashTable() {
  try {
    const data = await get("/orders?page=1&per_page=10");
    const tbody = document.getElementById("dashTableBody");

    if (!data.orders.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="empty">No orders synced yet</td></tr>';
      return;
    }

    tbody.innerHTML = data.orders.map((order) => `
      <tr>
        <td>${escapeHtml(order.order_number || "-")}</td>
        <td>${escapeHtml(order.customer_name || "-")}</td>
        <td>${escapeHtml(order.branch || "-")}</td>
        <td>${escapeHtml(order.order_date || "-")}</td>
        <td>${order.items_count ?? "-"}</td>
        <td><span class="status ${escapeAttr(order.status)}">${escapeHtml(order.status)}</span></td>
        <td>${escapeHtml(order.synced_at || "-")}</td>
      </tr>
    `).join("");
  } catch (error) {
    console.warn("Dashboard table refresh failed", error);
  }
}

async function loadOrders(page) {
  currentPage = page;
  try {
    const data = await get(`/orders?page=${page}&per_page=25`);
    document.getElementById("orderCount").textContent = `${data.total} records`;

    const tbody = document.getElementById("ordersTableBody");
    if (!data.orders.length) {
      tbody.innerHTML = '<tr><td colspan="9" class="empty">No records found</td></tr>';
    } else {
      tbody.innerHTML = data.orders.map((order) => `
        <tr>
          <td>${escapeHtml(order.order_number || "-")}</td>
          <td>${escapeHtml(order.customer_name || "-")}</td>
          <td>${escapeHtml(order.branch || "-")}</td>
          <td>${escapeHtml(order.order_date || "-")}</td>
          <td>${order.items_count ?? "-"}</td>
          <td title="${escapeAttr(order.attachment || "")}">${escapeHtml(truncate(order.attachment, 28) || "-")}</td>
          <td><span class="status ${escapeAttr(order.status)}">${escapeHtml(order.status)}</span></td>
          <td class="error-cell">${escapeHtml(truncate(order.error, 45))}</td>
          <td>${escapeHtml(order.synced_at || "-")}</td>
        </tr>
      `).join("");
    }

    renderPagination(data.total, page);
  } catch (error) {
    showToast("Failed to load orders", "err");
  }
}

function renderPagination(total, page) {
  const totalPages = Math.ceil(total / 25);
  const pagination = document.getElementById("pagination");
  pagination.innerHTML = "";
  if (totalPages <= 1) return;

  const start = Math.max(1, page - 4);
  const end = Math.min(totalPages, start + 9);
  for (let current = start; current <= end; current++) {
    const button = document.createElement("button");
    button.textContent = current;
    if (current === page) button.classList.add("active");
    button.onclick = () => loadOrders(current);
    pagination.appendChild(button);
  }
}

async function triggerSync() {
  try {
    const result = await post("/sync");
    if (result.ok) {
      showToast(result.message || "Sync triggered.");
      setTimeout(refreshAll, 1200);
    } else {
      showToast(result.message || "Sync could not start.", "err");
    }
  } catch (error) {
    showToast("Failed to trigger sync.", "err");
  }
}

async function startAuth() {
  showToast("Opening browser for Google sign-in.");
  try {
    const result = await post("/auth/start");
    if (result.ok) {
      showToast(`Connected as ${result.email}`);
      await Promise.all([loadSettings(), refreshStatus()]);
    } else {
      showToast(result.error || "Authentication failed.", "err");
    }
  } catch (error) {
    showToast("Authentication failed. Check app.log for details.", "err");
  }
}

async function loadSettings() {
  try {
    const [settings, auth] = await Promise.all([get("/settings"), get("/auth/status")]);
    document.getElementById("geminiKey").value = settings.gemini_api_key || "";
    document.getElementById("spreadsheetId").value = settings.spreadsheet_id || "";
    document.getElementById("sheetName").value = settings.sheet_name || "Orders";
    document.getElementById("syncInterval").value = settings.sync_interval || 10;

    const authStatus = document.getElementById("authStatus");
    if (auth.authenticated) {
      authStatus.innerHTML = `Connected as <strong>${escapeHtml(auth.email)}</strong>`;
      authStatus.style.color = "#05603a";
    } else {
      authStatus.textContent = "Not connected";
      authStatus.style.color = "#912018";
    }
  } catch (error) {
    showToast("Failed to load settings.", "err");
  }
}

async function saveSettings() {
  const message = document.getElementById("settingsMsg");
  const payload = {
    gemini_api_key: document.getElementById("geminiKey").value.trim(),
    spreadsheet_id: document.getElementById("spreadsheetId").value.trim(),
    sheet_name: document.getElementById("sheetName").value.trim() || "Orders",
    sync_interval: parseInt(document.getElementById("syncInterval").value, 10) || 10,
  };

  try {
    const result = await post("/settings", payload);
    message.textContent = result.message || "Settings saved.";
    message.className = "settings-msg ok";
    await refreshStatus();
  } catch (error) {
    message.textContent = "Failed to save settings.";
    message.className = "settings-msg err";
  }
}

async function testSheets() {
  const message = document.getElementById("settingsMsg");
  message.textContent = "Testing connection...";
  message.className = "settings-msg ok";

  try {
    const result = await get("/sheets/test");
    message.textContent = result.message;
    message.className = `settings-msg ${result.ok ? "ok" : "err"}`;
  } catch (error) {
    message.textContent = "Connection test failed.";
    message.className = "settings-msg err";
  }
}

async function get(path) {
  const response = await fetch(`${API}${path}`);
  if (!response.ok) throw new Error(`GET ${path} failed`);
  return response.json();
}

async function post(path, body) {
  const response = await fetch(`${API}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) return { ok: false, ...data };
  return data;
}

function toggleVisibility(id) {
  const input = document.getElementById(id);
  input.type = input.type === "password" ? "text" : "password";
}

function truncate(value, max) {
  if (!value) return "";
  return value.length > max ? `${value.slice(0, max)}...` : value;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttr(value) {
  return escapeHtml(value).replaceAll(" ", "-").toLowerCase();
}

let toastTimer;
function showToast(message, type = "ok") {
  let toast = document.getElementById("toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "toast";
    toast.className = "toast";
    toast.style.cssText = "position:fixed;right:24px;bottom:24px;z-index:30;max-width:360px;box-shadow:0 8px 24px rgba(16,24,40,.18);";
    document.body.appendChild(toast);
  }
  toast.textContent = message;
  toast.className = `toast ${type}`;
  toast.style.display = "block";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.style.display = "none";
  }, 4500);
}

document.addEventListener("DOMContentLoaded", () => {
  refreshAll();
  setInterval(refreshAll, 15000);
});
