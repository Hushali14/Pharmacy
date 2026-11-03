// Patient app: prescriptions + notifications from the doctor / pharmacy.
// Reads the signed-in user's token from localStorage (set by app.js at login) and
// only ever receives that user's own children's data from the server.
import { BASE } from "./api.js";

const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function when(s) {
  if (!s) return "";
  const h = +s.slice(11, 13), ap = h >= 12 ? "pm" : "am";
  return `${+s.slice(8, 10)} ${MON[+s.slice(5, 7) - 1]}, ${h % 12 || 12}:${s.slice(14, 16)} ${ap}`;
}
const dateOnly = s => s ? `${+s.slice(8, 10)} ${MON[+s.slice(5, 7) - 1]} ${s.slice(0, 4)}` : "";

let lastFetch = 0, lastToken = null, busy = false, data = { notes: { unread: 0, items: [] }, rx: { items: [], pharmacy_name: "the pharmacy" } };

function token() {
  try { return JSON.parse(localStorage.getItem("nv_user") || "null")?.token || null; } catch { return null; }
}
async function call(path, opts = {}) {
  const r = await fetch(BASE + path, { ...opts, headers: { "Content-Type": "application/json", "X-User-Token": token() || "", ...(opts.headers || {}) } });
  if (!r.ok) throw new Error(String(r.status));
  return r.json();
}

async function refresh(force = false) {
  const t = token();
  if (!t) { lastToken = null; data.notes = { unread: 0, items: [] }; data.rx.items = []; paint(); return; }
  if (busy) return;
  busy = true;
  try {
    const [notes, rx] = await Promise.all([call("/pharmacy/my/notifications"), call("/pharmacy/my/prescriptions")]);
    const seen = Number(localStorage.getItem("nv_rx_seen") || 0);
    const fresh = notes.items.filter(n => !n.read_at && n.id > seen);
    data = { notes, rx };
    lastFetch = Date.now(); lastToken = t;
    if (notes.items.length) localStorage.setItem("nv_rx_seen", String(Math.max(...notes.items.map(n => n.id))));
    if (fresh.length) announce(fresh);
    paint();
  } catch { /* offline or signed out: keep what we have */ }
  finally { busy = false; }
}

function announce(fresh) {
  const first = fresh[0];
  const el = document.createElement("div");
  el.className = "rx-toast"; el.setAttribute("role", "status");
  el.innerHTML = `<b>💊 ${esc(first.title)}</b><span>${fresh.length > 1 ? `+${fresh.length - 1} more update${fresh.length > 2 ? "s" : ""}` : "Tap to view"}</span>`;
  el.addEventListener("click", () => { openInbox(); el.remove(); });
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 9000);
  if (document.hidden && "Notification" in window && Notification.permission === "granted") {
    try { new Notification(first.title, { body: first.body.split("\n")[0], tag: "nv-rx" }); } catch { /* ignore */ }
  }
}

function openInbox() {
  const mobileBtn = document.querySelector('[data-mobile-view="records"][data-record-target="notifications"]');
  const shell = document.getElementById("mobile-app-shell");
  if (shell && !shell.hidden && mobileBtn) { mobileBtn.click(); return; }
  document.getElementById("rx-sidebar-card")?.scrollIntoView({ behavior: "smooth", block: "center" });
}

// ── rendering ────────────────────────────────────────────────────────────────
const STATUS = { issued: ["Ready to collect", "go"], partial: ["Partly collected", "mid"], completed: ["Collected", "done"], cancelled: ["Cancelled", "bad"] };
const ITEM = { pending: "To collect", dispensed: "Given", unavailable: "Not available", cancelled: "Cancelled" };

function rxCards(limit) {
  const list = data.rx.items.slice(0, limit || 99);
  if (!list.length) return `<p class="rx-empty">No prescriptions yet. When the doctor prescribes medicines, they appear here.</p>`;
  return list.map(rx => {
    const [label, cls] = STATUS[rx.status] || [rx.status, ""];
    const open = (rx.status === "issued" || rx.status === "partial") && !rx.expired;
    return `<article class="rx-card ${cls}">
      <div class="rx-card-head"><strong>${esc(rx.rx_no)}</strong><span class="rx-pill ${cls}">${rx.expired && open ? "Expired" : esc(label)}</span></div>
      <small>For ${esc(rx.patient_name)} · ${esc(when(rx.issued_at))} · ${esc(rx.doctor_name)}</small>
      <ul>${rx.items.map(i => `<li><b>${esc(i.drug_name)}</b>
        <span>${esc([i.route, i.dose, i.frequency, i.duration_days ? i.duration_days + " days" : ""].filter(Boolean).join(" · "))}${i.instructions ? " — " + esc(i.instructions) : ""}</span>
        <em class="${esc(i.status)}">${esc(ITEM[i.status] || i.status)}</em></li>`).join("")}</ul>
      ${rx.notes ? `<p class="rx-note">Doctor’s note: ${esc(rx.notes)}</p>` : ""}
      ${open ? `<div class="rx-collect">💊 <b>To collect:</b> go to ${esc(data.rx.pharmacy_name)}, tell them <b>${esc(rx.patient_name)}</b>’s name and show this screen. Valid until ${esc(dateOnly(rx.valid_until))}.</div>` : ""}
    </article>`;
  }).join("");
}

function noteList(limit, compact = false) {
  const items = data.notes.items.slice(0, limit || 99);
  if (!items.length) return `<p class="rx-empty">No updates yet.</p>`;
  return items.map(n => `<button type="button" class="rx-note-item ${n.read_at ? "" : "unread"}" data-read="${n.id}">
      <span class="rx-note-title">${n.read_at ? "" : `<i class="rx-dot"></i>`}${esc(n.title)}</span>
      ${compact ? "" : `<span class="rx-note-body">${esc(n.body)}</span>`}<small>${esc(when(n.created_at))}</small></button>`).join("");
}

function alertsButton() {
  if (!("Notification" in window) || Notification.permission !== "default") return "";
  return `<button type="button" class="rx-alert-btn" data-enable-alerts>🔔 Turn on phone alerts</button>`;
}

function paint() {
  const unread = data.notes.unread || 0;
  document.querySelectorAll("[data-rx-count]").forEach(el => { el.textContent = unread > 9 ? "9+" : unread; el.hidden = unread === 0; });
  const hasOpen = data.rx.items.some(r => (r.status === "issued" || r.status === "partial") && !r.expired);

  const side = document.getElementById("rx-sidebar");
  if (side) side.innerHTML = (hasOpen ? `<p class="rx-ready">💊 You have medicines to collect.</p>` : "") + rxCards(2)
    + (data.notes.items.length ? `<div class="rx-sub">Updates</div>` + noteList(3, true) : "") + alertsButton();

  const dash = document.getElementById("rx-dashboard");
  if (dash) dash.innerHTML = rxCards(2) + (data.notes.items.length ? `<div class="rx-sub">Latest updates</div>` + noteList(3, true) : "") + alertsButton();

  const mrx = document.querySelector('[data-record-panel="prescriptions"]');
  if (mrx) mrx.innerHTML = `<div class="rx-pane">${rxCards()}</div>`;

  const mnote = document.getElementById("mobile-notifications-content");
  if (mnote) {
    mnote.className = "rx-pane";
    mnote.innerHTML = (unread ? `<button type="button" class="rx-alert-btn" data-read-all>Mark all as read</button>` : "") + noteList() + alertsButton();
  }
  bind();
}

function bind() {
  document.querySelectorAll("[data-read]").forEach(b => b.onclick = async () => {
    try { await call("/pharmacy/my/notifications/read", { method: "POST", body: JSON.stringify({ ids: [Number(b.dataset.read)] }) }); } catch { /* ignore */ }
    refresh(true);
  });
  document.querySelectorAll("[data-read-all]").forEach(b => b.onclick = async () => {
    try { await call("/pharmacy/my/notifications/read", { method: "POST", body: JSON.stringify({}) }); } catch { /* ignore */ }
    refresh(true);
  });
  document.querySelectorAll("[data-enable-alerts]").forEach(b => b.onclick = async () => { try { await Notification.requestPermission(); } catch { /* ignore */ } paint(); });
}

setInterval(() => {
  const t = token();
  if (t !== lastToken || (!document.hidden && Date.now() - lastFetch > 20000)) refresh();
}, 4000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
window.addEventListener("focus", () => refresh());
refresh();
