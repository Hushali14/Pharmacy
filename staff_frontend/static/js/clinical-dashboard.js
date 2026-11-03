import { BASE } from "./api.js";
import {
  clearStaffSession, readStaffSession, saveStaffSession,
  staffSessionHeaders, validateStaffSession, portalHeaders,
} from "./staff-session.js";

const $ = id => document.getElementById(id);
let patients = [];
let currentPatientId = null;
let adminSessionTimer = null;

// ── API helper (staff access is validated by the 24-hour server session) ──
async function req(path, opts = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: { "Content-Type": "application/json", ...staffSessionHeaders("admin"), ...(opts.headers || {}) },
  });
  if (!res.ok) {
    if (res.status === 401) {
      clearStaffSession("admin");
      location.reload();
    }
    let msg = `HTTP ${res.status}`;
    try { const b = await res.json(); msg = b.detail || msg; } catch {}
    throw new Error(msg);
  }
  return res.json();
}

// ── Toast for "coming soon" clicks ──────────────────────────────────────
let toastTimer = null;
function toast(msg) {
  const el = $("cd-toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2200);
}
document.querySelectorAll("[data-coming-soon]").forEach(el => {
  el.addEventListener("click", e => {
    e.preventDefault();
    toast(`🚧 ${el.dataset.comingSoon} — coming soon`);
  });
});

// ── Login ────────────────────────────────────────────────────────────────
async function tryLogin() {
  const user = $("cd-username").value.trim();
  const pw = $("cd-password").value.trim();
  $("cd-login-error").textContent = "";
  if (!user || !pw) { $("cd-login-error").textContent = "Enter username and password."; return; }
  try {
    const res = await fetch(`${BASE}/admin/login`, {
      method: "POST", headers: { "Content-Type": "application/json", ...portalHeaders() },
      body: JSON.stringify({ username: user, password: pw }),
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      $("cd-login-error").textContent = b.detail || "Login failed.";
      return;
    }
    const session = await res.json();
    saveStaffSession("admin", session);
    $("cd-settings-username").textContent = user;
    await showDashboard();
  } catch {
    $("cd-login-error").textContent = "Cannot reach backend server.";
  }
}
$("cd-login-btn").addEventListener("click", tryLogin);
$("cd-password").addEventListener("keydown", e => { if (e.key === "Enter") tryLogin(); });

async function showDashboard() {
  const session = readStaffSession("admin");
  if (adminSessionTimer) window.clearTimeout(adminSessionTimer);
  const expiresAt = Date.parse(session?.expires_at || "");
  if (Number.isFinite(expiresAt)) {
    adminSessionTimer = window.setTimeout(() => {
      clearStaffSession("admin");
      location.reload();
    }, Math.max(0, expiresAt - Date.now()));
  }
  $("cd-login").style.display = "none";
  $("cd-app").style.display = "flex";
  await loadPatientPicker();
  await loadPatientsTable();
  await loadStats();
}

async function doLogout() {
  const session = readStaffSession("admin");
  try {
    if (session) {
      await fetch(`${BASE}/auth/logout`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: session.token }),
      });
    }
  } finally {
    clearStaffSession("admin");
    if (adminSessionTimer) window.clearTimeout(adminSessionTimer);
    location.reload();
  }
}

window.addEventListener("nv-staff-firebase-login", async event => {
  if (event.detail?.role !== "admin") return;
  saveStaffSession("admin", event.detail);
  $("cd-settings-username").textContent = event.detail.username || "Admin";
  await showDashboard();
});

async function restoreClinicalSession() {
  const session = readStaffSession("admin");
  if (!session) return;
  try {
    const account = await validateStaffSession("admin", session);
    $("cd-settings-username").textContent = account.username || "Admin";
    await showDashboard();
  } catch {
    clearStaffSession("admin");
  }
}

restoreClinicalSession();
$("cd-logout-btn").addEventListener("click", doLogout);
$("cd-settings-logout-btn").addEventListener("click", doLogout);

// ── Nav switching ────────────────────────────────────────────────────────
const VIEW_TITLES = {
  dashboard: "AI Dashboard", patients: "Patients", imaging: "Imaging AI",
  careflow: "CareFlow", telemedicine: "Telemedicine", reports: "Reports",
  registry: "Registry", settings: "Settings",
};
document.querySelectorAll(".cd-nav-item[data-view]").forEach(btn => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});
function switchView(view) {
  document.querySelectorAll(".cd-view").forEach(v => v.style.display = "none");
  $(`cd-view-${view}`).style.display = "";
  document.querySelectorAll(".cd-nav-item[data-view]").forEach(b => b.classList.toggle("active", b.dataset.view === view));
  $("cd-view-title").textContent = VIEW_TITLES[view] || "NeuroVista Tab";
  if (view === "reports") updateReportsView();
  if (view === "telemedicine") loadVideoTelemedicine();
  if (view === "careflow") loadCareFlowView();
}

// ── Patient picker (top bar) ─────────────────────────────────────────────
async function loadPatientPicker() {
  patients = await req("/admin/patients");
  const sel = $("cd-patient-picker");
  sel.innerHTML = `<option value="">Select patient…</option>` +
    patients.map(p => `<option value="${p.id}">${escapeHtml(p.child_name || "Unnamed")} (#${p.id})</option>`).join("");
}
$("cd-patient-picker").addEventListener("change", e => {
  const id = e.target.value ? parseInt(e.target.value) : null;
  selectPatient(id);
});

// ── Global search (topbar) — jumps to Patients tab and filters live ────────
$("cd-global-search").addEventListener("input", e => {
  const q = e.target.value.trim();
  switchView("patients");
  loadPatientsTable(q);
});

async function selectPatient(patientId) {
  currentPatientId = patientId;
  if (!patientId) {
    $("cd-no-patient").style.display = "";
    $("cd-dashboard-grid").style.display = "none";
    return;
  }
  $("cd-patient-picker").value = String(patientId);
  await loadDashboardForPatient(patientId);
  if ($("cd-view-reports").style.display !== "none") updateReportsView();
  if ($("cd-view-careflow").style.display !== "none") loadCareFlowView();
}

// ── Dashboard ─────────────────────────────────────────────────────────────
async function loadDashboardForPatient(patientId) {
  $("cd-no-patient").style.display = "none";
  $("cd-dashboard-grid").style.display = "grid";

  const record = await req(`/admin/patients/${patientId}`);
  const p = record.patient;
  $("cd-patient-name").textContent = p.child_name || "Unnamed";
  $("cd-patient-meta").textContent =
    `Patient ID: NV${String(p.id).padStart(5, "0")} · Age: ${p.child_age_years ?? "?"}y ${p.child_age_months ?? ""}m · ${p.child_sex || "—"}`;

  // A15 Result Insights — drives the risk gauge + part of AI Findings
  let resultInsights = { significant_flags: [], trends: {} };
  try { resultInsights = await req(`/insights/results/${patientId}`); } catch {}

  renderRiskGauge(resultInsights.significant_flags.length, record);
  renderFindings(resultInsights.significant_flags, record);
  renderImagingOverview(record);

  $("cd-suggestions-list").innerHTML = `<li class="cd-muted">Click "Refresh Insights" to generate</li>`;
}

function renderRiskGauge(flagCount, record) {
  // Simple, transparent heuristic (not a validated clinical score): a base
  // level plus a bump per significant exam flag and per notable symptom —
  // meant to mirror the mockup's at-a-glance dial, not replace clinical
  // judgment. Real risk-scoring model is a natural next build.
  let pct = 15;
  pct += flagCount * 20;
  const symptoms = record.symptoms || {};
  if (symptoms.eye_turn && /yes/i.test(symptoms.eye_turn)) pct += 15;
  if (symptoms.eye_rubbing && /yes/i.test(symptoms.eye_rubbing)) pct += 5;
  pct = Math.min(95, pct);

  const circumference = 157; // matches the SVG arc's path length
  const offset = circumference - (pct / 100) * circumference;
  const fill = $("cd-gauge-fill");
  fill.style.strokeDashoffset = offset;
  const color = pct >= 60 ? "#ef4444" : pct >= 35 ? "#f59e0b" : "#22c55e";
  fill.style.stroke = color;
  $("cd-risk-pct").textContent = `${pct}%`;
  const label = pct >= 60 ? "High Risk" : pct >= 35 ? "Moderate Risk" : "Low Risk";
  $("cd-risk-label").textContent = label;
  $("cd-risk-label").style.color = color;
}

function renderFindings(flags, record) {
  const list = $("cd-findings-list");
  const items = [];
  flags.forEach(f => items.push(`${f.field} (${f.eye}): ${f.value}`));
  const hist = record.clinical_history;
  if (hist?.chief_complaint) items.push(`Chief complaint: ${hist.chief_complaint}`);
  if (!items.length) { list.innerHTML = `<li class="cd-muted">No findings yet</li>`; return; }
  list.innerHTML = items.slice(0, 6).map(i => `<li>${escapeHtml(i)}</li>`).join("");
}

function renderImagingOverview(record) {
  const box = $("cd-thumb-fundus");
  const photo = (record.files || []).find(f => (f.file_type || "").toLowerCase().includes("photo"))
             || (record.files || [])[0];
  if (photo?.file_path) {
    box.innerHTML = `<div class="cd-thumb-box"><img src="${BASE.replace("/api","")}/${photo.file_path}" alt="Fundus" onerror="this.parentElement.innerHTML='👁️'"/></div><span>Fundus</span>`;
  } else {
    box.innerHTML = `<div class="cd-thumb-box">👁️</div><span>Fundus</span>`;
  }
}

$("cd-refresh-insights-btn").addEventListener("click", async () => {
  if (!currentPatientId) return;
  $("cd-suggestions-loading").textContent = "Thinking…";
  $("cd-suggestions-list").innerHTML = "";
  try {
    const res = await req("/insights/clinical", { method: "POST", body: JSON.stringify({ patient_id: currentPatientId, query: "" }) });
    const lines = (res.insight || "").split("\n").map(l => l.trim()).filter(Boolean);
    $("cd-suggestions-list").innerHTML = lines.length
      ? lines.map(l => `<li>${escapeHtml(l.replace(/^[-•*]\s*/, ""))}</li>`).join("")
      : `<li class="cd-muted">No suggestions available.</li>`;
  } catch (e) {
    $("cd-suggestions-list").innerHTML = `<li class="cd-muted">${escapeHtml(e.message)}</li>`;
  } finally {
    $("cd-suggestions-loading").textContent = "";
  }
});

$("cd-view-report-btn").addEventListener("click", () => {
  if (!currentPatientId) { toast("Select a patient first"); return; }
  switchView("reports");
  document.querySelector('.cd-nav-item[data-view="reports"]').classList.add("active");
  document.querySelector('.cd-nav-item[data-view="dashboard"]').classList.remove("active");
});

// ── Patients table ────────────────────────────────────────────────────────
async function loadPatientsTable(filterText = "") {
  const box = $("cd-patients-table");
  const filtered = filterText
    ? patients.filter(p => (p.child_name || "").toLowerCase().includes(filterText.toLowerCase()) || String(p.id).includes(filterText))
    : patients;
  if (!filtered.length) { box.innerHTML = `<div class="cd-empty-state">${patients.length ? "No patients match that search." : "No patients registered yet."}</div>`; return; }
  box.innerHTML = `<table><thead><tr>
      <th>ID</th><th>Name</th><th>Age</th><th></th>
    </tr></thead><tbody>${filtered.map(p => `
      <tr data-select="${p.id}" style="cursor:pointer">
        <td>NV${String(p.id).padStart(5, "0")}</td>
        <td>${escapeHtml(p.child_name || "—")}</td>
        <td>${p.child_age_years ?? "?"}y</td>
        <td><button data-dashboard="${p.id}">AI Dashboard →</button></td>
      </tr>`).join("")}</tbody></table>`;
  box.querySelectorAll("[data-select]").forEach(row => {
    row.addEventListener("click", (e) => {
      if (e.target.closest("[data-dashboard]")) return;   // let the button handle its own click
      selectPatientForRecord(parseInt(row.dataset.select));
    });
  });
  box.querySelectorAll("[data-dashboard]").forEach(btn => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      switchView("dashboard");
      selectPatient(parseInt(btn.dataset.dashboard));
    });
  });
}

// ── Patient detail record (ported from admin.html's rich patient view) ────
// Same PUT-one-field-at-a-time endpoints admin.html already uses — this is
// a second UI on the same backend, not a new data model.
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
let editingSection = null;   // 'history' | 'symptoms' | 'appointment' | 'registration' | null

// Only the last 4 digits are ever shown in the UI — the full number is
// stored server-side (needed for the doctor's own verification purposes)
// but never displayed in full here, same principle as masking a card number.
function maskAadhaar(number) {
  if (!number) return null;
  const digits = String(number).replace(/\D/g, "");
  if (digits.length !== 12) return number;   // unexpected format — show as-is rather than hide
  return `XXXX XXXX ${digits.slice(-4)}`;
}

function cdKvGrid(obj, labels) {
  const rows = Object.entries(labels).map(([field, label]) => {
    const val = obj?.[field];
    const display = (val === null || val === undefined || val === "") ? "—" : escapeHtml(String(val));
    return `<div class="cd-kv-grid-row"><span class="k">${label}:</span> <span class="v">${display}</span></div>`;
  });
  return `<div class="cd-kv-grid">${rows.join("")}</div>`;
}

function cdEditForm(formId, data, labels) {
  const inputs = Object.entries(labels).map(([field, label]) => `
    <label>${label}<input type="text" name="${field}" value="${escapeHtml(data?.[field] ?? "")}"/></label>
  `).join("");
  return `<form id="${formId}" class="cd-edit-form">
      ${inputs}
      <div class="cd-edit-actions">
        <button type="submit" class="cd-btn-primary" style="width:auto; padding:8px 16px">💾 Save</button>
        <button type="button" class="cd-cancel-edit-btn cd-btn-secondary">✖ Cancel</button>
      </div>
    </form>`;
}

async function cdSaveFieldForm(form, endpointSuffix, patientId) {
  const payload = Object.fromEntries(new FormData(form).entries());
  const saveBtn = form.querySelector('button[type="submit"]');
  const original = saveBtn.textContent;
  saveBtn.textContent = "Saving…"; saveBtn.disabled = true;
  try {
    for (const [field, value] of Object.entries(payload)) {
      await req(`/admin/patients/${patientId}/${endpointSuffix}`, { method: "PUT", body: JSON.stringify({ field, value }) });
    }
    return true;
  } catch (err) {
    toast(`Could not save: ${err.message}`);
    saveBtn.textContent = original; saveBtn.disabled = false;
    return false;
  }
}

async function selectPatientForRecord(patientId) {
  currentPatientId = patientId;
  $("cd-patient-picker").value = String(patientId);
  const record = await req(`/admin/patients/${patientId}`);
  renderPatientRecord(record);
}

function renderPatientRecord(record) {
  const { patient, consent, clinical_history, symptoms, appointment, files } = record;
  const panel = $("cd-patient-detail-panel");
  const consentYN = f => consent?.[f] ? "✅ Yes" : "❌ No";

  const registrationHtml = editingSection === "registration" ? `
    <div class="cd-record-section">
      <h4>👤 Registration <span class="cd-muted">editing</span></h4>
      <form id="cd-edit-reg-form" class="cd-edit-form">
        <label>Patient's Name<input type="text" name="child_name" value="${escapeHtml(patient.child_name || "")}" required/></label>
        <label>Date of Birth<input type="date" name="child_dob" value="${escapeHtml(patient.child_dob || "")}"/></label>
        <label>Sex<select name="child_sex">
          <option value="" ${!patient.child_sex ? "selected" : ""}>Not recorded</option>
          <option value="Male" ${patient.child_sex === "Male" ? "selected" : ""}>Male</option>
          <option value="Female" ${patient.child_sex === "Female" ? "selected" : ""}>Female</option>
          <option value="Other" ${patient.child_sex === "Other" ? "selected" : ""}>Other</option>
        </select></label>
        <label>Guardian Name<input type="text" name="guardian_name" value="${escapeHtml(patient.guardian_name || "")}"/></label>
        <label>Guardian Relation<input type="text" name="guardian_relation" value="${escapeHtml(patient.guardian_relation || "")}"/></label>
        <label>Phone<input type="tel" name="phone" value="${escapeHtml(patient.phone || "")}"/></label>
        <label>Aadhaar Number<input type="text" name="aadhaar_number" placeholder="12 digits" maxlength="12"
          value="${escapeHtml(patient.aadhaar_number || "")}"/></label>
        <label>Address<input type="text" name="address" value="${escapeHtml(patient.address || "")}"/></label>
        <div class="cd-edit-actions">
          <button type="submit" class="cd-btn-primary" style="width:auto; padding:8px 16px">💾 Save</button>
          <button type="button" class="cd-cancel-edit-btn cd-btn-secondary">✖ Cancel</button>
        </div>
      </form>
    </div>` : `
    <div class="cd-patient-detail-head">
      <div class="cd-avatar">${escapeHtml((patient.child_name || "P").charAt(0).toUpperCase())}</div>
      <div>
        <h3>${escapeHtml(patient.child_name || "Unnamed patient")}</h3>
        <p>ID #${patient.id} · ${patient.child_age_years ?? "—"} yrs · Guardian: ${escapeHtml(patient.guardian_name || "—")}</p>
      </div>
      <button id="cd-edit-reg-btn" class="cd-btn-secondary" style="margin-left:auto">✏️ Edit</button>
    </div>
    <div class="cd-quick-stats">
      <div><span>MODULE</span><strong>${patient.current_module || 0}/6</strong></div>
      <div><span>PHONE</span><strong>${escapeHtml(patient.phone || "—")}</strong></div>
      <div><span>LANGUAGE</span><strong>${escapeHtml(patient.language || "—")}</strong></div>
      <div><span>REGISTERED</span><strong>${escapeHtml((patient.created_at || "—").split(" ")[0])}</strong></div>
    </div>
    <div class="cd-record-section" style="border-top:none; margin-top:0; padding-top:0">
      <h4>👤 Registration Details</h4>
      ${cdKvGrid({ ...patient, aadhaar_number: maskAadhaar(patient.aadhaar_number) },
        { child_name: "Patient", child_age_years: "Age", child_dob: "DOB", child_sex: "Sex",
          guardian_name: "Guardian", guardian_relation: "Relation", phone: "Phone", address: "Address",
          aadhaar_number: "Aadhaar" })}
      <div style="margin-top:10px; display:flex; gap:8px; flex-wrap:wrap">
        <button id="cd-reg-pdf-btn" class="cd-btn-secondary">📄 Registration PDF</button>
        <button id="cd-exam-pdf-btn" class="cd-btn-secondary">📄 Exam Report PDF</button>
        <button id="cd-start-exam-btn" class="cd-btn-secondary">🩺 Start Exam</button>
        <button id="cd-papilledema-btn" class="cd-btn-secondary">🧠 Papilledema Screening</button>
      </div>
    </div>`;

  const historyHtml = clinical_history ? `
    <div class="cd-record-section">
      <h4>📖 History ${editingSection === "history" ? '<span class="cd-muted">editing</span>' : '<button id="cd-edit-history-btn" class="cd-btn-secondary" style="margin-left:8px; padding:2px 8px; font-size:11px">✏️ Edit</button>'}</h4>
      ${editingSection === "history" ? cdEditForm("cd-edit-history-form", clinical_history, HISTORY_LABELS) : cdKvGrid(clinical_history, HISTORY_LABELS)}
    </div>` : "";

  const symptomsHtml = symptoms ? `
    <div class="cd-record-section">
      <h4>🔍 Symptoms ${editingSection === "symptoms" ? '<span class="cd-muted">editing</span>' : '<button id="cd-edit-symptoms-btn" class="cd-btn-secondary" style="margin-left:8px; padding:2px 8px; font-size:11px">✏️ Edit</button>'}</h4>
      ${editingSection === "symptoms" ? cdEditForm("cd-edit-symptoms-form", symptoms, SYMPTOM_LABELS) : cdKvGrid(symptoms, SYMPTOM_LABELS)}
    </div>` : "";

  const appointmentHtml = appointment ? `
    <div class="cd-record-section">
      <h4>📅 Appointment ${editingSection === "appointment" ? '<span class="cd-muted">editing</span>' : '<button id="cd-edit-appointment-btn" class="cd-btn-secondary" style="margin-left:8px; padding:2px 8px; font-size:11px">✏️ Edit</button>'}</h4>
      ${editingSection === "appointment" ? cdEditForm("cd-edit-appointment-form", appointment, APPOINTMENT_LABELS) : cdKvGrid(appointment, APPOINTMENT_LABELS)}
    </div>` : "";

  panel.innerHTML = `
    ${registrationHtml}
    ${consent ? `<div class="cd-record-section"><h4>✅ Consent</h4>
      <div class="cd-kv-grid">
        <div class="cd-kv-grid-row"><span class="k">Data:</span> <span class="v">${consentYN("data_consent")}</span></div>
        <div class="cd-kv-grid-row"><span class="k">Photo:</span> <span class="v">${consentYN("photo_consent")}</span></div>
        <div class="cd-kv-grid-row"><span class="k">Research:</span> <span class="v">${consentYN("research_consent")}</span></div>
      </div></div>` : ""}
    ${historyHtml}
    ${symptomsHtml}
    ${appointmentHtml}
    <div class="cd-record-section">
      <h4>📎 Files &amp; Reports (${files.length})</h4>
      ${files.length ? files.map(f => `<div class="cd-file-row"><span>${escapeHtml(f.file_name)} <span class="cd-muted">(${escapeHtml(f.file_type)})</span></span></div>`).join("") : `<p class="cd-muted">No files uploaded.</p>`}
    </div>`;

  // Wire section edit/cancel/save
  $("cd-edit-history-btn")?.addEventListener("click", () => { editingSection = "history"; renderPatientRecord(record); });
  $("cd-edit-symptoms-btn")?.addEventListener("click", () => { editingSection = "symptoms"; renderPatientRecord(record); });
  $("cd-edit-appointment-btn")?.addEventListener("click", () => { editingSection = "appointment"; renderPatientRecord(record); });
  $("cd-edit-reg-btn")?.addEventListener("click", () => { editingSection = "registration"; renderPatientRecord(record); });

  panel.querySelectorAll(".cd-cancel-edit-btn").forEach(btn => btn.addEventListener("click", () => {
    editingSection = null; renderPatientRecord(record);
  }));

  $("cd-edit-history-form")?.addEventListener("submit", async e => {
    e.preventDefault();
    if (await cdSaveFieldForm(e.target, "history", patient.id)) { editingSection = null; await selectPatientForRecord(patient.id); }
  });
  $("cd-edit-symptoms-form")?.addEventListener("submit", async e => {
    e.preventDefault();
    if (await cdSaveFieldForm(e.target, "symptoms", patient.id)) { editingSection = null; await selectPatientForRecord(patient.id); }
  });
  $("cd-edit-appointment-form")?.addEventListener("submit", async e => {
    e.preventDefault();
    if (await cdSaveFieldForm(e.target, "appointment", patient.id)) { editingSection = null; await selectPatientForRecord(patient.id); }
  });
  $("cd-edit-reg-form")?.addEventListener("submit", async e => {
    e.preventDefault();
    const payload = Object.fromEntries(new FormData(e.target).entries());
    try {
      await req(`/admin/patients/${patient.id}`, { method: "PUT", body: JSON.stringify(payload) });
      editingSection = null;
      await selectPatientForRecord(patient.id);
    } catch (err) { toast(`Could not save: ${err.message}`); }
  });

  $("cd-reg-pdf-btn")?.addEventListener("click", () =>
    downloadPdf("/admin/patients/{id}/report/registration", `registration_${patient.id}.pdf`));
  $("cd-exam-pdf-btn")?.addEventListener("click", () =>
    downloadPdf("/admin/patients/{id}/report/exam", `exam_${patient.id}.pdf`));
  $("cd-start-exam-btn")?.addEventListener("click", () => {
    location.href = `exam.html?patient_id=${patient.id}&name=${encodeURIComponent(patient.child_name || "")}`;
  });
  $("cd-papilledema-btn")?.addEventListener("click", () => {
    location.href = `papilledema.html?patient_id=${patient.id}&name=${encodeURIComponent(patient.child_name || "")}`;
  });
}

// ── Reports view ──────────────────────────────────────────────────────────
function updateReportsView() {
  const has = !!currentPatientId;
  $("cd-no-patient-reports").style.display = has ? "none" : "";
  $("cd-reports-actions").style.display = has ? "grid" : "none";
}
async function downloadPdf(path, filename) {
  if (!currentPatientId) return;
  try {
    const res = await fetch(`${BASE}${path.replace("{id}", currentPatientId)}`, { headers: staffSessionHeaders("admin") });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  } catch (e) { toast(`Could not download: ${e.message}`); }
}
$("cd-report-registration-btn").addEventListener("click", () =>
  downloadPdf("/admin/patients/{id}/report/registration", `registration_${currentPatientId}.pdf`));
$("cd-report-exam-btn").addEventListener("click", () =>
  downloadPdf("/admin/patients/{id}/report/exam", `exam_${currentPatientId}.pdf`));
$("cd-report-gaze-btn").addEventListener("click", () =>
  downloadPdf("/admin/patients/{id}/report/gaze", `gaze_${currentPatientId}.pdf`));

// ── Telemedicine — real video session scheduling (ported from admin.html) ──
function formatVideoTime(value) {
  return new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

async function loadVideoTelemedicine() {
  const patientSel = $("cd-video-patient");
  patientSel.innerHTML = `<option value="">Select patient…</option>` +
    patients.map(p => `<option value="${p.id}">${escapeHtml(p.child_name || "Unnamed")} (#${p.id})</option>`).join("");

  const list = $("cd-video-sessions-list");
  try {
    const sessions = await req("/admin/video-sessions");
    list.innerHTML = sessions.length ? sessions.map(s => `
      <li>${escapeHtml(s.child_name || `Patient #${s.patient_id}`)} — ${formatVideoTime(s.scheduled_at)}
        <a href="${escapeHtml(s.meeting_url)}" target="_blank" rel="noopener" style="margin-left:8px; color:#4fb0ff">Join ↗</a></li>`
    ).join("") : `<li class="cd-muted">No video sessions scheduled.</li>`;
  } catch (e) {
    list.innerHTML = `<li class="cd-muted">${escapeHtml(e.message)}</li>`;
  }
}

$("cd-video-form").addEventListener("submit", async e => {
  e.preventDefault();
  const patientId = parseInt($("cd-video-patient").value);
  const requestedAt = $("cd-video-time").value;
  const status = $("cd-video-status");
  if (!patientId || !requestedAt) { status.textContent = "Select a patient and requested time."; return; }
  status.textContent = "Scheduling…";
  try {
    const session = await req("/admin/video-sessions", { method: "POST", body: JSON.stringify({
      patient_id: patientId, requested_at: new Date(requestedAt).toISOString(),
    })});
    const sameSlot = session.scheduled_at === new Date(requestedAt).toISOString();
    status.textContent = `✅ Booked for ${formatVideoTime(session.scheduled_at)}` + (sameSlot ? "" : " (next available slot)");
    $("cd-video-form").reset();
    await loadVideoTelemedicine();
  } catch (e) {
    status.textContent = e.message;
  }
});
async function loadStats() {
  try {
    const stats = await req("/admin/stats");
    $("cd-stat-total").textContent = stats.total_patients;
    $("cd-stat-today").textContent = stats.today_registrations;
    $("cd-notif-badge").textContent = stats.today_registrations;
  } catch {}
}

// ── Utility ──────────────────────────────────────────────────────────────
function escapeHtml(str) {
  return String(str ?? "").replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c]));
}

// ── Device Connectivity (Bluetooth / WiFi) + Device Reading Report ─────────
// Web Bluetooth only exists in Chromium browsers (Chrome/Edge, desktop or
// Android) and only over HTTPS or localhost — Safari has never implemented
// it, so this silently has nothing to attach to on iPad/iPhone. That's a
// browser platform limit, not fixable in this code; the native app build
// (Capacitor + a BLE plugin) is the iOS path, planned separately.
let btDevice = null;
let btDeviceName = "";
let pendingReadings = [];   // [{field_name, right_value, left_value}]

async function connectBluetooth() {
  const statusEl = $("cd-bt-status");
  if (!navigator.bluetooth) {
    statusEl.textContent = "Not supported in this browser — use Chrome/Edge, or the Android app.";
    return;
  }
  try {
    // Device Information Service (0x180A) is a standard BLE service most
    // medical/fitness devices expose (name, manufacturer, model, firmware)
    // — requesting it here is what lets us read something generic
    // post-pairing without knowing the specific device in advance.
    btDevice = await navigator.bluetooth.requestDevice({
      acceptAllDevices: true,
      optionalServices: ["device_information", "battery_service"],
    });
    btDeviceName = btDevice.name || "Bluetooth device";
    statusEl.textContent = `Connecting to ${btDeviceName}…`;

    const server = await btDevice.gatt.connect();
    let details = [];
    try {
      const infoService = await server.getPrimaryService("device_information");
      const manuChar = await infoService.getCharacteristic("manufacturer_name_string").catch(() => null);
      const modelChar = await infoService.getCharacteristic("model_number_string").catch(() => null);
      if (manuChar) details.push(`Manufacturer: ${new TextDecoder().decode((await manuChar.readValue()).buffer)}`);
      if (modelChar) details.push(`Model: ${new TextDecoder().decode((await modelChar.readValue()).buffer)}`);
    } catch { /* device doesn't expose standard info — pairing still succeeded */ }

    statusEl.textContent = `✅ Connected: ${btDeviceName}` +
      (details.length ? ` — ${details.join(", ")}` : " (no standard info service — enter the reading manually below)");
    toast(`Bluetooth paired: ${btDeviceName}`);

    btDevice.addEventListener("gattserverdisconnected", () => {
      statusEl.textContent = "Disconnected";
    });
  } catch (e) {
    // User cancelling the picker also lands here — not a real error.
    if (e.name !== "NotFoundError") statusEl.textContent = `Connection failed: ${e.message}`;
    else statusEl.textContent = "Not connected";
  }
}
$("cd-bt-connect-btn").addEventListener("click", connectBluetooth);

async function testWifiDevice() {
  const ip = $("cd-wifi-ip").value.trim();
  const statusEl = $("cd-wifi-status");
  if (!ip) { statusEl.textContent = "Enter the device's IP address first."; return; }
  statusEl.textContent = "Testing…";
  try {
    // Best-effort reachability check — we don't know this device's actual
    // API, so this only confirms something answers at that address on the
    // local network. A device-specific integration is the next step once
    // you know the exact hardware and its API/format.
    await fetch(`http://${ip}`, { mode: "no-cors", signal: AbortSignal.timeout(4000) });
    statusEl.textContent = `✅ ${ip} responded — device is reachable on the network.`;
    btDeviceName = btDeviceName || `WiFi device (${ip})`;
  } catch {
    statusEl.textContent = `❌ Could not reach ${ip} — check it's on the same WiFi network.`;
  }
}
$("cd-wifi-test-btn").addEventListener("click", testWifiDevice);

function renderReadingsList() {
  const list = $("cd-readings-list");
  if (!pendingReadings.length) { list.innerHTML = `<li class="cd-muted">No readings added yet</li>`; return; }
  list.innerHTML = pendingReadings.map((r, i) => `
    <li>${escapeHtml(r.field_name)} — R: ${escapeHtml(r.right_value || "—")}, L: ${escapeHtml(r.left_value || "—")}
      <button data-remove="${i}" class="cd-btn-secondary" style="margin-left:8px; padding:2px 8px; font-size:11px;">✕</button>
    </li>`).join("");
  list.querySelectorAll("[data-remove]").forEach(btn => {
    btn.addEventListener("click", () => {
      pendingReadings.splice(parseInt(btn.dataset.remove), 1);
      renderReadingsList();
    });
  });
}

$("cd-add-reading-form").addEventListener("submit", e => {
  e.preventDefault();
  const field = $("cd-reading-field").value.trim();
  if (!field) return;
  pendingReadings.push({
    field_name: field,
    right_value: $("cd-reading-right").value.trim(),
    left_value: $("cd-reading-left").value.trim(),
  });
  $("cd-add-reading-form").reset();
  renderReadingsList();
});

$("cd-generate-report-btn").addEventListener("click", async () => {
  const statusEl = $("cd-report-status");
  if (!currentPatientId) { toast("Select a patient from the top bar first"); return; }
  if (!pendingReadings.length) { statusEl.textContent = "Add at least one reading first."; return; }
  statusEl.textContent = "Generating…";
  try {
    const res = await req("/exam/device-report", { method: "POST", body: JSON.stringify({
      patient_id: currentPatientId,
      device_name: btDeviceName,
      readings: pendingReadings,
    })});
    statusEl.innerHTML = `✅ Report saved to patient record. <a href="${BASE}${res.download_url}" target="_blank" style="color:#4fb0ff">Download PDF</a>`;
    toast("Report generated and saved to patient record");
    pendingReadings = [];
    renderReadingsList();
  } catch (e) {
    statusEl.textContent = `Could not generate report: ${e.message}`;
  }
});

// ── CareFlow tab: A39 Orchestrator / A40 Health / A41 Context / A04 / A11 / A12 / A09 ──
function escapeHtmlCf(s) { return escapeHtml(String(s ?? "")); }

async function loadCareFlowView() {
  // Clinic-wide agent health — independent of which patient is selected.
  try {
    const health = await req("/orchestrator/health");
    const rows = health.agents || [];
    $("cf-agent-health").innerHTML = rows.length
      ? `<table class="cd-table"><thead><tr><th>Agent</th><th>Calls</th><th>Errors</th><th>Avg latency</th><th>Status</th></tr></thead><tbody>` +
        rows.map(r => `<tr>
            <td>${escapeHtmlCf(r.agent_id)}</td><td>${r.total_calls}</td><td>${r.error_count}</td>
            <td>${Math.round(r.avg_latency_ms || 0)}ms</td>
            <td>${r.health === "degraded" ? "🔴 degraded" : "🟢 healthy"}</td>
          </tr>`).join("") + `</tbody></table>`
      : `<span class="cd-muted">No agent calls logged yet — health data appears once agents start running.</span>`;
  } catch (e) {
    $("cf-agent-health").innerHTML = `<span class="cd-muted">Could not load: ${escapeHtmlCf(e.message)}</span>`;
  }

  try {
    const { metrics } = await req("/orchestrator/analytics");
    const labels = {
      registered_patients: "Patients",
      patients_registered_last_30_days: "New patients (30d)",
      exam_findings_last_30_days: "Exam findings (30d)",
      open_care_gaps: "Open care gaps",
      active_medications: "Active medication orders",
      pending_soap_notes: "SOAP notes awaiting review",
      draft_referrals: "Referrals awaiting review",
      pending_coding_suggestions: "Coding suggestions awaiting review",
      agent_calls_last_30_days: "Agent calls (30d)",
      agent_errors_last_30_days: "Agent errors (30d)",
      scheduled_video_sessions: "Scheduled video visits",
    };
    $("cf-ops-analytics").innerHTML = `<ul class="cd-list">` +
      Object.entries(labels).map(([key, label]) =>
        `<li>${escapeHtmlCf(label)}: <b>${Number(metrics[key] || 0)}</b></li>`
      ).join("") + `</ul>`;
  } catch (e) {
    $("cf-ops-analytics").innerHTML = `<span class="cd-muted">Could not load: ${escapeHtmlCf(e.message)}</span>`;
  }

  try {
    const review = await req("/orchestrator/compliance");
    const pending = review.pending_review || [];
    const rows = pending.slice(0, 10).map(item =>
      `<li>${escapeHtmlCf(item.record_type)} #${item.record_id} — patient #${item.patient_id} — awaiting clinician review</li>`
    ).join("");
    $("cf-compliance-review").innerHTML =
      `<p><b>${Number(review.pending_review_count || 0)}</b> clinical outputs await approval; ` +
      `${(review.context_access || []).length} recent context-access records and ` +
      `${(review.orchestrator_events || []).length} orchestration events available.</p>` +
      (rows ? `<ul class="cd-list">${rows}</ul>` : `<span class="cd-muted">No pending clinical approvals.</span>`) +
      `<small class="cd-muted">${escapeHtmlCf(review.scope_note)}</small>`;
  } catch (e) {
    $("cf-compliance-review").innerHTML = `<span class="cd-muted">Could not load: ${escapeHtmlCf(e.message)}</span>`;
  }

  if (!currentPatientId) {
    $("cf-no-patient").style.display = "";
    $("cf-patient-content").style.display = "none";
    return;
  }
  $("cf-no-patient").style.display = "none";
  $("cf-patient-content").style.display = "";
  const pid = currentPatientId;

  // A39 — orchestrator activity feed for this patient
  try {
    const { events } = await req(`/orchestrator/events?patient_id=${pid}`);
    $("cf-orchestrator-events").innerHTML = events.length
      ? `<ul class="cd-list">` + events.map(e => {
          const agents = JSON.parse(e.agents_run || "[]").join(" → ");
          return `<li><b>${escapeHtmlCf(e.event_type)}</b> (${agents || "no agent"}) — ${escapeHtmlCf(e.summary)}
                   <span class="cd-muted"> · ${escapeHtmlCf(e.created_at)}</span></li>`;
        }).join("") + `</ul>`
      : `<span class="cd-muted">No orchestrated events yet for this patient — they appear automatically as symptoms/exams are recorded.</span>`;
  } catch (e) {
    $("cf-orchestrator-events").innerHTML = `<span class="cd-muted">Could not load: ${escapeHtmlCf(e.message)}</span>`;
  }

  // A12 — open care gaps
  try {
    const { care_gaps } = await req(`/care-gaps?patient_id=${pid}`);
    $("cf-care-gaps").innerHTML = care_gaps.length
      ? `<ul class="cd-list">` + care_gaps.map(g =>
          `<li>${g.severity === "priority" ? "🔴" : "🟡"} <b>${escapeHtmlCf(g.gap_type)}</b> — ${escapeHtmlCf(g.description)}
             <button class="cd-btn-ghost small" onclick="window.__cfResolveGap(${g.id})">Mark resolved</button></li>`
        ).join("") + `</ul>`
      : `<span class="cd-muted">No open gaps 🎉</span>`;
  } catch (e) {
    $("cf-care-gaps").innerHTML = `<span class="cd-muted">Could not load.</span>`;
  }

  // A11 — referrals
  try {
    const { referrals } = await req(`/referrals?patient_id=${pid}`);
    $("cf-referrals").innerHTML = referrals.length
      ? `<ul class="cd-list">` + referrals.map(r =>
          `<li><b>${escapeHtmlCf(r.specialist_type)}</b> — ${escapeHtmlCf(r.status)}
             <details><summary>View draft</summary><pre style="white-space:pre-wrap">${escapeHtmlCf(r.draft_letter)}</pre></details>
             ${r.status === "draft" ? `<button class="cd-btn-ghost small" onclick="window.__cfApproveReferral(${r.id})">Approve</button>` : ""}</li>`
        ).join("") + `</ul>`
      : `<span class="cd-muted">No referrals drafted for this patient.</span>`;
  } catch (e) {
    $("cf-referrals").innerHTML = `<span class="cd-muted">Could not load.</span>`;
  }

  // A04 — medications
  try {
    const { medications } = await req(`/medications/${pid}`);
    $("cf-medications").innerHTML = medications.length
      ? `<ul class="cd-list">` + medications.map(m =>
          `<li><b>${escapeHtmlCf(m.drug_name)}</b> — ${escapeHtmlCf(m.dosage)}, ${escapeHtmlCf(m.frequency)}</li>`
        ).join("") + `</ul>`
      : `<span class="cd-muted">No active medications on file.</span>`;
  } catch (e) {
    $("cf-medications").innerHTML = `<span class="cd-muted">Could not load.</span>`;
  }

  // A09 — SOAP notes
  try {
    const { soap_notes } = await req(`/exam/${pid}/soap-notes`);
    $("cf-soap-notes").innerHTML = soap_notes.length
      ? `<ul class="cd-list">` + soap_notes.map(n =>
          `<li>${n.approved ? "✅ approved" : "⏳ pending your approval"} · ${escapeHtmlCf(n.created_at)}
             <details><summary>View draft</summary>
               <p><b>S:</b> ${escapeHtmlCf(n.subjective)}</p><p><b>O:</b> ${escapeHtmlCf(n.objective)}</p>
               <p><b>A:</b> ${escapeHtmlCf(n.assessment)}</p><p><b>P:</b> ${escapeHtmlCf(n.plan)}</p>
             </details>
             ${!n.approved ? `<button class="cd-btn-ghost small" onclick="window.__cfApproveSoap(${n.id})">Approve</button>` : ""}</li>`
        ).join("") + `</ul>`
      : `<span class="cd-muted">No AI-drafted notes yet. <button class="cd-btn-secondary" onclick="window.__cfGenerateSoap(${pid})">Generate one now</button></span>`;
  } catch (e) {
    $("cf-soap-notes").innerHTML = `<span class="cd-muted">Could not load.</span>`;
  }
}

$("cf-view-context-btn")?.addEventListener("click", async () => {
  if (!currentPatientId) return;
  const pre = $("cf-context-json");
  if (pre.style.display !== "none") { pre.style.display = "none"; return; }
  try {
    const ctx = await req(`/orchestrator/context/${currentPatientId}`);
    pre.textContent = JSON.stringify(ctx, null, 2);
    pre.style.display = "";
  } catch (e) {
    pre.textContent = `Could not load: ${e.message}`;
    pre.style.display = "";
  }
});

$("cf-visit-prep-btn")?.addEventListener("click", async () => {
  if (!currentPatientId) return;
  const button = $("cf-visit-prep-btn");
  const output = $("cf-visit-prep");
  button.disabled = true;
  output.textContent = "Preparing checklist…";
  try {
    const prep = await req(`/orchestrator/visit-companion/${currentPatientId}`);
    const appointment = prep.appointment
      ? `<p><b>Appointment:</b> ${escapeHtmlCf(prep.appointment.type)} — ` +
        `${escapeHtmlCf(prep.appointment.scheduled_at || prep.appointment.requested_datetime || "time not recorded")}</p>`
      : "";
    output.innerHTML = `${appointment}<p>${escapeHtmlCf(prep.appointment_note)}</p>` +
      `<ul class="cd-list">${prep.checklist.map(item => `<li>${escapeHtmlCf(item)}</li>`).join("")}</ul>`;
  } catch (e) {
    output.textContent = `Could not prepare checklist: ${e.message}`;
  } finally {
    button.disabled = false;
  }
});

// Inline action handlers (kept on window since they're invoked from
// dynamically-generated onclick="" attributes above)
window.__cfResolveGap = async (gapId) => {
  try { await req(`/care-gaps/${gapId}/resolve`, { method: "POST" }); toast("Gap marked resolved"); loadCareFlowView(); }
  catch (e) { toast(`Failed: ${e.message}`); }
};
window.__cfApproveReferral = async (referralId) => {
  try { await req(`/referrals/${referralId}/approve`, { method: "POST", body: JSON.stringify({}) }); toast("Referral approved"); loadCareFlowView(); }
  catch (e) { toast(`Failed: ${e.message}`); }
};
window.__cfApproveSoap = async (noteId) => {
  try { await req(`/exam/soap-note/${noteId}/approve`, { method: "POST" }); toast("SOAP note approved"); loadCareFlowView(); }
  catch (e) { toast(`Failed: ${e.message}`); }
};
window.__cfGenerateSoap = async (patientId) => {
  try { await req(`/exam/${patientId}/soap-note`, { method: "POST" }); toast("SOAP note drafted"); loadCareFlowView(); }
  catch (e) { toast(`Failed: ${e.message}`); }
};
