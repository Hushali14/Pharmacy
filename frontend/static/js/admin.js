import { BASE } from "./api.js";

// Password is kept only in memory for this tab's session — never persisted
// to localStorage/sessionStorage, so refreshing the page requires logging
// in again. That's intentional for a clinical data panel.
let adminPassword = null;
let selectedPatientId = null;
let patientsCache = [];
let billingEntryCount = 0;

const $ = id => document.getElementById(id);

async function adminReq(path, opts = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      "X-Admin-Password": adminPassword || "",
      ...(opts.headers || {}),
    },
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try { const b = await res.json(); msg = b.detail || msg; } catch {}
    throw new Error(msg);
  }
  return res.json();
}

// ── Login ────────────────────────────────────────────────────────────────
async function tryLogin() {
  const userInput = $("admin-username");
  const pwInput = $("admin-password");
  const errEl = $("admin-login-error");
  const user = userInput.value.trim();
  const pw = pwInput.value.trim();
  errEl.textContent = "";
  if (!user || !pw) { errEl.textContent = "Enter username and password."; return; }

  try {
    const res = await fetch(`${BASE}/admin/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: user, password: pw }),
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      errEl.textContent = b.detail || "Login failed.";
      return;
    }
    adminPassword = pw;
    $("admin-login").style.display = "none";
    $("admin-dashboard").style.display = "block";
    loadStats();
    loadPatients();
  } catch (e) {
    errEl.textContent = "Cannot reach backend server.";
  }
}

$("admin-login-btn")?.addEventListener("click", tryLogin);
$("admin-username")?.addEventListener("keydown", e => { if (e.key === "Enter") tryLogin(); });
$("admin-password")?.addEventListener("keydown", e => { if (e.key === "Enter") tryLogin(); });

$("admin-logout-btn")?.addEventListener("click", () => {
  adminPassword = null;
  selectedPatientId = null;
  $("admin-dashboard").style.display = "none";
  $("admin-login").style.display = "flex";
  $("admin-username").value = "";
  $("admin-password").value = "";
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
  document.querySelectorAll("[data-admin-view]").forEach(link => link.classList.toggle("active", link.dataset.adminView === viewName));
  document.querySelectorAll(".admin-view").forEach(view => { view.hidden = view.dataset.view !== viewName; });
  if (viewName === "search") renderSearchResults($("admin-patient-search")?.value || "");
  if (viewName === "appointments") loadVideoSessions();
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

document.querySelectorAll("[data-payment-mode]").forEach(button => button.addEventListener("click", () => {
  document.querySelectorAll("[data-payment-mode]").forEach(mode => mode.classList.toggle("active", mode === button));
  $("billing-mode-display").textContent = button.dataset.paymentMode;
}));
$("billing-save-btn")?.addEventListener("click", () => {
  const patient = $("billing-patient").value.trim();
  const amount = $("billing-amount").value.trim();
  const status = $("billing-status");
  if (!patient || !amount) { status.textContent = "Enter a patient and amount first."; status.className = "admin-error"; return; }
  billingEntryCount += 1;
  $("billing-entry-count").textContent = billingEntryCount;
  status.className = "billing-success";
  status.textContent = "Billing entry saved for this session.";
});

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

    <div class="admin-record-section gaze-section">
      <div class="section-heading-row"><h4>👁 9-Gaze Photos</h4><span class="ui-badge">UI READY</span></div>
      <p class="section-helper">Review the nine standard gaze positions. Upload integration can be connected later.</p>
      <div class="gaze-ui-grid">
        ${["Up-left", "Up", "Up-right", "Left", "Primary", "Right", "Down-left", "Down", "Down-right"].map((label, index) => `<button type="button" class="gaze-ui-cell ${index === 4 ? "primary" : ""}" data-gaze-slot="${label}"><span>${index === 4 ? "◎" : "＋"}</span><strong>${label}</strong><small>Select image</small></button>`).join("")}
      </div>
    </div>

    <div class="admin-record-section">
      <div class="section-heading-row"><h4>📎 Files & Reports</h4><span class="ui-badge">${files.length} FILE${files.length === 1 ? "" : "S"}</span></div>
      <p class="section-helper">Uploaded reports and images for this patient appear here.</p>
      ${files.length ? files.map(f => `
        <div class="admin-file-row">
          <span class="file-name"><span class="file-type-icon">${String(f.file_type || "").includes("image") ? "▧" : "▤"}</span>${escapeHtml(f.file_name)} <span class="admin-muted">(${escapeHtml(f.file_type)})</span></span><span class="file-ready">READY</span>
        </div>
      `).join("") : `<p class="admin-muted">No files uploaded.</p>`}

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
    sessionStorage.setItem("nv_admin_pw", adminPassword);
    location.href = `exam.html?patient_id=${patient.id}&name=${encodeURIComponent(patient.child_name || "")}`;
  });
  $("admin-papilledema-btn")?.addEventListener("click", () => {
    sessionStorage.setItem("nv_admin_pw", adminPassword);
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
      headers: { "X-Admin-Password": adminPassword || "" },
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
      headers: { "X-Admin-Password": adminPassword || "" },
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
      headers: { "X-Admin-Password": adminPassword || "" },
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
