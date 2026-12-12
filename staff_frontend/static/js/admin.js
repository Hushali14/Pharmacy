import { BASE } from "./api.js?v=3";
import { initStaffSetup } from "./staff-setup.js";
import {
  clearStaffSession, readStaffSession, saveStaffSession, staffSessionHeaders,
  validateStaffSession, portalHeaders,
} from "./staff-session.js?v=1";

let adminSession = null;
let adminSessionTimer = null;
let selectedPatientId = null;
let patientsCache = [];
let billingEntryCount = 0;
let selectedModelEye = "right";
let modelPatientRecord = null;
let latestModelResult = null;
let latestModelPreviewUrl = null;
let modelPatientRequestId = 0;

const MODEL_CATALOG = {
  papilledema: {
    name: "Papilledema Detector",
    category: "Fundus image screening",
    endpoint: "/papilledema/predict",
    infoEndpoint: "/papilledema/info",
    inputType: "image",
    patientField: "patient_id",
    eyeField: "eye",
    reportType: "exam",
  },
};

const $ = id => document.getElementById(id);

async function adminReq(path, opts = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      ...adminAuthHeaders(),
      ...(opts.headers || {}),
    },
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try { const b = await res.json(); msg = b.detail || msg; } catch {}
    if (res.status === 401) showAdminLogin(msg);
    throw new Error(msg);
  }
  return res.json();
}

function adminAuthHeaders() {
  return staffSessionHeaders("admin");
}

function showAdminDashboard(session) {
  adminSession = session;
  saveStaffSession("admin", session);
  if (adminSessionTimer) window.clearTimeout(adminSessionTimer);
  const expiresAt = Date.parse(session.expires_at || "");
  if (Number.isFinite(expiresAt)) {
    adminSessionTimer = window.setTimeout(
      () => showAdminLogin("Your daily session expired. Please sign in again."),
      Math.max(0, expiresAt - Date.now()),
    );
  }
  $("admin-password").value = "";
  $("admin-login").style.display = "none";
  $("admin-dashboard").style.display = "block";
  loadStats();
  loadPatients();
}

function showAdminLogin(message = "") {
  if (adminSessionTimer) window.clearTimeout(adminSessionTimer);
  adminSessionTimer = null;
  adminSession = null;
  clearStaffSession("admin");
  $("admin-dashboard").style.display = "none";
  $("admin-login").style.display = "flex";
  $("admin-password").value = "";
  if (message) $("admin-login-error").textContent = message;
}

// ── Login ────────────────────────────────────────────────────────────────
async function tryLogin() {
  const userInput = $("admin-username");
  const pwInput = $("admin-password");
  const errEl = $("admin-login-error");
  const user = userInput.value.trim();
  const pw = pwInput.value;
  errEl.textContent = "";
  if (!user || !pw) { errEl.textContent = "Enter username and password."; return; }

  try {
    const res = await fetch(`${BASE}/admin/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...portalHeaders() },
      body: JSON.stringify({ username: user, password: pw }),
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      errEl.textContent = b.detail || "Login failed.";
      return;
    }
    const session = await res.json();
    showAdminDashboard(session);
  } catch (e) {
    errEl.textContent = "Cannot reach backend server.";
  }
}

async function restoreAdminSession() {
  const saved = readStaffSession("admin");
  if (!saved) return;
  try {
    const verified = await validateStaffSession("admin", saved);
    showAdminDashboard({ ...saved, ...verified });
  } catch {
    showAdminLogin("Your daily session expired. Please sign in again.");
  }
}

$("admin-login-btn")?.addEventListener("click", tryLogin);
$("admin-username")?.addEventListener("keydown", e => { if (e.key === "Enter") tryLogin(); });
$("admin-password")?.addEventListener("keydown", e => { if (e.key === "Enter") tryLogin(); });

$("admin-forgot-link")?.addEventListener("click", () => {
  ["admin-username", "admin-password", "admin-login-btn", "admin-login-error"].forEach(id => {
    $(id).hidden = true;
  });
  $("admin-forgot-link").hidden = true;
  $("admin-forgot-form").hidden = false;
  $("admin-forgot-status").textContent = "";
});
$("admin-forgot-back")?.addEventListener("click", () => {
  $("admin-forgot-form").hidden = true;
  $("admin-forgot-status").textContent = "";
  ["admin-username", "admin-password", "admin-login-btn", "admin-login-error", "admin-forgot-link"].forEach(id => {
    $(id).hidden = false;
  });
});
$("admin-forgot-form")?.addEventListener("submit", async event => {
  event.preventDefault();
  const status = $("admin-forgot-status");
  const button = $("admin-forgot-form").querySelector('button[type="submit"]');
  button.disabled = true;
  status.textContent = "";
  try {
    const response = await fetch(`${BASE}/auth/password/forgot`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        account_type: "admin",
        email: $("admin-forgot-email").value.trim(),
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

$("admin-logout-btn")?.addEventListener("click", async () => {
  const token = adminSession?.token || "";
  clearStaffSession("admin");
  if (token) fetch(`${BASE}/auth/logout`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }), keepalive: true,
  }).catch(() => {});
  adminSession = null;
  selectedPatientId = null;
  $("admin-dashboard").style.display = "none";
  $("admin-login").style.display = "flex";
  $("admin-username").value = "";
  $("admin-password").value = "";
});

window.addEventListener("nv-staff-firebase-login", event => {
  if (event.detail?.role === "admin") showAdminDashboard(event.detail);
});

// ── Dashboard stats (total patients / new registrations today) ────────────
async function loadStats() {
  try {
    const s = await adminReq("/admin/stats");
    $("stat-total").textContent = s.total_patients;
    $("stat-today").textContent = s.today_registrations;
    $("stat-today-pill")?.classList.toggle("has-new", s.today_registrations > 0);
  } catch (e) {
    // Non-critical — just leave the placeholders if this fails.
  }
}

// ── Patient list ─────────────────────────────────────────────────────────
async function loadPatients() {
  const container = $("admin-patients-container");
  container.innerHTML = `<p class="admin-muted">Loading...</p>`;
  try {
    const patients = await adminReq("/admin/patients");
    patientsCache = patients;
    populatePatientSelects();
    if (!$('[data-view="search"]')?.hidden) renderSearchResults($("admin-patient-search")?.value || "");
    if (!patients.length) {
      container.innerHTML = `<p class="admin-muted">No patients registered yet.</p>`;
      return;
    }
    container.innerHTML = "";
    patients.forEach(p => {
      const row = document.createElement("div");
      row.className = "admin-patient-row" + (p.id === selectedPatientId ? " active" : "");
      row.innerHTML = `
        <div class="name">${escapeHtml(p.child_name)} <span class="admin-muted">#${p.id}</span></div>
        <div class="meta">${p.child_age_years ?? "—"} yrs · ${escapeHtml(p.child_sex || "—")} · ${escapeHtml(p.guardian_name || "—")}</div>
        <div class="meta">📞 ${escapeHtml(p.phone || "—")}</div>
        <span class="module-badge">Module ${p.current_module}/6</span>
      `;
      row.addEventListener("click", () => selectPatient(p.id));
      container.appendChild(row);
    });
  } catch (e) {
    container.innerHTML = `<p class="admin-error">⚠️ ${escapeHtml(e.message)}</p>`;
  }
}

function renderSearchResults(query = "") {
  const resultsEl = $("admin-search-results");
  const countEl = $("admin-search-count");
  if (!resultsEl || !countEl) return;
  const needle = query.trim().toLowerCase();
  const matches = patientsCache.filter(patient => {
    const name = String(patient.child_name || "").toLowerCase();
    return !needle || name.includes(needle) || String(patient.id) === needle || String(patient.id).includes(needle);
  });
  countEl.textContent = `${matches.length} patient${matches.length === 1 ? "" : "s"}`;
  if (!matches.length) {
    resultsEl.innerHTML = `<div class="search-empty"><span>⌕</span><strong>No matching patients</strong><p>Try a different name or registration ID.</p></div>`;
    return;
  }
  resultsEl.innerHTML = matches.map(patient => `
    <button class="search-result" data-patient-id="${patient.id}">
      <span class="search-avatar">${escapeHtml((patient.child_name || "P").charAt(0).toUpperCase())}</span>
      <span><strong>${escapeHtml(patient.child_name || "Unnamed patient")}</strong><small>ID #${patient.id} · ${escapeHtml(patient.child_sex || "—")} · ${patient.child_age_years ?? "—"} yrs</small></span><b>View record →</b>
    </button>`).join("");
  resultsEl.querySelectorAll("[data-patient-id]").forEach(result => result.addEventListener("click", () => {
    selectPatient(Number(result.dataset.patientId));
    activateAdminView("overview");
  }));
}

function activateAdminView(viewName) {
  document.querySelectorAll(".sidebar-link[data-admin-view]").forEach(link => link.classList.toggle("active", link.dataset.adminView === viewName));
  document.querySelectorAll(".admin-view").forEach(view => { view.hidden = view.dataset.view !== viewName; });
  if (viewName === "search") renderSearchResults($("admin-patient-search")?.value || "");
  if (viewName === "appointments") loadVideoSessions();
  if (viewName === "models") {
    populateModelOptions();
    loadModelInfo();
    if ($("model-patient")?.value) loadModelPatient(Number($("model-patient").value));
  }
  if (viewName === "prescriptions" && selectedPatientId) loadPrescriptions(selectedPatientId);
  if (viewName === "notifications") loadNotifications();
  if (viewName === "settings") loadSettingsStatus();
}

document.querySelectorAll("[data-admin-view]").forEach(link => link.addEventListener("click", () => activateAdminView(link.dataset.adminView)));
$("admin-patient-search")?.addEventListener("input", event => renderSearchResults(event.target.value));
$("admin-clear-search")?.addEventListener("click", () => { $("admin-patient-search").value = ""; renderSearchResults(); $("admin-patient-search").focus(); });
$("admin-global-search")?.addEventListener("input", event => {
  activateAdminView("search");
  $("admin-patient-search").value = event.target.value;
  renderSearchResults(event.target.value);
});
$("admin-global-search")?.addEventListener("keydown", event => {
  if (event.key === "Enter") { activateAdminView("search"); $("admin-patient-search").focus(); }
});

function populatePatientSelects() {
  const selectIds = ["admin-video-patient", "model-patient", "prescription-patient", "report-patient", "billing-patient"];
  selectIds.forEach(id => {
    const select = $(id);
    if (!select) return;
    const currentValue = id === "admin-video-patient" ? select.value : (selectedPatientId || select.value);
    select.innerHTML = `<option value="">Select a patient...</option>` + patientsCache.map(patient =>
      `<option value="${patient.id}">${escapeHtml(patient.child_name || "Unnamed patient")} (#${patient.id})</option>`).join("");
    if (currentValue && patientsCache.some(patient => String(patient.id) === String(currentValue))) select.value = currentValue;
  });
  syncPatientControls(selectedPatientId);
}

function syncPatientControls(patientId) {
  ["model-patient", "prescription-patient", "report-patient", "billing-patient"].forEach(id => {
    const select = $(id);
    if (select && patientId && patientsCache.some(patient => String(patient.id) === String(patientId))) select.value = String(patientId);
  });
  updateReportControls();
}

function updateReportControls() {
  const patientId = Number($("report-patient")?.value);
  ["report-checkup-generate-btn", "report-registration-btn", "report-exam-btn", "report-gaze-btn", "report-share-btn"].forEach(id => {
    const button = $(id);
    if (button) button.disabled = !patientId;
  });
  if (patientId) loadPatientFiles(patientId);
}

["model-patient", "prescription-patient", "report-patient", "billing-patient", "admin-video-patient"].forEach(id => {
  $(id)?.addEventListener("change", event => {
    const patientId = Number(event.target.value) || null;
    if (patientId) {
      selectedPatientId = patientId;
      if (id === "model-patient") loadModelPatient(patientId);
      if (id === "prescription-patient") loadPrescriptions(patientId);
      if (id === "report-patient") updateReportControls();
    } else if (id === "model-patient") {
      modelPatientRequestId += 1;
      modelPatientRecord = null;
      $("model-record-file").innerHTML = `<option value="">Select patient first...</option>`;
      $("model-record-file").disabled = true;
      $("model-image-file").value = "";
      $("model-image-file").disabled = true;
      $("model-record-summary").innerHTML = `<p class="admin-muted">Choose a patient to load their record.</p>`;
      $("model-result-panel").hidden = true;
      updateModelRunReady();
    } else if (id === "prescription-patient") {
      $("prescription-list-caption").textContent = "Select a patient to review medication records.";
      $("prescription-list").innerHTML = `<p class="admin-muted">No patient selected.</p>`;
    }
  });
});

$("model-choice")?.addEventListener("change", () => {
  const selected = MODEL_CATALOG[$("model-choice").value];
  const info = $("model-info");
  if (!selected) {
    info.innerHTML = `<p class="admin-muted">Select a model to view input requirements.</p>`;
    updateModelRunReady();
    return;
  }
  info.innerHTML = `<strong>${escapeHtml(selected.category)}</strong><span>Patient data required · ${selected.inputType === "image" ? "JPEG or PNG" : "record data"}</span><small>Output is advisory decision support. Review against the clinical record.</small>`;
  loadModelInfo();
  updateModelRunReady();
});

$("model-record-file")?.addEventListener("change", () => {
  if ($("model-record-file").value) $("model-image-file").value = "";
  updateModelRunReady();
});
$("model-image-file")?.addEventListener("change", () => {
  if ($("model-image-file").files?.length) $("model-record-file").value = "";
  updateModelRunReady();
});
document.querySelectorAll("[data-model-eye]").forEach(button => button.addEventListener("click", () => {
  document.querySelectorAll("[data-model-eye]").forEach(option => option.classList.toggle("active", option === button));
  selectedModelEye = button.dataset.modelEye;
}));

function populateModelOptions() {
  const select = $("model-choice");
  if (!select) return;
  const current = select.value;
  select.innerHTML = `<option value="">Select a model...</option>` + Object.entries(MODEL_CATALOG).map(([id, model]) =>
    `<option value="${id}">${escapeHtml(model.name)}</option>`).join("");
  if (current && MODEL_CATALOG[current]) select.value = current;
}

async function loadModelInfo() {
  const status = $("model-status");
  const modelId = $("model-choice")?.value;
  const model = MODEL_CATALOG[modelId];
  if (!status || !model) { updateModelRunReady(); return; }
  try {
    const info = await adminReq(model.infoEndpoint);
    $("model-info").innerHTML = `<strong>${escapeHtml(model.category)} · ${escapeHtml(info.version || "")}</strong><span>${escapeHtml(info.architecture || "")} · ${escapeHtml(info.input_size || "")}</span><small>${(info.classes || []).map(item => `${escapeHtml(item.name)} (${escapeHtml(item.risk)})`).join(" · ")}</small>`;
  } catch (error) {
    $("model-info").innerHTML = `<p class="admin-error">Model details unavailable: ${escapeHtml(error.message)}</p>`;
  }
}

async function loadModelPatient(patientId) {
  const requestId = ++modelPatientRequestId;
  const summary = $("model-record-summary");
  const fileSelect = $("model-record-file");
  const upload = $("model-image-file");
  modelPatientRecord = null;
  latestModelResult = null;
  $("model-record-file").value = "";
  $("model-image-file").value = "";
  $("model-result-panel").hidden = true;
  summary.innerHTML = `<p class="admin-muted">Loading patient record...</p>`;
  fileSelect.disabled = true;
  upload.disabled = true;
  fileSelect.innerHTML = `<option value="">Loading patient files...</option>`;
  try {
    const record = await adminReq(`/admin/patients/${patientId}`);
    if (requestId !== modelPatientRequestId) return;
    modelPatientRecord = record;
    const patient = record.patient || {};
    const history = record.clinical_history || {};
    const symptoms = record.symptoms || {};
    const images = (record.files || []).filter(file => {
      const kind = String(file.file_type || "").toLowerCase();
      const isIdentityFile = kind.includes("aadhaar") || kind.includes("identity");
      return !isIdentityFile && (/\.(jpe?g|png)$/i.test(file.file_name || "") || kind.includes("image"));
    });
    const relevantSymptoms = Object.entries(symptoms).filter(([, value]) => value).map(([key, value]) => `${key.replaceAll("_", " ")}: ${value}`).join(" · ");
    summary.innerHTML = `<div class="model-patient-facts"><strong>${escapeHtml(patient.child_name || "Unnamed patient")}</strong><span>#${patient.id} · ${patient.child_age_years ?? "—"} yrs · ${escapeHtml(patient.child_sex || "—")}</span><p><b>Chief concern:</b> ${escapeHtml(history.chief_complaint || "Not recorded")}</p><p><b>Symptoms:</b> ${escapeHtml(relevantSymptoms || "Not recorded")}</p></div>`;
    fileSelect.innerHTML = `<option value="">${images.length ? "Choose an image from this record..." : "No image files in patient record"}</option>` + images.map(file => `<option value="${file.id}">${escapeHtml(file.file_name)} · ${escapeHtml(file.file_type || "file")}</option>`).join("");
    fileSelect.disabled = images.length === 0;
    upload.disabled = false;
  } catch (error) {
    if (requestId !== modelPatientRequestId) return;
    summary.innerHTML = `<p class="admin-error">Could not load patient record: ${escapeHtml(error.message)}</p>`;
    fileSelect.innerHTML = `<option value="">Patient record unavailable</option>`;
  }
  updateModelRunReady();
}

function updateModelRunReady() {
  const modelSelected = Boolean($("model-choice")?.value && MODEL_CATALOG[$("model-choice").value]);
  const patientSelected = Boolean($("model-patient")?.value && modelPatientRecord);
  const imageSelected = Boolean($("model-record-file")?.value || $("model-image-file")?.files?.length);
  const button = $("model-run-btn");
  if (!button) return;
  button.disabled = !(modelSelected && patientSelected && imageSelected);
  if (!modelSelected) button.textContent = "Select an AI model";
  else if (!patientSelected) button.textContent = "Select a patient";
  else if (!imageSelected) button.textContent = "Select patient data";
  else button.textContent = "Run prediction";
}

async function getSelectedModelImage() {
  const uploaded = $("model-image-file").files?.[0];
  if (uploaded) return uploaded;
  const fileId = $("model-record-file").value;
  const item = (modelPatientRecord?.files || []).find(file => String(file.id) === String(fileId));
  if (!fileId || !item) throw new Error("Choose a patient image or upload one.");
  const response = await fetch(`${BASE}/files/${fileId}/download`, { headers: adminAuthHeaders() });
  if (!response.ok) throw new Error(`Could not load patient image (HTTP ${response.status}).`);
  const blob = await response.blob();
  const type = /\.png$/i.test(item.file_name || "") ? "image/png" : "image/jpeg";
  return new File([blob], item.file_name || "patient-image.jpg", { type });
}

$("model-run-btn")?.addEventListener("click", async () => {
  const model = MODEL_CATALOG[$("model-choice").value];
  const patientId = Number($("model-patient").value);
  const patient = modelPatientRecord?.patient;
  const status = $("model-status");
  if (!model || !patientId || !patient) { status.textContent = "Select a model and patient first."; return; }
  const button = $("model-run-btn");
  button.disabled = true;
  status.textContent = "Running prediction...";
  try {
    const image = await getSelectedModelImage();
    const form = new FormData();
    form.append("file", image);
    form.append(model.patientField, String(patientId));
    if (model.eyeField && selectedModelEye) form.append(model.eyeField, selectedModelEye);
    const response = await fetch(`${BASE}${model.endpoint}`, { method: "POST", headers: adminAuthHeaders(), body: form });
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      try { message = (await response.json()).detail || message; } catch {}
      throw new Error(message);
    }
    latestModelResult = { modelId: $("model-choice").value, patientId, patient, result: await response.json() };
    renderModelResult(latestModelResult);
    status.textContent = "Prediction complete. Result saved to the patient's exam record.";
    status.className = "billing-success";
  } catch (error) {
    status.textContent = error.message;
    status.className = "admin-error";
  } finally { updateModelRunReady(); }
});

function renderModelResult(outcome) {
  const result = outcome.result;
  const panel = $("model-result-panel");
  const label = String(result.label || "Prediction complete");
  const risk = String(result.risk || "Review result");
  $("model-result-title").textContent = label;
  $("model-result-risk").textContent = risk;
  $("model-result-content").innerHTML = `<div class="model-result-metrics"><div><span>Model</span><strong>${escapeHtml(MODEL_CATALOG[outcome.modelId]?.name || outcome.modelId)}</strong></div><div><span>Patient</span><strong>${escapeHtml(outcome.patient.child_name || "Patient")} · #${outcome.patientId}</strong></div><div><span>Confidence</span><strong>${escapeHtml(String(result.confidence_pct ?? "—"))}${result.confidence_pct === undefined ? "" : "%"}</strong></div><div><span>Eye</span><strong>${escapeHtml(selectedModelEye || "Not specified")}</strong></div></div><p class="model-result-disclaimer">This is an AI-assisted screening result, not a diagnosis. Interpret with the patient's clinical assessment.</p>`;
  panel.hidden = false;
}

$("model-view-result-btn")?.addEventListener("click", () => $("model-result-panel")?.scrollIntoView({ behavior: "smooth", block: "start" }));
$("model-view-record-btn")?.addEventListener("click", async () => {
  if (!latestModelResult) return;
  await selectPatient(latestModelResult.patientId);
  activateAdminView("overview");
  $("admin-patient-detail")?.scrollIntoView({ behavior: "smooth", block: "start" });
});
$("model-download-report-btn")?.addEventListener("click", async () => {
  if (!latestModelResult) return;
  const status = $("model-report-status");
  status.textContent = "Preparing examination report...";
  try {
    const blob = await fetchReport(latestModelResult.patientId, MODEL_CATALOG[latestModelResult.modelId].reportType);
    saveBlob(blob, `exam_report_${latestModelResult.patientId}.pdf`);
    status.textContent = "Examination report downloaded.";
  } catch (error) { status.textContent = error.message; status.className = "admin-error"; }
});
$("model-share-report-btn")?.addEventListener("click", async () => {
  if (!latestModelResult) return;
  const { patientId, patient, modelId } = latestModelResult;
  const status = $("model-report-status");
  status.textContent = "Preparing report for sharing...";
  try {
    const blob = await fetchReport(patientId, MODEL_CATALOG[modelId].reportType);
    const file = new File([blob], `exam_report_${patientId}.pdf`, { type: "application/pdf" });
    if (navigator.share && navigator.canShare?.({ files: [file] })) {
      await navigator.share({ title: "AI screening report", text: `NeuroVista report for ${patient.child_name || "patient"}.`, files: [file] });
      status.textContent = "Report shared using the device share sheet.";
    } else {
      saveBlob(blob, file.name);
      const digits = String(patient.phone || "").replace(/\D/g, "");
      const whatsappPhone = digits.length === 10 ? `91${digits}` : digits;
      if (whatsappPhone) {
        window.open(`https://wa.me/${whatsappPhone}?text=${encodeURIComponent(`NeuroVista AI screening report for ${patient.child_name || "you"}. Please see the attached PDF.`)}`, "_blank", "noopener");
        status.textContent = "Report downloaded and WhatsApp draft opened. Attach the PDF before sending.";
      } else status.textContent = "Report downloaded. No patient phone number is available for a share draft.";
    }
  } catch (error) {
    status.textContent = error.name === "AbortError" ? "Sharing cancelled." : error.message;
    status.className = error.name === "AbortError" ? "admin-muted" : "admin-error";
  }
});

async function loadPrescriptions(patientId) {
  const list = $("prescription-list");
  const patient = patientsCache.find(item => item.id === patientId);
  $("prescription-list-caption").textContent = patient ? `${patient.child_name} · Patient #${patient.id}` : `Patient #${patientId}`;
  list.innerHTML = `<p class="admin-muted">Loading prescriptions...</p>`;
  try {
    const result = await adminReq(`/medications/${patientId}?active_only=false`);
    const medications = result.medications || [];
    list.innerHTML = medications.length ? medications.map(medication => `
      <article class="prescription-row ${medication.active ? "" : "inactive"}">
        <div><strong>${escapeHtml(medication.drug_name)}</strong><span>${escapeHtml(medication.dosage || "Dose not specified")} · ${escapeHtml(medication.frequency)}</span><small>${escapeHtml(medication.start_date || "")} ${medication.end_date ? `to ${escapeHtml(medication.end_date)}` : "· ongoing"}</small></div>
        ${medication.active ? `<button class="admin-btn-ghost small" data-stop-medication="${medication.id}" type="button">Stop</button>` : `<span class="integration-state">STOPPED</span>`}
      </article>`).join("") : `<p class="admin-muted">No prescriptions recorded for this patient.</p>`;
    list.querySelectorAll("[data-stop-medication]").forEach(button => button.addEventListener("click", async () => {
      button.disabled = true;
      try { await adminReq(`/medications/${button.dataset.stopMedication}/stop`, { method: "POST" }); await loadPrescriptions(patientId); }
      catch (error) { button.disabled = false; list.insertAdjacentHTML("afterbegin", `<p class="admin-error">${escapeHtml(error.message)}</p>`); }
    }));
  } catch (error) { list.innerHTML = `<p class="admin-error">${escapeHtml(error.message)}</p>`; }
}

$("prescription-form")?.addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const status = $("prescription-status");
  const patientId = Number($("prescription-patient").value);
  if (!patientId) { status.textContent = "Select a patient first."; status.className = "admin-error"; return; }
  const payload = Object.fromEntries(new FormData(form).entries());
  payload.patient_id = patientId;
  payload.times_per_day = Number(payload.times_per_day);
  payload.end_date = payload.end_date || null;
  status.textContent = "Saving prescription...";
  status.className = "admin-muted";
  try {
    await adminReq("/medications", { method: "POST", body: JSON.stringify(payload) });
    status.textContent = "Prescription saved. Medication reminders have been scheduled.";
    status.className = "billing-success";
    form.reset();
    $("prescription-start").value = new Date().toISOString().slice(0, 10);
    $("prescription-times").value = "1";
    $("prescription-patient").value = String(patientId);
    await loadPrescriptions(patientId);
  } catch (error) { status.textContent = error.message; status.className = "admin-error"; }
});

function reportPath(patientId, reportType) {
  const suffix = { registration: "registration", exam: "exam", gaze: "gaze" }[reportType];
  return `${BASE}/admin/patients/${patientId}/report/${suffix}`;
}

async function fetchReport(patientId, reportType) {
  const response = await fetch(reportPath(patientId, reportType), { headers: adminAuthHeaders() });
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try { message = (await response.json()).detail || message; } catch {}
    throw new Error(message);
  }
  return response.blob();
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function downloadReport(reportType) {
  const patientId = Number($("report-patient").value);
  if (!patientId) return;
  const status = $("report-status");
  status.textContent = "Preparing report...";
  try {
    const blob = await fetchReport(patientId, reportType);
    saveBlob(blob, `${reportType}_report_${patientId}.pdf`);
    status.textContent = `${reportType[0].toUpperCase()}${reportType.slice(1)} report downloaded.`;
  } catch (error) { status.textContent = error.message; status.className = "admin-error"; }
}

$("report-registration-btn")?.addEventListener("click", () => downloadReport("registration"));
$("report-exam-btn")?.addEventListener("click", () => downloadReport("exam"));
$("report-gaze-btn")?.addEventListener("click", () => downloadReport("gaze"));
$("report-patient")?.addEventListener("change", updateReportControls);

$("report-checkup-generate-btn")?.addEventListener("click", async event => {
  const patientId = Number($("report-patient").value);
  if (!patientId) return;
  const button = event.currentTarget;
  const status = $("report-status");
  button.disabled = true;
  status.className = "admin-muted";
  status.textContent = "Generating and saving the full checkup report...";
  try {
    const report = await adminReq(`/admin/patients/${patientId}/report/checkup`, { method: "POST" });
    const response = await fetch(
      `${BASE}/admin/patients/${patientId}/report/checkup/${report.file_id}`,
      { headers: adminAuthHeaders() },
    );
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      try { message = (await response.json()).detail || message; } catch {}
      throw new Error(message);
    }
    saveBlob(await response.blob(), report.file_name);
    status.textContent = "Full checkup report generated, saved to Patient files, and downloaded.";
    await loadPatientFiles(patientId);
  } catch (error) {
    status.textContent = error.message;
    status.className = "admin-error";
  } finally {
    button.disabled = false;
  }
});

async function viewCheckupReport(patientId, fileId) {
  const previewWindow = window.open("about:blank", "_blank");
  if (!previewWindow) throw new Error("Allow pop-ups to view the checkup report.");
  try {
    const response = await fetch(
      `${BASE}/admin/patients/${patientId}/report/checkup/${fileId}?inline=true`,
      { headers: adminAuthHeaders() },
    );
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      try { message = (await response.json()).detail || message; } catch {}
      throw new Error(message);
    }
    const url = URL.createObjectURL(await response.blob());
    previewWindow.location.href = url;
    window.setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) {
    previewWindow.close();
    throw error;
  }
}

async function octImageBlob(patientId, fileId, inline) {
  const query = inline ? "?inline=true" : "";
  const response = await fetch(
    `${BASE}/admin/patients/${patientId}/oct/${fileId}${query}`,
    { headers: adminAuthHeaders() },
  );
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try { message = (await response.json()).detail || message; } catch {}
    throw new Error(message);
  }
  return response.blob();
}

async function viewOctImage(patientId, fileId) {
  const cached =
    octAnalysisCache.get(`${patientId}:${fileId}`) ||
    octAnalysisCache.get(`${patientId}:latest`) ||
    (latestOctReportContext && Number(latestOctReportContext.patientId) === Number(patientId)
      ? latestOctReportContext
      : null);

  const previewWindow = window.open("about:blank", "_blank");
  if (!previewWindow) throw new Error("Allow pop-ups to view the OCT image.");

  try {
    const blob = await octImageBlob(patientId, fileId, true);
    const rawUrl = URL.createObjectURL(blob);
    window.setTimeout(() => URL.revokeObjectURL(rawUrl), 60000);

    if (!cached) {
      previewWindow.location.href = rawUrl;
      return;
    }

    const reportHtml = renderOctReportHtml({
      ...cached,
      originalDataUrl: cached.originalDataUrl || rawUrl,
    });
    previewWindow.document.open();
    previewWindow.document.write(`<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"/><title>OCT Analysis Report</title><style>body{margin:0;padding:24px;background:#0f172a;color:#f8fafc;font-family:system-ui,-apple-system,sans-serif;}a{color:#38bdf8;font-size:13px;}</style></head><body><div style="max-width:960px;margin:0 auto;">${reportHtml}<p style="margin-top:14px;"><a href="${rawUrl}" target="_blank" rel="noopener">Open raw OCT image</a></p></div></body></html>`);
    previewWindow.document.close();
  } catch (error) {
    previewWindow.close();
    throw error;
  }
}


async function downloadOctImage(patientId, fileId) {
  const blob = await octImageBlob(patientId, fileId, false);
  const extension = blob.type === "image/png" ? "png" : "jpg";
  saveBlob(blob, `oct_${patientId}_${fileId}.${extension}`);
}

$("report-share-btn")?.addEventListener("click", async () => {
  const patientId = Number($("report-patient").value);
  const reportType = $("report-share-type").value;
  const patient = patientsCache.find(item => item.id === patientId);
  const status = $("report-status");
  if (!patientId || !patient) return;
  status.textContent = "Preparing report for sharing...";
  try {
    const blob = await fetchReport(patientId, reportType);
    const file = new File([blob], `${reportType}_report_${patientId}.pdf`, { type: "application/pdf" });
    if (navigator.share && navigator.canShare?.({ files: [file] })) {
      await navigator.share({ title: `${reportType} report`, text: `NeuroVista report for ${patient.child_name || "patient"}.`, files: [file] });
      status.textContent = "Report shared using the device share sheet.";
    } else {
      saveBlob(blob, file.name);
      const digits = String(patient.phone || "").replace(/\D/g, "");
      const whatsappPhone = digits.length === 10 ? `91${digits}` : digits;
      const message = `NeuroVista ${reportType} report for ${patient.child_name || "you"}. Please see the attached PDF.`;
      if (whatsappPhone) {
        window.open(`https://wa.me/${whatsappPhone}?text=${encodeURIComponent(message)}`, "_blank", "noopener");
        status.textContent = "PDF downloaded and WhatsApp draft opened. Attach the downloaded PDF before sending.";
      } else {
        status.textContent = "PDF downloaded. No patient phone number is available for a share draft.";
      }
    }
  } catch (error) {
    status.textContent = error.name === "AbortError" ? "Sharing cancelled." : error.message;
    status.className = error.name === "AbortError" ? "admin-muted" : "admin-error";
  }
});

async function loadPatientFiles(patientId) {
  const target = $("report-files");
  if (!target) return;
  target.innerHTML = `<p class="admin-muted">Loading patient files...</p>`;
  try {
    const record = await adminReq(`/admin/patients/${patientId}`);
    const files = record.files || [];
    target.innerHTML = files.length ? files.map(file => `
      <div class="admin-file-row"><span>${escapeHtml(file.file_name)} <small>${escapeHtml(file.file_type || "file")}</small></span><span class="admin-file-actions">${
        file.file_type === "oct_image"
          ? `<button class="admin-btn-ghost small" data-view-oct="${file.id}" type="button">View</button><button class="admin-btn-ghost small" data-download-oct="${file.id}" type="button">Download</button>`
          : `${file.file_type === "checkup_report" ? `<button class="admin-btn-ghost small" data-view-checkup-report="${file.id}" type="button">View</button>` : ""}<button class="admin-btn-ghost small" data-download-file="${file.id}" type="button">Download</button>`
      }</span></div>`).join("") : `<p class="admin-muted">No uploaded files for this patient.</p>`;
    target.querySelectorAll("[data-view-checkup-report]").forEach(button => button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await viewCheckupReport(patientId, button.dataset.viewCheckupReport);
      } catch (error) {
        target.insertAdjacentHTML("afterbegin", `<p class="admin-error">${escapeHtml(error.message)}</p>`);
      } finally { button.disabled = false; }
    }));
    target.querySelectorAll("[data-view-oct]").forEach(button => button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await viewOctImage(patientId, button.dataset.viewOct);
      } catch (error) {
        target.insertAdjacentHTML("afterbegin", `<p class="admin-error">${escapeHtml(error.message)}</p>`);
      } finally { button.disabled = false; }
    }));
    target.querySelectorAll("[data-download-oct]").forEach(button => button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await downloadOctImage(patientId, button.dataset.downloadOct);
      } catch (error) {
        target.insertAdjacentHTML("afterbegin", `<p class="admin-error">${escapeHtml(error.message)}</p>`);
      } finally { button.disabled = false; }
    }));
    target.querySelectorAll("[data-download-file]").forEach(button => button.addEventListener("click", async () => {
      try {
        const response = await fetch(`${BASE}/files/${button.dataset.downloadFile}/download`, { headers: adminAuthHeaders() });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const disposition = response.headers.get("Content-Disposition") || "";
        const filename = disposition.match(/filename="?([^";]+)"?/)?.[1] || `patient_file_${button.dataset.downloadFile}`;
        saveBlob(await response.blob(), filename);
      } catch (error) { target.insertAdjacentHTML("afterbegin", `<p class="admin-error">${escapeHtml(error.message)}</p>`); }
    }));
  } catch (error) { target.innerHTML = `<p class="admin-error">${escapeHtml(error.message)}</p>`; }
}

async function loadNotifications() {
  const escalationTarget = $("notification-escalations");
  const eventTarget = $("notification-events");
  if (!escalationTarget || !eventTarget) return;
  escalationTarget.innerHTML = `<p class="admin-muted">Loading escalations...</p>`;
  eventTarget.innerHTML = `<p class="admin-muted">Loading activity...</p>`;
  const [escalationResult, eventResult] = await Promise.allSettled([
    adminReq("/handoff?status=open"), adminReq("/orchestrator/events?limit=30"),
  ]);
  if (escalationResult.status === "fulfilled") {
    const items = escalationResult.value || [];
    escalationTarget.innerHTML = items.length ? items.map(item => `
      <article class="notification-row"><div class="notification-row-head"><span class="integration-state ${item.tier === "emergency" ? "critical" : ""}">${escapeHtml(item.tier || "handoff")}</span><small>${escapeHtml(item.created_at || "")}</small></div><strong>${escapeHtml(item.reason || "Clinical review requested")}</strong><p>${escapeHtml(item.context || `Patient #${item.patient_id || "—"}`)}</p><div class="notification-actions"><button class="admin-btn-ghost small" data-escalation-action="acknowledge" data-escalation-id="${item.id}">Acknowledge</button><button class="admin-btn-primary small" data-escalation-action="resolve" data-escalation-id="${item.id}">Resolve</button></div></article>`).join("") : `<p class="admin-muted">No open patient escalations.</p>`;
    escalationTarget.querySelectorAll("[data-escalation-action]").forEach(button => button.addEventListener("click", async () => {
      button.disabled = true;
      try { await adminReq(`/handoff/${button.dataset.escalationId}/${button.dataset.escalationAction}`, { method: "POST" }); await loadNotifications(); }
      catch (error) { button.disabled = false; escalationTarget.insertAdjacentHTML("afterbegin", `<p class="admin-error">${escapeHtml(error.message)}</p>`); }
    }));
  } else escalationTarget.innerHTML = `<p class="admin-error">${escapeHtml(escalationResult.reason.message)}</p>`;
  if (eventResult.status === "fulfilled") {
    const events = eventResult.value.events || [];
    eventTarget.innerHTML = events.length ? events.map(item => `<article class="activity-row"><span class="activity-dot"></span><div><strong>${escapeHtml(String(item.event_type || item.event || "Workflow event").replaceAll("_", " "))}</strong><small>Patient #${escapeHtml(String(item.patient_id || "—"))} · ${escapeHtml(item.created_at || "")}</small></div><span class="activity-status">${escapeHtml(item.status || item.outcome || "Logged")}</span></article>`).join("") : `<p class="admin-muted">No recent workflow events.</p>`;
  } else eventTarget.innerHTML = `<p class="admin-error">${escapeHtml(eventResult.reason.message)}</p>`;
}

$("notification-refresh-btn")?.addEventListener("click", loadNotifications);
$("run-reminders-btn")?.addEventListener("click", async event => {
  const button = event.currentTarget;
  const status = $("reminders-status");
  button.disabled = true;
  status.textContent = "Processing due reminders...";
  try {
    const result = await adminReq("/reminders/run", { method: "POST" });
    status.textContent = `Checked ${result.checked}; sent ${result.sent}; failed ${result.failed}.`;
  } catch (error) { status.textContent = error.message; status.className = "admin-error"; }
  finally { button.disabled = false; }
});

async function loadSettingsStatus() {
  const target = $("settings-health");
  if (!target) return;
  target.innerHTML = `<p class="admin-muted">Checking services...</p>`;
  const [health, model] = await Promise.allSettled([adminReq("/orchestrator/health"), adminReq("/papilledema/info")]);
  const statusLine = (label, result, detail = "") => `<div class="service-status-row"><span><i class="${result.status === "fulfilled" ? "online" : "offline"}"></i>${label}</span><strong>${result.status === "fulfilled" ? "Available" : "Unavailable"}</strong>${detail ? `<small>${escapeHtml(detail)}</small>` : ""}</div>`;
  const modelName = model.status === "fulfilled" ? model.value.name : "";
  target.innerHTML = statusLine("Orchestrator", health) + statusLine("Papilledema model", model, modelName);
}
$("settings-refresh-btn")?.addEventListener("click", loadSettingsStatus);
$("settings-dark-btn")?.addEventListener("click", () => applyAdminTheme("dark"));
$("settings-light-btn")?.addEventListener("click", () => applyAdminTheme("light"));

$("billing-save-btn")?.addEventListener("click", () => {
  const patientId = Number($("billing-patient").value);
  const patient = patientsCache.find(item => item.id === patientId);
  const amount = $("billing-amount").value.trim();
  const status = $("billing-status");
  if (!patient || !amount) { status.textContent = "Select a patient and enter an amount."; status.className = "admin-error"; return; }
  billingEntryCount += 1;
  $("billing-entry-count").textContent = billingEntryCount;
  status.className = "billing-success";
  status.textContent = `Entry prepared for ${patient.child_name}. Billing is not connected to a server endpoint; this entry is not persisted.`;
});

document.querySelectorAll("[data-payment-mode]").forEach(button => button.addEventListener("click", () => {
  document.querySelectorAll("[data-payment-mode]").forEach(mode => mode.classList.toggle("active", mode === button));
  $("billing-mode-display").textContent = button.dataset.paymentMode;
}));
function formatVideoTime(value) {
  return new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}
async function loadVideoSessions() {
  const list = $("admin-video-sessions");
  const select = $("admin-video-patient");
  if (!list || !select) return;
  select.innerHTML = `<option value="">Select patient...</option>` + patientsCache.map(p => `<option value="${p.id}">${escapeHtml(p.child_name)} (#${p.id})</option>`).join("");
  try {
    const sessions = await adminReq("/admin/video-sessions");
    list.innerHTML = sessions.length ? sessions.map(session => `<div class="video-session-row"><span class="video-session-dot"></span><div><strong>${escapeHtml(session.child_name || `Patient #${session.patient_id}`)}</strong><small>${formatVideoTime(session.scheduled_at)} · 30 minutes</small></div><a href="${escapeHtml(session.meeting_url)}" target="_blank" rel="noopener">Join call ↗</a></div>`).join("") : `<p class="admin-muted">No video sessions scheduled.</p>`;
  } catch (e) { list.innerHTML = `<p class="admin-error">${escapeHtml(e.message)}</p>`; }
}

$("admin-video-schedule-btn")?.addEventListener("click", async () => {
  const patientId = Number($("admin-video-patient").value);
  const requestedAt = $("admin-video-time").value;
  const status = $("admin-video-status");
  if (!patientId || !requestedAt) { status.textContent = "Select a patient and requested time."; status.className = "admin-error"; return; }
  status.textContent = "Scheduling...";
  try {
    const session = await adminReq("/admin/video-sessions", { method: "POST", body: JSON.stringify({ patient_id: patientId, requested_at: new Date(requestedAt).toISOString() }) });
    status.className = "billing-success";
    status.innerHTML = `Booked for <strong>${formatVideoTime(session.scheduled_at)}</strong>${session.scheduled_at !== new Date(requestedAt).toISOString() ? " (next available slot)" : ""}`;
    await loadVideoSessions();
  } catch (e) { status.textContent = e.message; status.className = "admin-error"; }
});

$("admin-refresh-btn")?.addEventListener("click", () => { loadStats(); loadPatients(); });

// Future care modules are intentionally visible now so the panel can grow
// without changing its navigation pattern later.
document.querySelectorAll("[data-future]").forEach(button => {
  button.addEventListener("click", () => {
    const existing = document.querySelector(".admin-future-toast");
    existing?.remove();
    const toast = document.createElement("div");
    toast.className = "admin-future-toast";
    toast.innerHTML = `<strong>Module ready for integration</strong><span>${escapeHtml(button.dataset.future)}</span>`;
    document.body.appendChild(toast);
    window.setTimeout(() => toast.remove(), 3200);
  });
});

// ── Patient detail ───────────────────────────────────────────────────────
let editingRegistration = false;
let editingHistory = false;
let editingSymptoms = false;
let editingAppointment = false;

async function selectPatient(id) {
  selectedPatientId = id;
  editingRegistration = false;
  editingHistory = false;
  editingSymptoms = false;
  editingAppointment = false;
  loadPatients(); // re-render list to highlight the active row
  syncPatientControls(id);
  if (!$('[data-view="prescriptions"]')?.hidden) loadPrescriptions(id);

  const emptyEl = $("admin-detail-empty");
  const contentEl = $("admin-detail-content");
  emptyEl.style.display = "none";
  contentEl.style.display = "block";
  contentEl.innerHTML = `<p class="admin-muted">Loading record...</p>`;

  try {
    const record = await adminReq(`/admin/patients/${id}`);
    renderRecord(record);
  } catch (e) {
    contentEl.innerHTML = `<p class="admin-error">⚠️ ${escapeHtml(e.message)}</p>`;
  }
}

function kvGrid(obj, labels) {
  const rows = Object.entries(labels).map(([field, label]) => {
    const val = obj?.[field];
    const display = (val === null || val === undefined || val === "") ? "—" : escapeHtml(String(val));
    return `<div class="admin-kv"><span class="k">${label}:</span> <span class="v">${display}</span></div>`;
  });
  return `<div class="admin-kv-grid">${rows.join("")}</div>`;
}

// Builds a simple text-input edit form for a set of fields — used for the
// History/Symptoms/Appointment sections, which (unlike Registration) are
// free-form clinical answers, so a plain text box per field is enough.
function editForm(formId, data, labels) {
  const inputs = Object.entries(labels).map(([field, label]) => `
    <label>${label}<input type="text" name="${field}" value="${escapeHtml(data?.[field] ?? "")}"/></label>
  `).join("");
  return `
    <form id="${formId}" class="admin-edit-form">
      ${inputs}
      <div class="admin-edit-actions">
        <button type="submit" class="admin-btn-primary small">💾 Save Changes</button>
        <button type="button" class="admin-cancel-edit-btn admin-btn-ghost small">✖ Cancel</button>
      </div>
    </form>
  `;
}

// Saves every field in one of these forms by calling the section's PUT
// endpoint once per changed field (the backend takes one {field,value} at
// a time), then reloads the record so the view reflects the saved state.
async function saveFieldForm(form, endpointSuffix, patientId) {
  const payload = Object.fromEntries(new FormData(form).entries());
  const saveBtn = form.querySelector('button[type="submit"]');
  const original = saveBtn.textContent;
  saveBtn.textContent = "Saving..."; saveBtn.disabled = true;
  try {
    for (const [field, value] of Object.entries(payload)) {
      await adminReq(`/admin/patients/${patientId}/${endpointSuffix}`, {
        method: "PUT",
        body: JSON.stringify({ field, value }),
      });
    }
    return true;
  } catch (err) {
    alert(`Could not save changes: ${err.message}`);
    saveBtn.textContent = original; saveBtn.disabled = false;
    return false;
  }
}

function renderRecord(record) {
  const { patient, consent, clinical_history, symptoms, appointment, files } = record;
  const contentEl = $("admin-detail-content");
  const octImages = (files || []).filter(file => file.file_type === "oct_image");
  const otherFiles = (files || []).filter(file => file.file_type !== "oct_image");

  const consentYN = f => consent?.[f] ? "✅ Yes" : "❌ No";

  const registrationSectionHtml = editingRegistration ? `
    <div class="admin-record-section">
      <h4>👤 Registration <span class="admin-edit-badge">editing</span></h4>
      <form id="admin-edit-reg-form" class="admin-edit-form">
        <label>Child's Name<input type="text" name="child_name" value="${escapeHtml(patient.child_name || "")}" required/></label>
        <label>Date of Birth<input type="date" name="child_dob" value="${escapeHtml(patient.child_dob || "")}"/></label>
        <label>Sex
          <select name="child_sex">
            <option value="Male" ${patient.child_sex === "Male" ? "selected" : ""}>Male</option>
            <option value="Female" ${patient.child_sex === "Female" ? "selected" : ""}>Female</option>
            <option value="Other" ${patient.child_sex === "Other" ? "selected" : ""}>Other</option>
          </select>
        </label>
        <label>Guardian Name<input type="text" name="guardian_name" value="${escapeHtml(patient.guardian_name || "")}"/></label>
        <label>Guardian Relation<input type="text" name="guardian_relation" value="${escapeHtml(patient.guardian_relation || "")}"/></label>
        <label>Phone<input type="tel" name="phone" value="${escapeHtml(patient.phone || "")}"/></label>
        <label>Address<input type="text" name="address" value="${escapeHtml(patient.address || "")}"/></label>
        <div class="admin-edit-actions">
          <button type="submit" class="admin-btn-primary small">💾 Save Changes</button>
          <button type="button" id="admin-cancel-edit-btn" class="admin-btn-ghost small">✖ Cancel</button>
        </div>
      </form>
    </div>
  ` : `
    <div class="patient-dashboard-head">
      <div class="patient-avatar">${escapeHtml((patient.child_name || "P").charAt(0).toUpperCase())}</div>
      <div class="patient-dashboard-title"><p class="admin-kicker">PATIENT DASHBOARD · ID #${patient.id}</p><h2>${escapeHtml(patient.child_name || "Unnamed patient")}</h2><p>${patient.child_age_years ?? "—"} yrs · ${escapeHtml(patient.child_sex || "—")} · Guardian: ${escapeHtml(patient.guardian_name || "—")}</p></div>
      <button id="admin-edit-reg-btn" class="admin-btn-ghost small">✏️ Edit profile</button>
    </div>
    <div class="patient-quick-stats"><div><span>MODULE</span><strong>${patient.current_module || 0}/6</strong></div><div><span>PHONE</span><strong>${escapeHtml(patient.phone || "—")}</strong></div><div><span>LANGUAGE</span><strong>${escapeHtml(patient.language || "—")}</strong></div><div><span>REGISTERED</span><strong>${escapeHtml(patient.created_at || "—")}</strong></div></div>
    <div class="admin-record-section compact-registration">
      <h4>👤 Registration details</h4>
      ${kvGrid(patient, {
        child_name: "Child", child_age_years: "Age", child_dob: "DOB", child_sex: "Sex",
        guardian_name: "Guardian", guardian_relation: "Relation", phone: "Phone",
        address: "Address", language: "Language", created_at: "Registered On",
      })}
      <div style="margin-top:10px; display:flex; gap:8px; flex-wrap:wrap">
        <button id="admin-reg-pdf-btn" class="admin-btn-ghost small">📄 Registration PDF</button>
        <button id="admin-start-exam-btn" class="admin-btn-ghost small">🩺 Start Exam</button>
        <button id="admin-exam-pdf-btn" class="admin-btn-ghost small">📄 Exam Report PDF</button>
        <button id="admin-papilledema-btn" class="admin-btn-ghost small">🧠 Papilledema Screening</button>
      </div>
    </div>
  `;

  const HISTORY_LABELS = {
    chief_complaint: "Chief complaint", eye_affected: "Eye affected", since_when: "Since when",
    squint_type: "Constant/intermittent", frequency: "Frequency", birth_type: "Birth type",
    conception_type: "Conception", delivery_type: "Delivery", birth_weight: "Birth weight",
    milestone_delay: "Milestones", seizures: "Seizures", systemic_disease: "Systemic disease",
    systemic_surgery: "Systemic surgery", previous_glasses: "Previous glasses/surgery",
    immunisation_status: "Immunisation", maternal_antenatal_history: "Antenatal history",
    family_history: "Family history", consanguinity: "Consanguinity",
  };
  const SYMPTOM_LABELS = {
    eye_turn: "Eye turn", eye_rubbing: "Eye rubbing", headache: "Headache",
    photophobia: "Photophobia", nystagmus: "Nystagmus", ptosis: "Ptosis",
    head_tilt: "Head tilt", double_vision: "Double vision",
  };
  const APPOINTMENT_LABELS = {
    visit_type: "Visit type", preferred_datetime: "Preferred date/time", special_needs: "Special needs",
  };

  const historySectionHtml = clinical_history ? `
    <div class="admin-record-section">
      <h4>📖 History ${editingHistory ? '<span class="admin-edit-badge">editing</span>' : `<button id="admin-edit-history-btn" class="admin-btn-ghost small" style="margin-left:8px">✏️ Edit</button>`}</h4>
      ${editingHistory ? editForm("admin-edit-history-form", clinical_history, HISTORY_LABELS) : kvGrid(clinical_history, HISTORY_LABELS)}
    </div>` : "";

  const symptomsSectionHtml = symptoms ? `
    <div class="admin-record-section">
      <h4>🔍 Symptoms ${editingSymptoms ? '<span class="admin-edit-badge">editing</span>' : `<button id="admin-edit-symptoms-btn" class="admin-btn-ghost small" style="margin-left:8px">✏️ Edit</button>`}</h4>
      ${editingSymptoms ? editForm("admin-edit-symptoms-form", symptoms, SYMPTOM_LABELS) : kvGrid(symptoms, SYMPTOM_LABELS)}
    </div>` : "";

  const appointmentSectionHtml = appointment ? `
    <div class="admin-record-section">
      <h4>📅 Appointment ${editingAppointment ? '<span class="admin-edit-badge">editing</span>' : `<button id="admin-edit-appointment-btn" class="admin-btn-ghost small" style="margin-left:8px">✏️ Edit</button>`}</h4>
      ${editingAppointment ? editForm("admin-edit-appointment-form", appointment, APPOINTMENT_LABELS) : kvGrid(appointment, APPOINTMENT_LABELS)}
    </div>` : "";

  contentEl.innerHTML = `
    ${registrationSectionHtml}

    ${consent ? `
    <div class="admin-record-section">
      <h4>✅ Consent</h4>
      <div class="admin-kv-grid">
        <div class="admin-kv"><span class="k">Data:</span> <span class="v">${consentYN("data_consent")}</span></div>
        <div class="admin-kv"><span class="k">Photo:</span> <span class="v">${consentYN("photo_consent")}</span></div>
        <div class="admin-kv"><span class="k">Research:</span> <span class="v">${consentYN("research_consent")}</span></div>
      </div>
    </div>` : ""}

    ${historySectionHtml}
    ${symptomsSectionHtml}
    ${appointmentSectionHtml}

    <div class="admin-record-section">
      <div class="section-heading-row"><h4>🩻 OCT Images</h4><span class="ui-badge">${octImages.length} IMAGE${octImages.length === 1 ? "" : "S"}</span></div>
      <p class="section-helper">Upload OCT scans for this patient. These images can be viewed here and are included in the full checkup report.</p>
      ${octImages.length ? octImages.map(file => `
        <div class="admin-file-row"><span>${escapeHtml(file.file_name)}</span><span class="admin-file-actions"><button class="admin-btn-ghost small" data-view-oct="${file.id}" type="button">View</button><button class="admin-btn-ghost small" data-download-oct="${file.id}" type="button">Download</button></span></div>
      `).join("") : `<p class="admin-muted">No OCT images uploaded for this patient.</p>`}
      <div class="admin-report-upload">
        <input type="file" id="admin-oct-file" accept="image/jpeg,image/png,.jpg,.jpeg,.png"/>
        <button id="admin-oct-upload-btn" type="button">Upload OCT image</button>
      </div>
      <p id="admin-oct-status" class="admin-muted" role="status"></p>
    </div>

    <div class="admin-record-section gaze-section">
      <div class="section-heading-row"><h4>👁 9-Gaze Photos</h4><span class="ui-badge">UI READY</span></div>
      <p class="section-helper">Review the nine standard gaze positions. Upload integration can be connected later.</p>
      <div class="gaze-ui-grid">
        ${["Up-left", "Up", "Up-right", "Left", "Primary", "Right", "Down-left", "Down", "Down-right"].map((label, index) => `<button type="button" class="gaze-ui-cell ${index === 4 ? "primary" : ""}" data-gaze-slot="${label}"><span>${index === 4 ? "◎" : "＋"}</span><strong>${label}</strong><small>Select image</small></button>`).join("")}
      </div>
    </div>

    <div class="admin-record-section">
      <div class="section-heading-row"><h4>📎 Files & Reports</h4><span class="ui-badge">${otherFiles.length} FILE${otherFiles.length === 1 ? "" : "S"}</span></div>
      <p class="section-helper">Uploaded reports and images for this patient appear here.</p>
      ${otherFiles.length ? otherFiles.map(f => `
        <div class="admin-file-row">
          <span class="file-name"><span class="file-type-icon">${String(f.file_type || "").includes("image") ? "▧" : "▤"}</span>${escapeHtml(f.file_name)} <span class="admin-muted">(${escapeHtml(f.file_type)})</span></span><span class="file-ready">READY</span>
        </div>
      `).join("") : `<p class="admin-muted">No other files uploaded.</p>`}

      <div class="admin-report-upload">
        <input type="file" id="admin-report-file" accept=".pdf,.jpg,.jpeg,.png,.docx"/>
        <button id="admin-report-upload-btn">Upload selected file</button>
      </div>
      <p class="upload-hint">Select a PDF, image, or DOCX file before uploading.</p>
      <div id="admin-report-status" class="admin-muted" style="margin-top:6px"></div>
    </div>
  `;

  $("admin-edit-history-btn")?.addEventListener("click", () => { editingHistory = true; renderRecord(record); });
  $("admin-edit-symptoms-btn")?.addEventListener("click", () => { editingSymptoms = true; renderRecord(record); });
  $("admin-edit-appointment-btn")?.addEventListener("click", () => { editingAppointment = true; renderRecord(record); });

  $("admin-edit-history-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (await saveFieldForm(e.target, "history", patient.id)) { editingHistory = false; await selectPatient(patient.id); }
  });
  $("admin-edit-symptoms-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (await saveFieldForm(e.target, "symptoms", patient.id)) { editingSymptoms = false; await selectPatient(patient.id); }
  });
  $("admin-edit-appointment-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (await saveFieldForm(e.target, "appointment", patient.id)) { editingAppointment = false; await selectPatient(patient.id); }
  });
  // Shared cancel handler for all three "Cancel" buttons in edit forms
  contentEl.querySelectorAll(".admin-cancel-edit-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      editingHistory = false; editingSymptoms = false; editingAppointment = false;
      renderRecord(record);
    });
  });

  $("admin-report-upload-btn")?.addEventListener("click", () => uploadDoctorReport(patient.id));
  $("admin-oct-upload-btn")?.addEventListener("click", () => uploadPatientOctImage(patient.id));
  contentEl.querySelectorAll("[data-view-oct]").forEach(button => button.addEventListener("click", async () => {
    button.disabled = true;
    try { await viewOctImage(patient.id, button.dataset.viewOct); }
    catch (error) { alert(`Could not view OCT image: ${error.message}`); }
    finally { button.disabled = false; }
  }));
  contentEl.querySelectorAll("[data-download-oct]").forEach(button => button.addEventListener("click", async () => {
    button.disabled = true;
    try { await downloadOctImage(patient.id, button.dataset.downloadOct); }
    catch (error) { alert(`Could not download OCT image: ${error.message}`); }
    finally { button.disabled = false; }
  }));
  contentEl.querySelectorAll("[data-gaze-slot]").forEach(slot => slot.addEventListener("click", () => {
    const toast = document.createElement("div");
    toast.className = "admin-future-toast";
    toast.innerHTML = `<strong>${escapeHtml(slot.dataset.gazeSlot)} gaze</strong><span>Gaze image upload is ready for integration.</span>`;
    document.querySelector(".admin-future-toast")?.remove();
    document.body.appendChild(toast);
    window.setTimeout(() => toast.remove(), 2800);
  }));
  $("admin-reg-pdf-btn")?.addEventListener("click", () => downloadRegistrationPdf(patient.id));
  $("admin-exam-pdf-btn")?.addEventListener("click", () => downloadExamPdf(patient.id));
  $("admin-start-exam-btn")?.addEventListener("click", () => {
    location.href = `exam.html?patient_id=${patient.id}&name=${encodeURIComponent(patient.child_name || "")}`;
  });
  $("admin-papilledema-btn")?.addEventListener("click", () => {
    location.href = `papilledema.html?patient_id=${patient.id}&name=${encodeURIComponent(patient.child_name || "")}`;
  });

  $("admin-edit-reg-btn")?.addEventListener("click", () => {
    editingRegistration = true;
    renderRecord(record);
  });
  $("admin-cancel-edit-btn")?.addEventListener("click", () => {
    editingRegistration = false;
    renderRecord(record);
  });
  $("admin-edit-reg-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.target;
    const payload = Object.fromEntries(new FormData(form).entries());
    const saveBtn = form.querySelector('button[type="submit"]');
    const original = saveBtn.textContent;
    saveBtn.textContent = "Saving..."; saveBtn.disabled = true;
    try {
      await adminReq(`/admin/patients/${patient.id}`, { method: "PUT", body: JSON.stringify(payload) });
      editingRegistration = false;
      await selectPatient(patient.id); // reload fresh record from the server
    } catch (err) {
      alert(`Could not save changes: ${err.message}`);
      saveBtn.textContent = original; saveBtn.disabled = false;
    }
  });
}

async function downloadRegistrationPdf(patientId) {
  const btn = $("admin-reg-pdf-btn");
  const original = btn.textContent;
  btn.textContent = "⏳ Preparing...";
  btn.disabled = true;
  try {
    const res = await fetch(`${BASE}/admin/patients/${patientId}/report/registration`, {
      headers: adminAuthHeaders(),
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      throw new Error(b.detail || `HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `registration_${patientId}.pdf`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  } catch (e) {
    alert(`Could not download PDF: ${e.message}`);
  } finally {
    btn.textContent = original;
    btn.disabled = false;
  }
}

async function downloadExamPdf(patientId) {
  const btn = $("admin-exam-pdf-btn");
  const original = btn.textContent;
  btn.textContent = "⏳ Preparing...";
  btn.disabled = true;
  try {
    const res = await fetch(`${BASE}/admin/patients/${patientId}/report/exam`, {
      headers: adminAuthHeaders(),
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      throw new Error(b.detail || `HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `exam_report_${patientId}.pdf`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  } catch (e) {
    alert(`Could not download PDF: ${e.message}`);
  } finally {
    btn.textContent = original;
    btn.disabled = false;
  }
}



async function uploadPatientOctImage(patientId) {
  const fileInput = $("admin-oct-file");
  const statusEl = $("admin-oct-status");
  const button = $("admin-oct-upload-btn");
  const file = fileInput?.files[0];
  if (!file) {
    statusEl.textContent = "Select an OCT image first.";
    return;
  }
  button.disabled = true;
  statusEl.textContent = "Uploading OCT image...";
  try {
    const formData = new FormData();
    formData.append("file", file);
    const response = await fetch(`${BASE}/admin/patients/${patientId}/oct`, {
      method: "POST",
      headers: adminAuthHeaders(),
      body: formData,
    });
    if (!response.ok) {
      let message = `HTTP ${response.status}`;
      try { message = (await response.json()).detail || message; } catch {}
      throw new Error(message);
    }
    const result = await response.json();
    await selectPatient(patientId);
    const refreshedStatus = $("admin-oct-status");
    if (refreshedStatus) refreshedStatus.textContent = `${result.original_name} uploaded.`;
    await runOctAiAnalysis(file, result);
  } catch (error) {
    statusEl.textContent = `Could not upload OCT image: ${error.message}`;
    statusEl.className = "admin-error";
  } finally {
    button.disabled = false;
  }
}
async function uploadDoctorReport(patientId) {
  const fileInput = $("admin-report-file");
  const statusEl = $("admin-report-status");
  const file = fileInput?.files[0];
  if (!file) { statusEl.textContent = "Select a file first."; return; }
  statusEl.textContent = "⏳ Uploading...";
  try {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`${BASE}/admin/patients/${patientId}/report`, {
      method: "POST",
      headers: adminAuthHeaders(),
      body: fd,
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      throw new Error(b.detail || `HTTP ${res.status}`);
    }
    const r = await res.json();
    statusEl.textContent = `✅ ${r.original_name} uploaded.`;
    fileInput.value = "";
    selectPatient(patientId); // refresh file list
  } catch (e) {
    statusEl.textContent = `❌ ${e.message}`;
  }
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

// ── Dark / Light theme toggle (same design language as the main app) ─────
function applyAdminTheme(theme) {
  document.body.classList.toggle("theme-light", theme === "light");
  document.body.classList.toggle("theme-dark", theme !== "light");
  const icon = theme === "light" ? "☀️" : "🌙";
  const b1 = $("admin-theme-btn"), b2 = $("admin-theme-btn-login");
  if (b1) b1.textContent = icon;
  if (b2) b2.textContent = icon;
  try { localStorage.setItem("neurovista-theme", theme); } catch {}
}
function toggleAdminTheme() {
  const isLight = document.body.classList.contains("theme-light");
  applyAdminTheme(isLight ? "dark" : "light");
}
$("admin-theme-btn")?.addEventListener("click", toggleAdminTheme);
$("admin-theme-btn-login")?.addEventListener("click", toggleAdminTheme);
(function initAdminTheme() {
  let saved = "dark";
  try { saved = localStorage.getItem("neurovista-theme") || "dark"; } catch {}
  applyAdminTheme(saved);
})();

const octAnalysisCache = new Map();
let latestOctReportContext = null;

const LAYER_CARDS_META = [
  {
    key: "Region 0 (High-Dice)",
    fallbackKeys: ["region 0", "region_0", "class_0", "layer_0"],
    title: "Region 0 (High-Dice)",
    swatch: "#FF5252",
    border: "none",
    hex: "#FF5252",
    desc: "Model-segmented region 0 from EffB0 U-Net output.",
  },
  {
    key: "Region 1 (Med-Dice)",
    fallbackKeys: ["region 1", "region_1", "class_1", "layer_1"],
    title: "Region 1 (Med-Dice)",
    swatch: "#2ECC71",
    border: "none",
    hex: "#2ECC71",
    desc: "Model-segmented region 1 from EffB0 U-Net output.",
  },
  {
    key: "Region 2 (Med-Dice)",
    fallbackKeys: ["region 2", "region_2", "class_2", "layer_2"],
    title: "Region 2 (Med-Dice)",
    swatch: "#3498DB",
    border: "none",
    hex: "#3498DB",
    desc: "Model-segmented region 2 from EffB0 U-Net output.",
  },
  {
    key: "Region 3 (Low-Dice)",
    fallbackKeys: ["region 3", "region_3", "class_3", "layer_3"],
    title: "Region 3 (Low-Dice)",
    swatch: "#F1C40F",
    border: "none",
    hex: "#F1C40F",
    desc: "Model-segmented region 3 from EffB0 U-Net output.",
  },
  {
    key: "Region 4 (Low-Dice)",
    fallbackKeys: ["region 4", "region_4", "class_4", "layer_4"],
    title: "Region 4 (Low-Dice)",
    swatch: "#9B59B6",
    border: "none",
    hex: "#9B59B6",
    desc: "Model-segmented region 4 from EffB0 U-Net output.",
  },
  {
    key: "Background / Base 5",
    fallbackKeys: ["background", "base 5", "base_5", "class_5"],
    title: "Background / Base 5",
    swatch: "#1E1E1E",
    border: "1px solid rgba(148,163,184,0.45)",
    hex: "#1E1E1E",
    desc: "Base / background label 5 outside highlighted foreground regions.",
  },
];

function matchAreaPct(areas, meta) {
  if (!areas || typeof areas !== "object") return 0;
  if (areas[meta.key] != null) return Number(areas[meta.key]) || 0;
  const lowerKey = meta.key.toLowerCase();
  const prefix = meta.key.split("(")[0].trim().toLowerCase();
  for (const [k, v] of Object.entries(areas)) {
    const lk = k.toLowerCase();
    if (
      lk === lowerKey ||
      (prefix && lk.startsWith(prefix)) ||
      (meta.fallbackKeys || []).some(fk => lk.includes(fk))
    ) {
      return Number(v) || 0;
    }
  }
  return 0;
}

function getActiveOctPatient(patientId) {
  const fromRecord = modelPatientRecord?.patient;
  if (fromRecord && (!patientId || Number(fromRecord.id) === Number(patientId))) {
    return fromRecord;
  }
  const idToFind = patientId || selectedPatientId;
  return patientsCache.find(p => Number(p.id) === Number(idToFind)) || null;
}

function readFileAsDataUrl(file) {
  return new Promise(resolve => {
    if (!file) return resolve("");
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : "");
    reader.onerror = () => resolve("");
    reader.readAsDataURL(file);
  });
}

function buildOctReportData(file, data, patientId, originalDataUrl = "") {
  const cls = data.classification || {};
  const predictedClass = cls.predicted_class ?? data.predicted_class ?? "UNAVAILABLE";
  const confidence = cls.confidence ?? data.confidence ?? "—";
  const probs = cls.all_class_probabilities || cls.probabilities || {};
  const areas = data.segmentation_area_pct || {};
  const latency = data.latency_seconds || {};
  const patient = getActiveOctPatient(patientId);

  const layerRows = LAYER_CARDS_META.map(meta => ({
    ...meta,
    pct: matchAreaPct(areas, meta),
  }));

  const activeLayers = layerRows.filter(item => item.pct > 0);
  const activeSummary = activeLayers.length
    ? activeLayers.map(item => `${item.title}: ${item.pct.toFixed(2)}%`).join(", ")
    : "No non-zero area percentages reported";

  const probSummary = Object.entries(probs).length
    ? Object.entries(probs).map(([k, v]) => `${k} ${v}%`).join(", ")
    : "Per-class probabilities not provided";

  const doctorSummary =
    `Disease classification output: ${predictedClass} (${confidence}% confidence; class probabilities: ${probSummary}). ` +
    `Segmentation output: ${activeSummary}. ` +
    `Execution time: classifier ${latency.classifier ?? "—"}s, segmentation ${latency.segmentation ?? "—"}s.`;

  const patientSummary =
    `Scan "${file?.name || "OCT scan"}" was processed with NeuroVista's AI models (top model class: ${predictedClass}). ` +
    `The segmentation image shows model-identified regions for reference only. ` +
    `This AI output is not a confirmed medical diagnosis and should be reviewed with your ophthalmologist.`;

  const conclusion =
    `Combined AI outputs report ${predictedClass} (${confidence}% confidence) with segmented coverage across ${activeSummary}. ` +
    `Verification by a qualified ophthalmologist is required before any clinical decision.`;

  return {
    fileName: file?.name || "OCT Scan",
    patientId: patientId || patient?.id || null,
    patient,
    predictedClass,
    confidence,
    probs,
    latency,
    layerRows,
    doctorSummary,
    patientSummary,
    conclusion,
    disclaimer:
      data.disclaimer ||
      "AI predictions are supportive decision-support outputs only and require verification by a qualified ophthalmologist.",
    overlayB64: data.images_base64?.overlay_png || "",
    summaryB64: data.images_base64?.summary_card_png || "",
    originalDataUrl,
  };
}

function renderOctReportHtml(report) {
  const patient = report.patient;
  const patientInfoText = patient
    ? `${escapeHtml(patient.child_name || "Unnamed patient")} (#${escapeHtml(String(patient.id ?? report.patientId ?? "—"))} · ${escapeHtml(String(patient.child_age_years ?? "—"))} yrs · ${escapeHtml(patient.child_sex || "—")})`
    : `Patient #${escapeHtml(String(report.patientId ?? "Not selected"))}`;

  const probBadges = Object.entries(report.probs || {})
    .map(
      ([k, v]) =>
        `<span style="padding:3px 8px;border-radius:6px;background:rgba(255,255,255,0.08);font-size:12px;">${escapeHtml(String(k))}: <strong>${escapeHtml(String(v))}%</strong></span>`
    )
    .join("");

  const layerItemsHtml = (report.layerRows || []).map(meta => {
    const pct = Number(meta.pct) || 0;
    const ratio = (pct / 100).toFixed(4);
    const isBase = meta.key === "Background / Base 5";
    return `
      <div style="display:flex;align-items:flex-start;gap:12px;padding:12px 14px;border-radius:10px;background:${isBase ? "rgba(15,23,42,0.85)" : "rgba(30,41,59,0.72)"};border:1px solid rgba(148,163,184,0.16);">
        <div style="width:18px;height:18px;border-radius:4px;margin-top:2px;flex-shrink:0;background:${meta.swatch};border:${meta.border};"></div>
        <div style="min-width:0;flex:1;">
          <div style="font-size:14px;font-weight:700;color:#f8fafc;">
            ${escapeHtml(meta.title)} — ${pct.toFixed(2)}%
          </div>
          <div style="font-size:12px;color:#94a3b8;margin-top:2px;">
            Color: ${isBase ? "Base / Unhighlighted" : "Segmented Layer"} (${escapeHtml(meta.hex)}) • Ratio: ${escapeHtml(ratio)}
          </div>
          <div style="font-size:12px;color:#cbd5e1;margin-top:3px;">
            ${escapeHtml(meta.desc)}
          </div>
        </div>
      </div>
    `;
  }).join("");

  const visualB64 = report.overlayB64 || report.summaryB64;

  return `
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;padding-bottom:12px;margin-bottom:14px;border-bottom:1px solid rgba(148,163,184,0.18);">
      <div>
        <div style="font-size:11px;text-transform:uppercase;letter-spacing:0.06em;color:#94a3b8;">
          Disease Classification (${escapeHtml(report.fileName)}) · ${patientInfoText}
        </div>
        <div style="font-size:18px;font-weight:700;color:#f8fafc;margin-top:2px;">
          ${escapeHtml(String(report.predictedClass))}
          <span style="font-size:13px;font-weight:500;color:#38bdf8;">(${escapeHtml(String(report.confidence))}% confidence)</span>
        </div>
        ${probBadges ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;">${probBadges}</div>` : ""}
      </div>
      <div style="font-size:12px;color:#94a3b8;text-align:right;">
        <div>Classifier: <strong style="color:#e2e8f0;">${escapeHtml(String(report.latency.classifier ?? "—"))}s</strong></div>
        <div>Segmentation: <strong style="color:#e2e8f0;">${escapeHtml(String(report.latency.segmentation ?? "—"))}s</strong></div>
      </div>
    </div>

    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:18px;align-items:start;">
      <div style="display:flex;flex-direction:column;gap:12px;">
        ${
          report.originalDataUrl
            ? `<div>
                <div style="font-size:14px;font-weight:700;color:#f8fafc;margin-bottom:8px;">Original OCT Scan</div>
                <img src="${report.originalDataUrl}" alt="Original OCT Scan" style="width:100%;max-height:260px;object-fit:contain;background:#020617;border-radius:10px;display:block;border:1px solid rgba(148,163,184,0.22);" />
              </div>`
            : ""
        }
        <div>
          <div style="font-size:16px;font-weight:700;color:#f8fafc;margin-bottom:10px;">
            Colorized Segmentation Overlay
          </div>
          ${
            visualB64
              ? `<img src="data:image/png;base64,${visualB64}" alt="Colorized Segmentation Overlay" style="width:100%;border-radius:10px;display:block;border:1px solid rgba(148,163,184,0.22);" />`
              : `<div style="padding:24px;border-radius:10px;background:rgba(15,23,42,0.8);color:#fbbf24;font-size:13px;">No overlay image returned from backend.</div>`
          }
        </div>
      </div>

      <div>
        <div style="font-size:16px;font-weight:700;color:#f8fafc;margin-bottom:10px;">
          Color &amp; Layer Summary
        </div>
        <div style="display:flex;flex-direction:column;gap:8px;">
          ${layerItemsHtml}
        </div>
      </div>
    </div>

    <div style="margin-top:16px;padding-top:12px;border-top:1px solid rgba(148,163,184,0.18);display:grid;gap:8px;">
      <div style="padding:10px 12px;border-radius:8px;background:rgba(15,23,42,0.85);font-size:12px;color:#e2e8f0;line-height:1.5;">
        <strong style="color:#38bdf8;">Doctor Summary:</strong> ${escapeHtml(report.doctorSummary)}
      </div>
      <div style="padding:10px 12px;border-radius:8px;background:rgba(15,23,42,0.85);font-size:12px;color:#e2e8f0;line-height:1.5;">
        <strong style="color:#34d399;">Patient Summary:</strong> ${escapeHtml(report.patientSummary)}
      </div>
      <div style="padding:10px 12px;border-radius:8px;background:rgba(15,23,42,0.85);font-size:12px;color:#cbd5e1;line-height:1.5;">
        <strong style="color:#f8fafc;">Conclusion:</strong> ${escapeHtml(report.conclusion)}
      </div>
    </div>

    <div style="margin-top:14px;padding-top:10px;border-top:1px solid rgba(148,163,184,0.16);font-size:11px;color:#fbbf24;">
      ${escapeHtml(String(report.disclaimer))}
    </div>
  `;
}

async function runOctAiAnalysis(file, uploadedMeta = null) {
  const uploadBtn = $("admin-oct-upload-btn");
  let box = document.getElementById("octAiResultBox");
  if (!box && uploadBtn?.parentElement) {
    box = document.createElement("div");
    box.id = "octAiResultBox";
    box.style.cssText =
      "margin-top:14px;padding:16px;border-radius:12px;background:#0b1220;color:#f1f5f9;border:1px solid rgba(148,163,184,0.25);";
    uploadBtn.parentElement.insertAdjacentElement("afterend", box);
  }
  if (!file || !box) return;

  const originalDataUrl = await readFileAsDataUrl(file);
  box.style.display = "block";
  box.innerHTML = `<div style="padding:12px;font-size:14px;color:#cbd5e1;">Running ResNet-50 disease classification &amp; EffB0 U-Net segmentation on <strong>${escapeHtml(file.name)}</strong>...</div>`;

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch("/api/oct/analyze?include_images=true", {
      method: "POST",
      body: formData,
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }

    const activePatientId = uploadedMeta?.patient_id || selectedPatientId;
    const report = buildOctReportData(file, data, activePatientId, originalDataUrl);
    latestOctReportContext = report;

    if (uploadedMeta?.id) {
      octAnalysisCache.set(`${activePatientId || ""}:${uploadedMeta.id}`, report);
    }
    if (activePatientId) {
      octAnalysisCache.set(`${activePatientId}:latest`, report);
    }

    box.innerHTML = renderOctReportHtml(report);
  } catch (err) {
    console.error("OCT AI analysis error:", err);
    box.innerHTML = `<div style="color:#f87171;font-size:13px;">OCT AI analysis failed: ${escapeHtml(err.message)}</div>`;
  }
}

function setNewPatientModalOpen(open) {
  const modal = $("admin-new-patient-modal");
  const status = $("admin-new-patient-status");
  if (!modal) return;
  modal.hidden = !open;
  if (status) {
    status.textContent = "";
    status.className = "admin-muted";
  }
  if (open) {
    $("admin-new-patient-form")?.reset();
    modal.querySelector('input[name="child_name"]')?.focus();
  }
}

$("admin-new-patient-btn")?.addEventListener("click", () => setNewPatientModalOpen(true));
$("admin-new-patient-close")?.addEventListener("click", () => setNewPatientModalOpen(false));
$("admin-new-patient-cancel")?.addEventListener("click", () => setNewPatientModalOpen(false));

$("admin-new-patient-form")?.addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const submitBtn = $("admin-new-patient-submit");
  const status = $("admin-new-patient-status");
  const raw = Object.fromEntries(new FormData(form).entries());

  const payload = {
    child_name: String(raw.child_name || "").trim(),
    child_dob: String(raw.child_dob || "").trim(),
    child_sex: raw.child_sex ? String(raw.child_sex).trim() : null,
    guardian_name: String(raw.guardian_name || "").trim(),
    guardian_relation: raw.guardian_relation || "Other",
    phone: String(raw.phone || "").trim(),
    address: raw.address && String(raw.address).trim() ? String(raw.address).trim() : null,
    language: raw.language || "en",
  };

  if (submitBtn) submitBtn.disabled = true;
  if (status) {
    status.className = "admin-muted";
    status.textContent = "Registering patient...";
  }

  try {
    const res = await fetch(`${BASE}/patients/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }

    setNewPatientModalOpen(false);
    await Promise.allSettled([loadStats(), loadPatients()]);
    if (data.patient_id) {
      await selectPatient(data.patient_id);
    }
  } catch (err) {
    if (status) {
      status.className = "admin-error";
      status.textContent = err.message;
    }
  } finally {
    if (submitBtn) submitBtn.disabled = false;
  }
});
