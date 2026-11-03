import { BASE } from "./api.js?v=3";
import { initStaffSetup } from "./staff-setup.js";
import {
  clearStaffSession, readStaffSession, saveStaffSession, staffSessionHeaders,
  validateStaffSession, portalHeaders,
} from "./staff-session.js?v=1";

const $ = id => document.getElementById(id);
let pharmacySession = null;
let selectedPatient = null;
let stockCache = [];
let medicineCatalog = [];
let cart = [];
let currentInvoice = null;
let refreshTimer = null;
let pharmacySessionTimer = null;

async function pharmacyReq(path, options = {}) {
  const response = await fetch(`${BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...staffSessionHeaders("pharmacy"),
      ...(options.headers || {}),
    },
  });
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      message = body.detail || message;
    } catch {}
    if (response.status === 401) showPharmacyLogin(message);
    throw new Error(message);
  }
  return response.json();
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function formatMoney(value) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: 2,
  }).format(Number(value) || 0);
}

function localToday() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

function showStatus(element, message, success = false) {
  element.textContent = message;
  element.className = success ? "billing-success" : "admin-error";
}

function showPharmacyDashboard(session) {
  pharmacySession = session;
  saveStaffSession("pharmacy", session);
  if (pharmacySessionTimer) window.clearTimeout(pharmacySessionTimer);
  const expiresAt = Date.parse(session.expires_at || "");
  if (Number.isFinite(expiresAt)) {
    pharmacySessionTimer = window.setTimeout(
      () => showPharmacyLogin("Your daily session expired. Please sign in again."),
      Math.max(0, expiresAt - Date.now()),
    );
  }
  $("pharmacy-password").value = "";
  $("pharmacy-login").hidden = true;
  $("pharmacy-dashboard").hidden = false;
  Promise.all([loadCatalog(), loadStock(), loadAlerts(), loadMovements(), loadInvoices()]);
  if (!refreshTimer) {
    refreshTimer = window.setInterval(() => {
      loadStock();
      loadAlerts();
    }, 60000);
  }
}

function showPharmacyLogin(message = "") {
  if (pharmacySessionTimer) window.clearTimeout(pharmacySessionTimer);
  pharmacySessionTimer = null;
  pharmacySession = null;
  clearStaffSession("pharmacy");
  if (refreshTimer) {
    window.clearInterval(refreshTimer);
    refreshTimer = null;
  }
  $("pharmacy-dashboard").hidden = true;
  $("pharmacy-login").hidden = false;
  $("pharmacy-password").value = "";
  if (message) $("pharmacy-login-error").textContent = message;
}

async function tryLogin() {
  const username = $("pharmacy-username").value.trim();
  const password = $("pharmacy-password").value;
  const error = $("pharmacy-login-error");
  const button = $("pharmacy-login-btn");
  error.textContent = "";
  if (!username || !password) {
    error.textContent = "Enter the clinic username and password.";
    return;
  }
  if (button.disabled) return;
  button.disabled = true;
  button.textContent = "Signing in...";
  try {
    const response = await fetch(`${BASE}/pharmacy/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...portalHeaders() },
      body: JSON.stringify({ username, password }),
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      error.textContent = body.detail || "Login failed.";
      return;
    }
    showPharmacyDashboard(await response.json());
  } catch {
    error.textContent = "Cannot reach the clinic server.";
  } finally {
    button.disabled = false;
    button.textContent = "Log in";
  }
}

async function restorePharmacySession() {
  const saved = readStaffSession("pharmacy");
  if (!saved) return;
  try {
    const verified = await validateStaffSession("pharmacy", saved);
    showPharmacyDashboard({ ...saved, ...verified });
  } catch {
    showPharmacyLogin("Your daily session expired. Please sign in again.");
  }
}

$("pharmacy-login-btn").addEventListener("click", tryLogin);
["pharmacy-username", "pharmacy-password"].forEach(id => {
  $(id).addEventListener("keydown", event => {
    if (event.key === "Enter") tryLogin();
  });
});

$("pharmacy-forgot-link")?.addEventListener("click", () => {
  ["pharmacy-username", "pharmacy-password", "pharmacy-login-btn", "pharmacy-login-error"].forEach(id => {
    $(id).hidden = true;
  });
  $("pharmacy-forgot-link").hidden = true;
  $("pharmacy-forgot-form").hidden = false;
  $("pharmacy-forgot-status").textContent = "";
});
$("pharmacy-forgot-back")?.addEventListener("click", () => {
  $("pharmacy-forgot-form").hidden = true;
  $("pharmacy-forgot-status").textContent = "";
  ["pharmacy-username", "pharmacy-password", "pharmacy-login-btn", "pharmacy-login-error", "pharmacy-forgot-link"].forEach(id => {
    $(id).hidden = false;
  });
});
$("pharmacy-forgot-form")?.addEventListener("submit", async event => {
  event.preventDefault();
  const status = $("pharmacy-forgot-status");
  const button = $("pharmacy-forgot-form").querySelector('button[type="submit"]');
  button.disabled = true;
  status.textContent = "";
  try {
    const response = await fetch(`${BASE}/auth/password/forgot`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        account_type: "pharmacy",
        email: $("pharmacy-forgot-email").value.trim(),
      }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "Could not request a reset link.");
    status.textContent = body.message;
  } catch (error) {
    status.textContent = error.message || "Could not request a reset link.";
  } finally {
    button.disabled = false;
  }
});

$("pharmacy-logout-btn").addEventListener("click", () => {
  const token = pharmacySession?.token || "";
  clearStaffSession("pharmacy");
  if (token) fetch(`${BASE}/auth/logout`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }), keepalive: true,
  }).catch(() => {});
  pharmacySession = null;
  selectedPatient = null;
  cart = [];
  if (refreshTimer) {
    window.clearInterval(refreshTimer);
    refreshTimer = null;
  }
  $("pharmacy-dashboard").hidden = true;
  $("pharmacy-login").hidden = false;
  $("pharmacy-username").value = "";
  $("pharmacy-password").value = "";
});

window.addEventListener("nv-staff-firebase-login", event => {
  if (event.detail?.role === "pharmacy") showPharmacyDashboard(event.detail);
});

function switchView(viewName) {
  document.querySelectorAll("[data-pharmacy-view]").forEach(button => {
    button.classList.toggle("active", button.dataset.pharmacyView === viewName);
  });
  document.querySelectorAll(".pharmacy-view").forEach(view => {
    view.hidden = view.id !== `pharmacy-view-${viewName}`;
  });
  $("pharmacy-invoice-preview").hidden = true;
}

document.querySelectorAll("[data-pharmacy-view]").forEach(button => {
  button.addEventListener("click", () => switchView(button.dataset.pharmacyView));
});
$("pharmacy-open-inventory").addEventListener("click", () => switchView("inventory"));

function renderPatients(patients) {
  const target = $("pharmacy-patient-results");
  if (!patients.length) {
    target.innerHTML = `<p class="admin-muted">No matching registered patients.</p>`;
    return;
  }
  target.innerHTML = patients.map(patient => `
    <button class="pharmacy-patient-result" type="button" data-patient-id="${patient.id}">
      <span><strong>${escapeHtml(patient.child_name)}</strong><small>ID #${patient.id} · ${patient.child_age_years ?? "—"} years · ${escapeHtml(patient.phone)}</small></span>
      <b>${selectedPatient?.id === patient.id ? "Selected" : "Select"}</b>
    </button>`).join("");
  target.querySelectorAll("[data-patient-id]").forEach(button => {
    button.addEventListener("click", () => {
      const patient = patients.find(item => item.id === Number(button.dataset.patientId));
      if (selectedPatient?.id !== patient.id && cart.length
          && !window.confirm("Changing the patient will clear the current bill. Continue?")) return;
      selectedPatient = patient;
      cart = [];
      renderCart();
      const selected = $("pharmacy-selected-patient");
      selected.hidden = false;
      selected.innerHTML = `<strong>Selected patient: ${escapeHtml(patient.child_name)}</strong><span>ID #${patient.id} · ${patient.child_age_years ?? "—"} years · ${escapeHtml(patient.phone)}</span>`;
      $("pharmacy-cart-status").textContent = "Verify this patient against the paper prescription.";
      renderPatients(patients);
    });
  });
}

$("pharmacy-patient-search").addEventListener("submit", async event => {
  event.preventDefault();
  const query = $("pharmacy-patient-query").value.trim();
  const results = $("pharmacy-patient-results");
  if (selectedPatient && cart.length
      && !window.confirm("A bill is in progress. Clear it before searching for another patient?")) {
    return;
  }
  results.innerHTML = `<p class="admin-muted">Searching...</p>`;
  selectedPatient = null;
  cart = [];
  $("pharmacy-selected-patient").hidden = true;
  renderCart();
  try {
    const response = await pharmacyReq(`/pharmacy/patients?q=${encodeURIComponent(query)}`);
    renderPatients(response.patients || []);
  } catch (error) {
    results.innerHTML = `<p class="admin-error">${escapeHtml(error.message)}</p>`;
  }
});

function renderMedicineOptions() {
  const today = localToday();
  const available = stockCache.filter(stock =>
    stock.quantity > 0 && stock.expiry_date >= today && Number(stock.sale_price) > 0
  );
  const query = $("pharmacy-dispense-search").value.trim().toLowerCase();
  const matching = available.filter(stock =>
    [stock.medicine_name, stock.manufacturer, stock.strength, stock.dosage_form, stock.batch_number]
      .some(value => String(value || "").toLowerCase().includes(query))
  );
  const select = $("pharmacy-dispense-stock");
  const previousSelection = select.value;
  select.innerHTML = `<option value="">${matching.length
    ? `Select a matching batch (${matching.length})...`
    : "No matching in-stock batches"}</option>${matching.map(stock => `
    <option value="${stock.id}" data-price="${Number(stock.sale_price)}" data-quantity="${stock.quantity}">
      ${escapeHtml(stock.medicine_name)} · ${escapeHtml([stock.strength, stock.dosage_form].filter(Boolean).join(" "))} · ₹${Number(stock.sale_price).toFixed(2)} · ${stock.quantity} available · batch ${escapeHtml(stock.batch_number)}
    </option>`).join("")}`;
  if (matching.some(stock => String(stock.id) === previousSelection)) select.value = previousSelection;
  if (!available.length) {
    $("pharmacy-cart-status").textContent = "No billable stock: add stock and a selling price in Stock room.";
  } else if (query && !matching.length) {
    $("pharmacy-cart-status").textContent = "No in-stock medicine matches that search. Try another name or clear the search.";
  }
  const adjustmentSelect = $("pharmacy-adjust-stock");
  const previousAdjustmentSelection = adjustmentSelect.value;
  adjustmentSelect.innerHTML = `<option value="">Select a batch...</option>${stockCache.map(stock => `
    <option value="${stock.id}">${escapeHtml(stock.medicine_name)} · ${escapeHtml(stock.batch_number)} · ${stock.quantity} in stock</option>`
  ).join("")}`;
  if (stockCache.some(stock => String(stock.id) === previousAdjustmentSelection)) adjustmentSelect.value = previousAdjustmentSelection;
}

$("pharmacy-dispense-search").addEventListener("input", () => {
  renderMedicineOptions();
});

function renderStockTable(rows) {
  const target = $("pharmacy-stock-list");
  if (!rows.length) {
    target.innerHTML = `<p class="admin-muted">No medicine batches found. Receive stock to get started.</p>`;
    return;
  }
  const today = localToday();
  target.innerHTML = `<table class="pharmacy-table"><thead><tr><th>Medicine / batch</th><th>Expiry</th><th>On hand</th><th>Sell price</th></tr></thead><tbody>${rows.map(stock => {
    const expired = stock.expiry_date < today;
    const low = stock.quantity <= stock.reorder_level;
    return `<tr>
      <td><strong>${escapeHtml(stock.medicine_name)}</strong><small>${escapeHtml([stock.strength, stock.dosage_form, stock.manufacturer].filter(Boolean).join(" · "))}</small><small>Batch ${escapeHtml(stock.batch_number)}</small></td>
      <td><span class="pharmacy-badge ${expired ? "danger" : ""}">${expired ? "EXPIRED" : `Exp ${escapeHtml(stock.expiry_date)}`}</span></td>
      <td><strong>${stock.quantity}</strong><small>${low ? "Reorder now" : "Available"}</small></td>
      <td>${Number(stock.sale_price) > 0 ? formatMoney(stock.sale_price) : "Set price"}</td>
    </tr>`;
  }).join("")}</tbody></table>`;
}

function renderAlerts(alerts) {
  const target = $("pharmacy-alert-list");
  const attentionCount = alerts.length;
  $("pharmacy-low-stock-count").textContent = attentionCount;
  if (!alerts.length) {
    target.innerHTML = `<p class="pharmacy-all-clear">All stock is above its reorder level and no batches expire within 30 days.</p>`;
    return;
  }
  target.innerHTML = `<div class="pharmacy-alert-grid">${alerts.map(alert => {
    const typeText = {
      low_stock: "LOW STOCK",
      expired: "EXPIRED — REMOVE FROM COUNTER",
      expiring_soon: "EXPIRING WITHIN 30 DAYS",
    }[alert.alert_type];
    const style = alert.alert_type === "expired" ? "danger" : "warning";
    const details = alert.alert_type === "low_stock"
      ? `${alert.quantity} left (reorder at ${alert.reorder_level})`
      : `Expiry ${escapeHtml(alert.expiry_date)} · ${alert.quantity} in stock`;
    return `<article class="pharmacy-alert ${style}"><span>${typeText}</span><strong>${escapeHtml(alert.medicine_name)} · batch ${escapeHtml(alert.batch_number)}</strong><small>${details}</small></article>`;
  }).join("")}</div>`;
}

async function loadAlerts() {
  const target = $("pharmacy-alert-list");
  try {
    const response = await pharmacyReq("/pharmacy/alerts");
    renderAlerts(response.alerts || []);
  } catch (error) {
    target.innerHTML = `<p class="admin-error">${escapeHtml(error.message)}</p>`;
  }
}

async function loadStock() {
  const target = $("pharmacy-stock-list");
  target.innerHTML = `<p class="admin-muted">Loading medicine stock...</p>`;
  try {
    const response = await pharmacyReq("/pharmacy/stock");
    stockCache = response.stock || [];
    renderStockTable(stockCache);
    renderMedicineOptions();
  } catch (error) {
    target.innerHTML = `<p class="admin-error">${escapeHtml(error.message)}</p>`;
    $("pharmacy-cart-status").textContent = error.message;
  }
}

$("pharmacy-stock-query").addEventListener("input", event => {
  const query = event.target.value.trim().toLowerCase();
  renderStockTable(stockCache.filter(stock =>
    [stock.medicine_name, stock.manufacturer, stock.batch_number]
      .some(value => String(value || "").toLowerCase().includes(query))
  ));
});

function renderCatalogOptions() {
  const query = $("pharmacy-catalog-query").value.trim().toLowerCase();
  const matches = medicineCatalog.filter(item =>
    [item.medicine_name, item.generic_name, item.manufacturer, item.strength,
      item.dosage_form, item.pack_size, item.category]
      .some(value => String(value || "").toLowerCase().includes(query))
  );
  const select = $("pharmacy-catalog-select");
  const previous = select.value;
  select.innerHTML = `<option value="">${matches.length
    ? `Select a medicine (${matches.length} matches)...`
    : "No catalogue matches"}</option>${matches.map(item => {
      const details = [item.strength, item.dosage_form, item.manufacturer, item.pack_size]
        .filter(Boolean).join(" · ");
      return `<option value="${escapeHtml(item.catalog_key)}">${escapeHtml(item.medicine_name)}${details ? ` — ${escapeHtml(details)}` : ""}</option>`;
    }).join("")}`;
  if (matches.some(item => item.catalog_key === previous)) select.value = previous;
}

function renderCatalogBrowseList() {
  const query = $("pharmacy-catalog-browse-search").value.trim().toLowerCase();
  const matching = medicineCatalog.filter(item =>
    [item.medicine_name, item.generic_name, item.manufacturer, item.strength,
      item.dosage_form, item.pack_size, item.category]
      .some(value => String(value || "").toLowerCase().includes(query))
  );
  $("pharmacy-catalog-browse-status").textContent =
    `Showing ${matching.length} of ${medicineCatalog.length} catalogue medicines.`;
  if (!matching.length) {
    $("pharmacy-catalog-browse-list").innerHTML =
      `<p class="admin-muted">No catalogue medicines match this search.</p>`;
    return;
  }
  $("pharmacy-catalog-browse-list").innerHTML = `
    <table class="pharmacy-table">
      <thead><tr><th>Medicine / generic</th><th>Strength / form</th><th>Manufacturer</th><th>Pack / category</th><th>Reference MRP</th><th>Source list</th></tr></thead>
      <tbody>${matching.map(item => `
        <tr>
          <td><strong>${escapeHtml(item.medicine_name)}</strong><small>${escapeHtml(item.generic_name || "—")}</small></td>
          <td>${escapeHtml([item.strength, item.dosage_form].filter(Boolean).join(" · ") || "—")}</td>
          <td>${escapeHtml(item.manufacturer || "—")}</td>
          <td>${escapeHtml([item.pack_size, item.category].filter(Boolean).join(" · ") || "—")}</td>
          <td>${item.reference_mrp == null ? "—" : formatMoney(item.reference_mrp)}</td>
          <td>${escapeHtml(item.source_file || "Clinic catalogue")}</td>
        </tr>`).join("")}</tbody>
    </table>`;
}

async function loadCatalog() {
  const select = $("pharmacy-catalog-select");
  try {
    const response = await pharmacyReq("/pharmacy/catalog");
    medicineCatalog = response.catalog || [];
    $("pharmacy-catalog-count").textContent = medicineCatalog.length;
    renderCatalogOptions();
    renderCatalogBrowseList();
    $("pharmacy-catalog-info").textContent =
      `${medicineCatalog.length} catalogue items loaded from your supplied medicine lists and photos.`;
  } catch (error) {
    select.innerHTML = `<option value="">Medicine catalogue could not load</option>`;
    $("pharmacy-catalog-info").textContent = error.message;
    $("pharmacy-catalog-count").textContent = "!";
    $("pharmacy-catalog-browse-status").textContent = error.message;
    $("pharmacy-catalog-browse-list").innerHTML = `<p class="admin-error">${escapeHtml(error.message)}</p>`;
  }
}

$("pharmacy-catalog-query").addEventListener("input", () => {
  renderCatalogOptions();
  renderCatalogBrowseList();
});
$("pharmacy-catalog-browse-search").addEventListener("input", renderCatalogBrowseList);
$("pharmacy-catalog-to-stock").addEventListener("click", () => switchView("inventory"));
$("pharmacy-catalog-select").addEventListener("change", event => {
  const item = medicineCatalog.find(entry => entry.catalog_key === event.target.value);
  if (!item) return;
  const form = $("pharmacy-stock-form");
  form.elements.medicine_name.value = item.medicine_name;
  form.elements.manufacturer.value = item.manufacturer;
  form.elements.strength.value = item.strength;
  form.elements.dosage_form.value = item.dosage_form;
  const info = [
    item.generic_name && `Composition / generic: ${item.generic_name}`,
    item.pack_size && `Pack: ${item.pack_size}`,
    item.category && `Category: ${item.category}`,
    item.reference_mrp != null && `Source-list MRP: ${formatMoney(item.reference_mrp)} (reference only; confirm current pack price)`,
    item.source_file && `Source: ${item.source_file}`,
  ].filter(Boolean);
  $("pharmacy-catalog-info").textContent = info.join(" · ");
});

function updatePurchaseTotal() {
  const form = $("pharmacy-stock-form");
  const quantity = Number(form.elements.quantity.value) || 0;
  const cost = Number(form.elements.purchase_unit_cost.value) || 0;
  $("pharmacy-purchase-total").textContent = formatMoney(quantity * cost);
}
["quantity", "purchase_unit_cost"].forEach(name => {
  $("pharmacy-stock-form").elements[name].addEventListener("input", updatePurchaseTotal);
});

$("pharmacy-stock-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const status = $("pharmacy-stock-status");
  const payload = Object.fromEntries(new FormData(form).entries());
  for (const field of ["quantity", "reorder_level"]) payload[field] = Number(payload[field]);
  for (const field of ["sale_price", "purchase_unit_cost"]) payload[field] = Number(payload[field]).toFixed(2);
  status.textContent = "Saving supplier batch...";
  try {
    const result = await pharmacyReq("/pharmacy/stock", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    form.reset();
    form.elements.reorder_level.value = "5";
    form.elements.purchase_unit_cost.value = "0";
    updatePurchaseTotal();
    showStatus(status, `Stock received. Supplier purchase total: ${formatMoney(result.purchase_total)}.`, true);
    await Promise.all([loadStock(), loadAlerts(), loadMovements()]);
  } catch (error) {
    showStatus(status, error.message);
  }
});

function calculateSubtotal() {
  return cart.reduce((sum, item) => sum + item.quantity * item.sale_price, 0);
}

function renderCart() {
  const target = $("pharmacy-cart-list");
  if (!cart.length) {
    target.innerHTML = `<p class="admin-muted">Add prescribed medicines to start a bill.</p>`;
  } else {
    target.innerHTML = `<table class="pharmacy-table"><thead><tr><th>Medicine</th><th>Qty</th><th>Price</th><th>Amount</th><th></th></tr></thead><tbody>${cart.map((item, index) => `
      <tr><td><strong>${escapeHtml(item.medicine_name)}</strong><small>Batch ${escapeHtml(item.batch_number)}${item.instructions ? ` · ${escapeHtml(item.instructions)}` : ""}</small></td>
      <td>${item.quantity}</td><td>${formatMoney(item.sale_price)}</td><td>${formatMoney(item.quantity * item.sale_price)}</td>
      <td><button class="admin-btn-ghost small" type="button" data-remove-cart="${index}" aria-label="Remove ${escapeHtml(item.medicine_name)}">Remove</button></td></tr>`
    ).join("")}</tbody></table>`;
    target.querySelectorAll("[data-remove-cart]").forEach(button => {
      button.addEventListener("click", () => {
        cart.splice(Number(button.dataset.removeCart), 1);
        renderCart();
      });
    });
  }
  const subtotal = calculateSubtotal();
  const discountInput = $("pharmacy-discount");
  discountInput.max = subtotal.toFixed(2);
  let discount = Number(discountInput.value) || 0;
  if (discount > subtotal) {
    discount = subtotal;
    discountInput.value = subtotal.toFixed(2);
  }
  $("pharmacy-cart-subtotal").textContent = formatMoney(subtotal);
  $("pharmacy-cart-total").textContent = formatMoney(Math.max(0, subtotal - discount));
  $("pharmacy-checkout-btn").disabled = !selectedPatient || !cart.length;
}

$("pharmacy-discount").addEventListener("input", renderCart);
$("pharmacy-cart-item-form").addEventListener("submit", event => {
  event.preventDefault();
  const form = event.currentTarget;
  const selectedId = Number(form.elements.stock_id.value);
  const stock = stockCache.find(item => item.id === selectedId);
  if (!stock || stock.expiry_date < localToday() || stock.quantity < 1) {
    showStatus($("pharmacy-cart-status"), "That batch is expired or no longer available. Refresh stock.");
    return;
  }
  const quantity = Number(form.elements.quantity.value);
  if (!Number.isInteger(quantity) || quantity < 1) {
    showStatus($("pharmacy-cart-status"), "Enter a whole-number quantity greater than zero.");
    return;
  }
  const existing = cart.find(item => item.stock_id === stock.id);
  const cartQuantity = (existing?.quantity || 0) + quantity;
  if (cartQuantity > stock.quantity) {
    showStatus($("pharmacy-cart-status"), `Only ${stock.quantity} units are available for this batch.`);
    return;
  }
  if (existing) {
    existing.quantity = cartQuantity;
    if (form.elements.instructions.value.trim()) existing.instructions = form.elements.instructions.value.trim();
  } else {
    cart.push({
      stock_id: stock.id,
      medicine_name: stock.medicine_name,
      batch_number: stock.batch_number,
      quantity,
      sale_price: Number(stock.sale_price),
      instructions: form.elements.instructions.value.trim(),
    });
  }
  form.elements.quantity.value = "1";
  form.elements.instructions.value = "";
  $("pharmacy-cart-status").textContent = "Medicine added. Check all quantities against the paper prescription.";
  renderCart();
});

function renderInvoice(invoice) {
  currentInvoice = invoice;
  const target = $("pharmacy-invoice-preview");
  const items = invoice.items || [];
  target.innerHTML = `
    <div class="pharmacy-invoice-actions"><button id="pharmacy-back-to-counter" class="admin-btn-ghost" type="button">Back to counter</button><button id="pharmacy-print-invoice" class="admin-btn-primary" type="button">Print bill</button></div>
    <article class="pharmacy-invoice-paper">
      <header><p>PHARMACY SALES RECEIPT</p><h1>NeuroVista Eye Care</h1><small>Medicine sales and dispensing</small></header>
      <div class="pharmacy-invoice-meta"><span><b>Bill number</b>${escapeHtml(invoice.invoice_number)}</span><span><b>Date</b>${escapeHtml(invoice.invoice_date)}</span><span><b>Payment</b>${escapeHtml(invoice.payment_method)}</span></div>
      <section class="pharmacy-invoice-patient"><b>Patient</b><strong>${escapeHtml(invoice.patient_name)}</strong><span>Patient ID #${invoice.patient_id} · ${escapeHtml(invoice.patient_phone || "")}</span>${invoice.prescription_reference ? `<span>Prescription ref: ${escapeHtml(invoice.prescription_reference)}</span>` : ""}</section>
      <table class="pharmacy-table"><thead><tr><th>Medicine / batch</th><th>Qty</th><th>Rate</th><th>Amount</th></tr></thead><tbody>${items.map(item => `
        <tr><td><strong>${escapeHtml(item.medicine_name)}</strong><small>Batch ${escapeHtml(item.batch_number)}${item.instructions ? ` · ${escapeHtml(item.instructions)}` : ""}</small></td><td>${item.quantity}</td><td>${formatMoney(item.unit_price)}</td><td>${formatMoney(item.line_total)}</td></tr>`
      ).join("")}</tbody></table>
      <div class="pharmacy-invoice-totals"><div><span>Subtotal</span><b>${formatMoney(invoice.subtotal)}</b></div><div><span>Discount</span><b>− ${formatMoney(invoice.discount)}</b></div><div class="pharmacy-invoice-final"><span>Total paid</span><b>${formatMoney(invoice.total)}</b></div></div>
      <footer>Thank you. Please retain this receipt. Tax/GST has not been calculated on this receipt.</footer>
    </article>`;
  target.hidden = false;
  document.querySelectorAll(".pharmacy-view").forEach(view => { view.hidden = true; });
  $("pharmacy-back-to-counter").addEventListener("click", () => {
    target.hidden = true;
    switchView("counter");
  });
  $("pharmacy-print-invoice").addEventListener("click", printInvoice);
  target.scrollIntoView({ behavior: "smooth", block: "start" });
}

function printInvoice() {
  if (!currentInvoice) return;
  const printWindow = window.open("", "_blank", "width=850,height=700");
  if (!printWindow) {
    $("pharmacy-checkout-status").textContent = "Allow pop-ups for this site to print the bill.";
    return;
  }
  const invoiceHtml = $("pharmacy-invoice-preview").querySelector(".pharmacy-invoice-paper").outerHTML;
  printWindow.document.write(`<!doctype html><html><head><title>${escapeHtml(currentInvoice.invoice_number)}</title><meta charset="utf-8"><style>
    body{font:14px Arial,sans-serif;color:#172331;margin:32px}.pharmacy-invoice-paper{max-width:760px;margin:auto}.pharmacy-invoice-paper header{text-align:center;border-bottom:1px solid #bbb;padding-bottom:16px}.pharmacy-invoice-paper header p{font-size:11px;letter-spacing:2px}.pharmacy-invoice-paper h1{margin:8px}.pharmacy-invoice-meta{display:flex;justify-content:space-between;margin:20px 0}.pharmacy-invoice-meta span,.pharmacy-invoice-patient span,.pharmacy-invoice-patient strong{display:block;margin:4px 0}.pharmacy-invoice-patient{margin:18px 0}table{width:100%;border-collapse:collapse;text-align:left}th,td{padding:9px;border-bottom:1px solid #ddd}.pharmacy-invoice-paper td small{display:block;margin-top:3px;color:#555}.pharmacy-invoice-totals{width:280px;margin:18px 0 18px auto}.pharmacy-invoice-totals div{display:flex;justify-content:space-between;padding:6px}.pharmacy-invoice-final{border-top:2px solid #333;font-size:17px}.pharmacy-invoice-paper footer{margin-top:30px;text-align:center;color:#555;font-size:12px}
  </style></head><body>${invoiceHtml}<script>window.addEventListener('load',()=>window.print());<\\/script></body></html>`);
  printWindow.document.close();
}

$("pharmacy-checkout-form").addEventListener("submit", async event => {
  event.preventDefault();
  const status = $("pharmacy-checkout-status");
  if (!selectedPatient || !cart.length) {
    showStatus(status, "Select a patient and add at least one medicine.");
    return;
  }
  const subtotal = calculateSubtotal();
  const discount = Number($("pharmacy-discount").value) || 0;
  if (discount < 0 || discount > subtotal) {
    showStatus(status, "Discount cannot exceed the bill subtotal.");
    return;
  }
  if (!window.confirm(`Create the bill for ${selectedPatient.child_name} and deduct the dispensed quantities from stock?`)) return;
  const button = $("pharmacy-checkout-btn");
  button.disabled = true;
  status.textContent = "Creating bill...";
  try {
    const invoice = await pharmacyReq("/pharmacy/invoices", {
      method: "POST",
      body: JSON.stringify({
        patient_id: selectedPatient.id,
        prescription_reference: $("pharmacy-prescription-reference").value.trim(),
        payment_method: $("pharmacy-payment-method").value,
        discount: discount.toFixed(2),
        items: cart.map(item => ({
          stock_id: item.stock_id,
          quantity: item.quantity,
          instructions: item.instructions,
        })),
      }),
    });
    cart = [];
    $("pharmacy-prescription-reference").value = "";
    $("pharmacy-discount").value = "0";
    renderCart();
    showStatus(status, `Bill ${invoice.invoice_number} created. Stock was deducted.`, true);
    await Promise.all([loadStock(), loadAlerts(), loadMovements(), loadInvoices()]);
    renderInvoice(invoice);
  } catch (error) {
    showStatus(status, error.message);
    await Promise.all([loadStock(), loadAlerts()]);
  } finally {
    renderCart();
  }
});

async function loadInvoices() {
  const target = $("pharmacy-invoice-list");
  target.innerHTML = `<p class="admin-muted">Loading bills...</p>`;
  try {
    const response = await pharmacyReq("/pharmacy/invoices");
    const invoices = response.invoices || [];
    if (!invoices.length) {
      target.innerHTML = `<p class="admin-muted">No pharmacy bills yet.</p>`;
      return;
    }
    target.innerHTML = `<table class="pharmacy-table"><thead><tr><th>Bill / date</th><th>Patient</th><th>Total</th><th></th></tr></thead><tbody>${invoices.map(invoice => `
      <tr><td><strong>${escapeHtml(invoice.invoice_number)}</strong><small>${escapeHtml(invoice.invoice_date)}</small></td>
      <td>${escapeHtml(invoice.patient_name)}<small>ID #${invoice.patient_id}</small></td>
      <td>${formatMoney(invoice.total)}</td>
      <td><button class="admin-btn-ghost small" type="button" data-open-invoice="${invoice.id}">View / print</button></td></tr>`
    ).join("")}</tbody></table>`;
    target.querySelectorAll("[data-open-invoice]").forEach(button => {
      button.addEventListener("click", async () => {
        try {
          const invoice = await pharmacyReq(`/pharmacy/invoices/${button.dataset.openInvoice}`);
          renderInvoice(invoice);
        } catch (error) {
          target.insertAdjacentHTML("afterbegin", `<p class="admin-error">${escapeHtml(error.message)}</p>`);
        }
      });
    });
  } catch (error) {
    target.innerHTML = `<p class="admin-error">${escapeHtml(error.message)}</p>`;
  }
}

$("pharmacy-refresh-bills").addEventListener("click", loadInvoices);

$("pharmacy-adjust-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  const stockId = Number(payload.stock_id);
  payload.quantity_delta = Number(payload.quantity_delta);
  try {
    const result = await pharmacyReq(`/pharmacy/stock/${stockId}/adjust`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    form.reset();
    showStatus($("pharmacy-adjust-status"), `Correction saved. Batch now has ${result.quantity} units.`, true);
    await Promise.all([loadStock(), loadAlerts(), loadMovements()]);
  } catch (error) {
    showStatus($("pharmacy-adjust-status"), error.message);
  }
});

async function loadMovements() {
  const target = $("pharmacy-movement-list");
  target.innerHTML = `<p class="admin-muted">Loading stock activity...</p>`;
  try {
    const response = await pharmacyReq("/pharmacy/movements");
    const rows = response.movements || [];
    if (!rows.length) {
      target.innerHTML = `<p class="admin-muted">No stock activity recorded yet.</p>`;
      return;
    }
    target.innerHTML = `<table class="pharmacy-table"><thead><tr><th>Activity</th><th>Change</th><th>Supplier / patient</th><th>Purchase total / reference</th><th>Date</th></tr></thead><tbody>${rows.map(row => `
      <tr><td><strong>${escapeHtml(row.medicine_name)}</strong><small>Batch ${escapeHtml(row.batch_number)} · ${escapeHtml(row.movement_type)}</small></td>
      <td class="${row.quantity_delta < 0 ? "pharmacy-negative" : "pharmacy-positive"}">${row.quantity_delta > 0 ? "+" : ""}${row.quantity_delta}</td>
      <td><strong>${escapeHtml(row.supplier || row.child_name || "Stock adjustment")}</strong><small>${escapeHtml(row.reason || "")}</small></td>
      <td>${Number(row.purchase_total) > 0 ? formatMoney(row.purchase_total) : "—"}<small>${escapeHtml(row.supplier_invoice_ref || row.prescription_reference || "")}</small></td>
      <td>${escapeHtml(row.created_at)}</td></tr>`).join("")}</tbody></table>`;
  } catch (error) {
    target.innerHTML = `<p class="admin-error">${escapeHtml(error.message)}</p>`;
  }
}

$("pharmacy-refresh-btn").addEventListener("click", async () => {
  await Promise.all([loadStock(), loadAlerts(), loadMovements()]);
});

renderCart();
restorePharmacySession();
initStaffSetup("pharmacy", document.querySelector("#pharmacy-login .admin-login-card"), showPharmacyDashboard);
