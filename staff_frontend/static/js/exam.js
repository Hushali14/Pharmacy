import { BASE } from "./api.js";
import { Voice } from "./voice.js";
import {
  readStaffSession, staffSessionHeaders, validateStaffSession,
} from "./staff-session.js";

const voice = new Voice();
const $ = id => document.getElementById(id);

const params = new URLSearchParams(location.search);
let patientId = params.get("patient_id");
let patientName = params.get("name") || "";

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

// 3x3 grid order (row-major) and short on-screen labels for each cell.
const GAZE_GRID = [
  { pos: "up_left",    label: "↖ Up-Left" },
  { pos: "up",          label: "↑ Up" },
  { pos: "up_right",   label: "↗ Up-Right" },
  { pos: "left",        label: "← Left" },
  { pos: "primary",     label: "● Primary" },
  { pos: "right",       label: "→ Right" },
  { pos: "down_left",  label: "↙ Down-Left" },
  { pos: "down",        label: "↓ Down" },
  { pos: "down_right", label: "↘ Down-Right" },
];

async function examReq(path, opts = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      ...staffSessionHeaders("admin"),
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

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

// Common fields, just for the manual-entry autocomplete suggestions.
const FIELD_SUGGESTIONS = [
  "Vision Unaided Distance", "Vision Unaided Near", "Vision With Pinhole",
  "Vision Corrected", "Cycloplegic Refraction", "Power of Glasses",
  "Near Point of Convergence", "Near Point of Accommodation", "IPD",
  "Head Posture", "Movements", "Inferior Oblique", "Superior Oblique",
  "Nystagmus", "Fixation", "Maddox Wing", "Maddox Rod",
  "PBCT Distance", "PBCT Near", "AC/A Ratio",
  "Fusional Amplitude Convergence", "Fusional Amplitude Divergence",
  "Stereopsis Distance", "Stereopsis Near", "Worth Four Dot Test",
  "Bagolini Test", "Randot Stereoacuity", "Lids", "Sclera", "Cornea",
  "Anterior Chamber", "Iris", "Pupil", "Lens", "Anterior Vitreous Cell",
  "Cup", "C:D Ratio", "Neuro Retinal Rim", "Colour of Disc", "Retina",
  "Macula", "Foveal Reflex",
  "Fundus (all sub-fields)",
  "Diagnosis",
];

// "Fundus" isn't saved as its own field — picking it expands into all of
// its sub-fields at once, since a doctor thinks of it as one exam step.
const GROUPED_FIELDS = {
  fundus: ["Cup", "C:D Ratio", "Neuro Retinal Rim", "Colour of Disc",
           "Anterior Vitreous Cell", "Retina", "Macula", "Foveal Reflex"],
};

function addLogBubble(role, text) {
  const log = $("exam-log");
  const el = document.createElement("div");
  el.className = `exam-log-bubble ${role}`;
  el.textContent = text;
  log.appendChild(el);
  log.scrollTop = log.scrollHeight;
}

async function speak(text) {
  try {
    const res = await fetch(`${BASE}/tts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, lang: "hinglish" }),
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    audio.play().catch(() => {});
    audio.onended = () => URL.revokeObjectURL(url);
  } catch { /* voice is a nice-to-have here, never block on it */ }
}

function renderFindings(findings) {
  const container = $("exam-findings-table");
  if (!findings || !findings.length) {
    container.innerHTML = `<p class="admin-muted">No findings captured yet.</p>`;
    return;
  }
  container.innerHTML = `
    <table class="exam-table">
      <thead><tr><th>Field</th><th>Right Eye</th><th>Left Eye</th><th></th></tr></thead>
      <tbody>
        ${findings.map(f => `
          <tr>
            <td>${escapeHtml(f.field_name)}</td>
            <td>${escapeHtml(f.right_value) || "—"}</td>
            <td>${escapeHtml(f.left_value) || "—"}</td>
            <td class="exam-source">${f.source === "voice" ? "🎙️" : f.source === "ai_screening" ? "🧠" : "✍️"}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>
  `;
}

async function loadFindings() {
  try {
    const r = await examReq(`/exam/${patientId}`);
    renderFindings(r.findings);
  } catch (e) {
    $("exam-findings-table").innerHTML = `<p class="admin-error">⚠️ ${escapeHtml(e.message)}</p>`;
  }
}

// ── 9-Gaze photo grid ───────────────────────────────────────────────────
let lastGazePhotos = [];
let gazeObjectUrls = [];
let recenterObjectUrl = null;

async function fetchGazePhotoUrl(position) {
  const response = await fetch(`${BASE}/exam/gaze-photo-file/${patientId}/${position}`, {
    headers: staffSessionHeaders("admin"),
  });
  if (!response.ok) throw new Error(`Could not load photo (${response.status}).`);
  return URL.createObjectURL(await response.blob());
}

function renderGazeGrid(photos) {
  gazeObjectUrls.forEach(URL.revokeObjectURL);
  gazeObjectUrls = [];
  lastGazePhotos = photos || [];
  const byPos = {};
  (photos || []).forEach(p => { byPos[p.position] = p; });

  const grid = $("gaze-grid");
  grid.innerHTML = "";
  GAZE_GRID.forEach(({ pos, label }) => {
    const cell = document.createElement("div");
    const photo = byPos[pos];
    cell.className = "gaze-cell" + (photo ? " filled" : "");

    if (photo) {
      cell.title = `Drag to move, or tap to open crop tool for "${label}"`;
      cell.draggable = true;
      const cropPct = Math.round((photo.crop_y ?? 0.3) * 100);
      cell.innerHTML = `
        <img alt="${escapeHtml(label)}" style="object-position: center ${cropPct}%" draggable="false"/>
        <div class="gaze-cell-label">${escapeHtml(label)}</div>
        <button class="gaze-cell-reassign" title="Move to a different position">↻</button>
        <button class="gaze-cell-replace" title="Replace this photo">📷</button>
      `;
      cell.querySelector(".gaze-cell-reassign").addEventListener("click", (e) => {
        e.stopPropagation();
        reassignGazePhoto(pos);
      });
      cell.querySelector(".gaze-cell-replace").addEventListener("click", (e) => {
        e.stopPropagation();
        openCellPicker(pos);
      });
      cell.addEventListener("click", () => openRecenterModal(pos));
      cell.addEventListener("dragstart", (e) => {
        e.dataTransfer.setData("application/x-gaze-position", pos);
        e.dataTransfer.effectAllowed = "move";
      });
    } else {
      cell.title = `Tap to add a photo for "${label}"`;
      cell.innerHTML = `<div class="gaze-cell-placeholder">${escapeHtml(label)}<br/>📷 tap to add<br/><span class="gaze-drop-hint">or drop image here</span></div>`;
      cell.addEventListener("click", () => openCellPicker(pos));
    }

    // Drag-and-drop: dropping a photo dragged FROM another cell moves it
    // here; dropping an image file from the desktop saves it here directly.
    cell.addEventListener("dragover", (e) => {
      e.preventDefault();
      e.stopPropagation();
      cell.classList.add("drag-over");
    });
    cell.addEventListener("dragleave", () => cell.classList.remove("drag-over"));
    cell.addEventListener("drop", (e) => {
      e.preventDefault();
      e.stopPropagation();
      cell.classList.remove("drag-over");
      const fromPos = e.dataTransfer?.getData("application/x-gaze-position");
      if (fromPos) { moveGazePhoto(fromPos, pos); return; }
      const file = e.dataTransfer?.files?.[0];
      if (file && file.type.startsWith("image/")) uploadGazePhoto(file, pos);
    });

    grid.appendChild(cell);
    if (photo) {
      const image = cell.querySelector("img");
      fetchGazePhotoUrl(pos).then(url => {
        if (!image.isConnected) {
          URL.revokeObjectURL(url);
          return;
        }
        image.src = url;
        gazeObjectUrls.push(url);
      }).catch(error => {
        image.alt = error.message;
      });
    }
  });

  // Fallback: dropping anywhere in the grid's gaps (not on a specific
  // cell) goes through AI auto-placement instead of a fixed position.
  grid.ondragover = (e) => { e.preventDefault(); grid.classList.add("drag-over"); };
  grid.ondragleave = () => grid.classList.remove("drag-over");
  grid.ondrop = (e) => {
    e.preventDefault();
    grid.classList.remove("drag-over");
    const file = e.dataTransfer?.files?.[0];
    if (file && file.type.startsWith("image/")) uploadGazePhoto(file);
  };
}

// Shared hidden file input, retargeted per click — this is what lets a tap
// on a specific grid cell open the camera and save straight to that slot.
let pendingCellPosition = null;
function openCellPicker(pos) {
  pendingCellPosition = pos;
  $("gaze-cell-input").click();
}

// ── Drag-to-crop: doctor drags a square box over the full photo to frame
// the eyes — same math both for the CSS on-screen crop and the server-side
// PDF crop, since both read the same crop_y value. ────────────────────────
let recenterPosition = null;
let cropBoxState = { maxTopPx: 0, topPx: 0, dragging: false, startY: 0, startTop: 0 };

function openRecenterModal(pos) {
  recenterPosition = pos;
  const photo = (lastGazePhotos || []).find(p => p.position === pos);
  const initialCropY = photo?.crop_y ?? 0.3;

  const img = $("gaze-recenter-img");
  const box = $("gaze-crop-box");
  img.removeAttribute("src");
  if (recenterObjectUrl) URL.revokeObjectURL(recenterObjectUrl);
  recenterObjectUrl = null;
  $("gaze-recenter-modal").style.display = "flex";
  const setup = () => {
    const renderedW = img.clientWidth;
    const renderedH = img.clientHeight;
    const boxH = Math.min(renderedW, renderedH); // square box, capped to image bounds
    cropBoxState.maxTopPx = Math.max(0, renderedH - boxH);
    cropBoxState.topPx = cropBoxState.maxTopPx * initialCropY;
    box.style.height = `${boxH}px`;
    box.style.top = `${cropBoxState.topPx}px`;
  };
  fetchGazePhotoUrl(pos).then(url => {
    if (recenterPosition !== pos) {
      URL.revokeObjectURL(url);
      return;
    }
    recenterObjectUrl = url;
    img.onload = setup;
    img.src = url;
    if (img.complete) setup();
  }).catch(error => {
    $("gaze-recenter-modal").style.display = "none";
    alert(error.message);
  });
}

function closeRecenterModal() {
  $("gaze-recenter-modal").style.display = "none";
  recenterPosition = null;
  $("gaze-recenter-img").removeAttribute("src");
  if (recenterObjectUrl) URL.revokeObjectURL(recenterObjectUrl);
  recenterObjectUrl = null;
}

function onCropDragStart(e) {
  const box = $("gaze-crop-box");
  cropBoxState.dragging = true;
  box.classList.add("dragging");
  cropBoxState.startY = e.touches?.[0]?.clientY ?? e.clientY;
  cropBoxState.startTop = cropBoxState.topPx;
  e.preventDefault();
}
function onCropDragMove(e) {
  if (!cropBoxState.dragging) return;
  const clientY = e.touches?.[0]?.clientY ?? e.clientY;
  const delta = clientY - cropBoxState.startY;
  let top = cropBoxState.startTop + delta;
  top = Math.max(0, Math.min(cropBoxState.maxTopPx, top));
  cropBoxState.topPx = top;
  $("gaze-crop-box").style.top = `${top}px`;
  e.preventDefault();
}
function onCropDragEnd() {
  cropBoxState.dragging = false;
  $("gaze-crop-box")?.classList.remove("dragging");
}

function nudgeCropBox(direction) {
  const step = Math.max(20, cropBoxState.maxTopPx * 0.12); // ~12% per tap, min 20px
  let top = cropBoxState.topPx + direction * step;
  top = Math.max(0, Math.min(cropBoxState.maxTopPx, top));
  cropBoxState.topPx = top;
  $("gaze-crop-box").style.top = `${top}px`;
}

async function confirmCrop() {
  const pos = recenterPosition;
  const cropY = cropBoxState.maxTopPx > 0 ? cropBoxState.topPx / cropBoxState.maxTopPx : 0.5;
  closeRecenterModal();

  try {
    const r = await examReq("/exam/gaze-photo/crop", {
      method: "POST",
      body: JSON.stringify({ patient_id: Number(patientId), position: pos, crop_y: cropY }),
    });
    renderGazeGrid(r.photos);
  } catch (e2) {
    alert(`Could not update crop: ${e2.message}`);
  }
}

async function loadGazePhotos() {
  try {
    const r = await examReq(`/exam/gaze-photos/${patientId}`);
    renderGazeGrid(r.photos);
  } catch (e) {
    // Non-critical on first load — grid just stays empty.
  }
}

async function uploadGazePhoto(file, targetPosition = null) {
  const statusEl = $("gaze-upload-status");
  statusEl.style.display = "block";
  statusEl.textContent = targetPosition
    ? `Saving photo to "${(GAZE_GRID.find(g => g.pos === targetPosition) || {}).label || targetPosition}"…`
    : `Uploading & identifying gaze direction for "${file.name}"…`;

  const form = new FormData();
  form.append("patient_id", String(patientId));
  form.append("file", file);
  if (targetPosition) form.append("position", targetPosition);

  try {
    const res = await fetch(`${BASE}/exam/gaze-photo`, {
      method: "POST",
      headers: staffSessionHeaders("admin"),
      body: form,
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      throw new Error(b.detail || `HTTP ${res.status}`);
    }
    const r = await res.json();
    const label = (GAZE_GRID.find(g => g.pos === r.position) || {}).label || r.position;
    statusEl.textContent = targetPosition
      ? `✅ Saved to "${label}"`
      : `✅ Placed in "${label}"${r.confidence === "low" ? " (low confidence — please check)" : ""}`;
    renderGazeGrid(r.photos);
  } catch (e) {
    statusEl.textContent = `⚠️ Could not process "${file.name}": ${e.message}`;
  }
}

async function moveGazePhoto(fromPosition, toPosition) {
  if (!fromPosition || !toPosition || fromPosition === toPosition) return;
  try {
    const r = await examReq("/exam/gaze-photo/reassign", {
      method: "POST",
      body: JSON.stringify({ patient_id: Number(patientId), from_position: fromPosition, to_position: toPosition }),
    });
    renderGazeGrid(r.photos);
  } catch (e) {
    alert(`Could not move photo: ${e.message}`);
  }
}

async function reassignGazePhoto(fromPosition) {
  const label = GAZE_GRID.map(g => `${g.pos} = ${g.label}`).join("\n");
  const to = prompt(`Move this photo to which position? Type one of:\n\n${label}`, fromPosition);
  if (!to) return;
  moveGazePhoto(fromPosition, to.trim());
}

async function downloadExamPdf() {
  const btn = $("exam-pdf-btn");
  const original = btn.textContent;
  btn.textContent = "⏳ Preparing..."; btn.disabled = true;
  try {
    const res = await fetch(`${BASE}/admin/patients/${patientId}/report/exam`, {
      headers: staffSessionHeaders("admin"),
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
    btn.textContent = original; btn.disabled = false;
  }
}

async function downloadGazePdf() {
  const btn = $("gaze-pdf-btn");
  const original = btn.textContent;
  btn.textContent = "⏳ Preparing..."; btn.disabled = true;
  try {
    const res = await fetch(`${BASE}/admin/patients/${patientId}/report/gaze`, {
      headers: staffSessionHeaders("admin"),
    });
    if (!res.ok) {
      const b = await res.json().catch(() => ({}));
      throw new Error(b.detail || `HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `gaze_grid_${patientId}.pdf`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  } catch (e) {
    alert(`Could not download PDF: ${e.message}`);
  } finally {
    btn.textContent = original; btn.disabled = false;
  }
}

async function completeCheckupAndDownloadReport() {
  const btn = $("exam-complete-checkup-btn");
  const original = btn.textContent;
  btn.disabled = true;
  btn.textContent = "⏳ Generating report...";
  try {
    const report = await examReq(`/admin/patients/${patientId}/report/checkup`, { method: "POST" });
    const response = await fetch(
      `${BASE}/admin/patients/${patientId}/report/checkup/${report.file_id}`,
      { headers: staffSessionHeaders("admin") },
    );
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || `HTTP ${response.status}`);
    }
    const url = URL.createObjectURL(await response.blob());
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = report.file_name;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    addLogBubble("ai", "Checkup report generated and saved. You can view it later in Admin → Reports → Patient files.");
  } catch (error) {
    alert(`Could not complete the checkup report: ${error.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = original;
  }
}

// ── One-time UI wiring, run once a patient ID is confirmed (either from the
// URL, or typed into the standalone ID gate). ──────────────────────────────
let uiInitialized = false;
function initExamUI() {
  $("exam-patient-name").textContent = patientName ? `Exam — ${patientName}` : `Exam — Patient #${patientId}`;
  $("exam-patient-meta").textContent = `Patient #${patientId}`;
  try {
    const papLink = $("exam-papilledema-link");
    const papUrl = `papilledema.html?patient_id=${patientId}&name=${encodeURIComponent(patientName || "")}`;
    papLink.href = papUrl;
    papLink.addEventListener("click", (e) => {
      e.preventDefault();
      location.href = papUrl;
    });
  } catch (e) {
    console.error("Could not wire papilledema link:", e);
  }
  loadFindings();
  loadGazePhotos();
  if (uiInitialized) return;
  uiInitialized = true;

  const dl = $("exam-field-suggestions");
  FIELD_SUGGESTIONS.forEach(f => {
    const opt = document.createElement("option");
    opt.value = f;
    dl.appendChild(opt);
  });

  // Mic capture
  let listening = false;
  $("exam-mic-btn").addEventListener("click", async () => {
    if (listening) return;
    if (!voice.rec) {
      $("exam-mic-status").textContent = "⚠️ Mic not supported in this browser — use Chrome, or type below.";
      return;
    }
    listening = true;
    $("exam-mic-btn").classList.add("listening");
    $("exam-mic-status").textContent = "🎙️ Listening… speak the finding now.";

    const transcript = await voice.listen("en");

    listening = false;
    $("exam-mic-btn").classList.remove("listening");

    if (!transcript || !transcript.trim()) {
      $("exam-mic-status").textContent = "Didn't catch that — tap the mic and try again.";
      return;
    }

    $("exam-mic-status").textContent = "Tap the mic and speak a finding — e.g. \"left ka vision 6/9, right ka 6/6\"";
    addLogBubble("doctor", transcript);

    try {
      const r = await examReq("/exam/voice-note", {
        method: "POST",
        body: JSON.stringify({ patient_id: Number(patientId), transcript }),
      });
      addLogBubble("ai", r.confirmation);
      speak(r.confirmation);
      renderFindings(r.all_findings);
    } catch (e) {
      addLogBubble("ai", `⚠️ Couldn't save that: ${e.message}`);
    }
  });

  // Manual entry
  $("exam-manual-toggle-btn").addEventListener("click", () => {
    const panel = $("exam-manual-panel");
    panel.style.display = panel.style.display === "none" ? "block" : "none";
  });

  function isGroupTrigger(value) {
    const key = value.trim().toLowerCase().replace(/\s*\(.*\)\s*$/, ""); // strip "(all sub-fields)"
    return GROUPED_FIELDS[key] ? key : null;
  }

  function showGroupPanel(groupKey) {
    $("manual-single-row").style.display = "none";
    $("manual-save-btn").style.display = "none";
    $("manual-group-panel").style.display = "block";

    const rowsWrap = $("manual-group-rows");
    rowsWrap.innerHTML = "";
    GROUPED_FIELDS[groupKey].forEach(subField => {
      const row = document.createElement("div");
      row.className = "exam-manual-group-row";
      row.innerHTML = `
        <label>${escapeHtml(subField)}</label>
        <div class="exam-manual-row">
          <input type="text" class="group-single" data-field="${escapeHtml(subField)}" placeholder="Single value / one-sided"/>
          <input type="text" class="group-right" data-field="${escapeHtml(subField)}" placeholder="Right eye"/>
          <input type="text" class="group-left" data-field="${escapeHtml(subField)}" placeholder="Left eye"/>
        </div>`;
      rowsWrap.appendChild(row);
    });
  }

  function hideGroupPanel() {
    $("manual-single-row").style.display = "";
    $("manual-save-btn").style.display = "";
    $("manual-group-panel").style.display = "none";
    $("manual-field").value = "";
    $("manual-single").value = "";
    $("manual-right").value = "";
    $("manual-left").value = "";
  }

  $("manual-field").addEventListener("input", () => {
    const group = isGroupTrigger($("manual-field").value);
    if (group) showGroupPanel(group);
    else if ($("manual-group-panel").style.display !== "none") hideGroupPanel();
  });

  function normalizeManualEntryValues({ single_value = "", right_value = "", left_value = "" } = {}) {
    const single = single_value.trim();
    const right = right_value.trim();
    const left = left_value.trim();
    if (single && !right && !left) return { right_value: single, left_value: "" };
    return { right_value: right, left_value: left };
  }

  $("manual-group-cancel-btn").addEventListener("click", hideGroupPanel);

  $("manual-group-save-btn").addEventListener("click", async () => {
    const singles = Array.from(document.querySelectorAll(".group-single"));
    const rights = Array.from(document.querySelectorAll(".group-right"));
    const lefts = Array.from(document.querySelectorAll(".group-left"));
    const toSave = [];
    singles.forEach((s, i) => {
      const single_value = s.value.trim();
      const right_value = rights[i].value.trim();
      const left_value = lefts[i].value.trim();
      const normalized = normalizeManualEntryValues({ single_value, right_value, left_value });
      if (normalized.right_value || normalized.left_value) {
        toSave.push({ field_name: s.dataset.field, ...normalized });
      }
    });
    if (!toSave.length) { alert("Fill in at least one field before saving."); return; }

    try {
      let lastResult;
      for (const entry of toSave) {
        lastResult = await examReq("/exam/manual", {
          method: "POST",
          body: JSON.stringify({ patient_id: Number(patientId), ...entry }),
        });
      }
      renderFindings(lastResult.all_findings);
      hideGroupPanel();
    } catch (e) {
      alert(`Could not save: ${e.message}`);
    }
  });

  $("exam-manual-form").addEventListener("submit", async e => {
    e.preventDefault();
    const field_name = $("manual-field").value.trim();
    const right_value = $("manual-right").value.trim();
    const left_value = $("manual-left").value.trim();
    const single_value = $("manual-single").value.trim();
    if (!field_name) return;
    if (isGroupTrigger(field_name)) return; // handled by the group Save All button instead
    const normalized = normalizeManualEntryValues({ single_value, right_value, left_value });
    if (!normalized.right_value && !normalized.left_value) return;
    try {
      const r = await examReq("/exam/manual", {
        method: "POST",
        body: JSON.stringify({ patient_id: Number(patientId), field_name, ...normalized }),
      });
      $("manual-field").value = ""; $("manual-single").value = ""; $("manual-right").value = ""; $("manual-left").value = "";
      renderFindings(r.all_findings);
    } catch (e) {
      alert(`Could not save: ${e.message}`);
    }
  });

  $("exam-refresh-btn").addEventListener("click", loadFindings);
  $("exam-pdf-btn").addEventListener("click", downloadExamPdf);
  $("exam-complete-checkup-btn").addEventListener("click", completeCheckupAndDownloadReport);

  $("gaze-file-input").addEventListener("change", async e => {
    const files = Array.from(e.target.files || []);
    for (const file of files) {
      await uploadGazePhoto(file); // sequential — keeps the status line readable
    }
    e.target.value = ""; // allow re-selecting the same file later
  });

  $("gaze-cell-input").addEventListener("change", async e => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !pendingCellPosition) return;
    await uploadGazePhoto(file, pendingCellPosition);
    pendingCellPosition = null;
  });

  const cropBox = $("gaze-crop-box");
  cropBox.addEventListener("mousedown", onCropDragStart);
  cropBox.addEventListener("touchstart", onCropDragStart, { passive: false });
  window.addEventListener("mousemove", onCropDragMove);
  window.addEventListener("touchmove", onCropDragMove, { passive: false });
  window.addEventListener("mouseup", onCropDragEnd);
  window.addEventListener("touchend", onCropDragEnd);

  $("gaze-recenter-confirm").addEventListener("click", confirmCrop);
  $("gaze-recenter-close").addEventListener("click", closeRecenterModal);
  $("gaze-nudge-up").addEventListener("click", () => nudgeCropBox(-1));
  $("gaze-nudge-down").addEventListener("click", () => nudgeCropBox(1));
  $("gaze-recenter-modal").addEventListener("click", (e) => {
    if (e.target.id === "gaze-recenter-modal") closeRecenterModal(); // tap outside the card to cancel
  });

  $("gaze-pdf-btn").addEventListener("click", downloadGazePdf);
}

// ── Patient ID gate — doctor can jump in with just an ID, no need to go
// through the patient list first; this auto-fetches the record by ID. ────
async function loadPatientAndStart(id) {
  const errEl = $("exam-id-error");
  errEl.textContent = "";
  try {
    const record = await examReq(`/admin/patients/${id}`);
    patientId = String(id);
    patientName = record.patient?.child_name || "";
    $("exam-id-gate").style.display = "none";
    $("exam-main-layout").style.display = "";
    initExamUI();
  } catch (e) {
    errEl.textContent = /404|not found/i.test(e.message) ? "No patient found with that ID." : e.message;
  }
}

$("exam-id-form")?.addEventListener("submit", e => {
  e.preventDefault();
  const id = $("exam-id-input").value.trim();
  if (id) loadPatientAndStart(id);
});

if (patientId) {
  $("exam-main-layout").style.display = "";
  initExamUI();
} else {
  $("exam-id-gate").style.display = "block";
}

// ── Dark / Light theme toggle (shares the same saved preference) ──────────
(function initExamTheme() {
  let saved = "dark";
  try { saved = localStorage.getItem("neurovista-theme") || "dark"; } catch {}
  function apply(theme) {
    document.body.classList.toggle("theme-light", theme === "light");
    const btn = $("exam-theme-btn");
    if (btn) btn.textContent = theme === "light" ? "☀️" : "🌙";
    try { localStorage.setItem("neurovista-theme", theme); } catch {}
  }
  apply(saved);
  $("exam-theme-btn")?.addEventListener("click", () => {
    apply(document.body.classList.contains("theme-light") ? "dark" : "light");
  });
})();
