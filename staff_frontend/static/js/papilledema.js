import { BASE } from "./api.js";
import {
  readStaffSession, staffSessionHeaders, validateStaffSession,
} from "./staff-session.js";

const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const patientId = params.get("patient_id");
const patientName = params.get("name") || "";

const adminSession = readStaffSession("admin");
if (!adminSession) {
  location.href = "admin.html";
} else {
  validateStaffSession("admin", adminSession).catch(() => {
    location.href = "admin.html";
  });
  const expiresAt = Date.parse(adminSession.expires_at);
  if (Number.isFinite(expiresAt)) {
    window.setTimeout(() => { location.href = "admin.html"; }, Math.max(0, expiresAt - Date.now()));
  }
}

$("pd-patient-bar").textContent = patientId
  ? `Patient: ${patientName || "—"} (#${patientId}) — result will be saved to their exam record`
  : "No patient linked — result won't be saved to a record";

let selectedEye = "right";

document.querySelectorAll(".pd-eye-pill").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".pd-eye-pill").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    selectedEye = btn.dataset.eye;
  });
});

async function pdReq(path, opts = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: { ...staffSessionHeaders("admin"), ...(opts.headers || {}) },
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try { const b = await res.json(); msg = b.detail || msg; } catch {}
    throw new Error(msg);
  }
  return res.json();
}

// ── Model info sidebar ─────────────────────────────────────────────────
async function loadModelInfo() {
  try {
    const info = await pdReq("/papilledema/info");
    $("pd-model-version").textContent = info.version;
    $("pd-model-name").textContent = info.name.replace("NeuroVista ", "");
    $("pd-model-arch").textContent = info.architecture;
    $("pd-model-input").textContent = info.input_size;

    const classesEl = $("pd-classes");
    classesEl.innerHTML = info.classes.map(c => {
      const riskClass = c.risk.toLowerCase().includes("high") ? "high"
        : c.risk.toLowerCase().includes("moderate") ? "moderate" : "safe";
      const dotColor = riskClass === "high" ? "#ef4a5f" : riskClass === "moderate" ? "#f5a623" : "#1fbf75";
      return `
        <div class="pd-class-row">
          <span class="pd-class-dot" style="background:${dotColor}"></span>
          <span class="pd-class-name">${c.name}</span>
          <span class="pd-risk-badge ${riskClass}">${c.risk}</span>
        </div>`;
    }).join("");
  } catch (e) {
    $("pd-model-name").textContent = "Could not load";
  }
}
loadModelInfo();

// ── Upload & predict ────────────────────────────────────────────────────
const dropzone = $("pd-dropzone");
const fileInput = $("pd-file-input");

dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("dragover", e => { e.preventDefault(); dropzone.classList.add("drag-over"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag-over"));
dropzone.addEventListener("drop", e => {
  e.preventDefault();
  dropzone.classList.remove("drag-over");
  const file = e.dataTransfer?.files?.[0];
  if (file) runPrediction(file);
});
fileInput.addEventListener("change", () => {
  const file = fileInput.files?.[0];
  if (file) runPrediction(file);
  fileInput.value = "";
});

async function runPrediction(file) {
  if (!file.type.startsWith("image/")) {
    alert("Please choose a JPEG or PNG image.");
    return;
  }

  $("pd-result").style.display = "none";
  $("pd-loading").style.display = "block";

  const previewUrl = URL.createObjectURL(file);

  const form = new FormData();
  form.append("file", file);
  if (patientId) form.append("patient_id", patientId);
  if (selectedEye) form.append("eye", selectedEye);

  try {
    const res = await fetch(`${BASE}/papilledema/predict`, {
      method: "POST",
      headers: staffSessionHeaders("admin"),
      body: form,
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      throw new Error(b.detail || `HTTP ${res.status}`);
    }
    const result = await res.json();
    renderResult(result, previewUrl);
  } catch (e) {
    $("pd-loading").style.display = "none";
    alert(`Could not analyze image: ${e.message}`);
  }
}

function renderResult(result, previewUrl) {
  $("pd-loading").style.display = "none";
  const isPap = result.label.toLowerCase() === "papilledema";
  const labelClass = isPap ? "papilledema" : "normal";
  const badgeClass = isPap ? "high" : "safe";

  $("pd-result").innerHTML = `
    <div class="pd-result-head">
      <div>
        <div class="pd-result-label ${labelClass}">${result.label}</div>
        <div class="pd-confidence-label">Model confidence: ${result.confidence_pct}%</div>
      </div>
      <span class="pd-risk-badge ${badgeClass}">${result.risk}</span>
    </div>
    <div class="pd-confidence-bar-wrap">
      <div class="pd-confidence-bar-track">
        <div class="pd-confidence-bar-fill" style="width:${result.confidence_pct}%"></div>
      </div>
    </div>
    <img class="pd-result-preview" src="${previewUrl}" alt="Uploaded photo"/>
    ${patientId ? `<div class="pd-saved-note">✅ Saved to patient #${patientId}'s exam record (${selectedEye || "eye not specified"})</div>` : ""}
    <div class="pd-result-actions">
      <button id="pd-scan-another">📷 Scan Another Photo</button>
    </div>
  `;
  $("pd-result").style.display = "block";
  $("pd-scan-another").addEventListener("click", () => {
    $("pd-result").style.display = "none";
    fileInput.click();
  });
}
