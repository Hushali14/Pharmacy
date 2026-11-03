// Doctor Panel → Prescriptions. Writes a prescription, which instantly
//   (1) shows up on the pharmacy counter and (2) notifies the patient in their app.
// adminReq / escapeHtml are passed in from admin.js so the doctor's login is reused.

const FREQ = ["Once daily", "Twice daily", "Three times daily", "Four times daily", "Every 2 hours", "At bedtime", "As needed", "As directed"];
const REMINDER_TIMES = { "Once daily": 1, "Twice daily": 2, "Three times daily": 3, "Four times daily": 3, "Every 2 hours": 3, "At bedtime": 1 };
const ROUTES = ["Both eyes", "Right eye", "Left eye", "Oral", "Eyelids / skin", "Other"];

export function initRx({ adminReq, escapeHtml }) {
  const $ = id => document.getElementById(id);
  const form = $("prescription-form");
  if (!form) return { onPatient() {} };
  const esc = escapeHtml;
  let items = [];
  let uid = 0;

  const blank = () => ({ uid: ++uid, medicine: null, drug_name: "", route: "Both eyes", dose: "1 drop", frequency: "Twice daily", duration_days: 7, qty: 1, instructions: "", no_substitution: false });

  function paint() {
    const host = $("rx-items");
    host.innerHTML = items.map((it, i) => `
      <div class="rx-item" data-uid="${it.uid}">
        <div class="rx-item-head"><b>Medicine ${i + 1}</b>${items.length > 1 ? `<button type="button" class="admin-btn-ghost small" data-remove="${it.uid}">Remove</button>` : ""}</div>
        <div class="rx-picker">
          ${it.medicine || it.drug_name
            ? `<div class="rx-chosen"><div><strong>${esc(it.medicine ? it.medicine.display : it.drug_name)}</strong>
                 <small>${it.medicine ? esc(it.medicine.company + " · " + (it.medicine.composition || it.medicine.category)) : "Typed name — not in the pharmacy catalogue"}</small></div>
               ${it.medicine ? `<span class="rx-stock ${it.medicine.stock > 0 ? "ok" : ""}">${it.medicine.stock > 0 ? it.medicine.stock + " in pharmacy" : "not in stock"}</span>` : ""}
               <button type="button" class="admin-btn-ghost small" data-change="${it.uid}">Change</button></div>`
            : `<input type="search" data-search="${it.uid}" placeholder="Search medicine by brand or composition…" autocomplete="off"/><div class="rx-menu" hidden></div>`}
        </div>
        <div class="billing-row">
          <label class="billing-label">Where<select data-f="route" data-u="${it.uid}">${ROUTES.map(r => `<option ${r === it.route ? "selected" : ""}>${r}</option>`).join("")}</select></label>
          <label class="billing-label">Dose<input data-f="dose" data-u="${it.uid}" value="${esc(it.dose)}" placeholder="1 drop"/></label>
          <label class="billing-label">How often<select data-f="frequency" data-u="${it.uid}">${FREQ.map(r => `<option ${r === it.frequency ? "selected" : ""}>${r}</option>`).join("")}</select></label>
        </div>
        <div class="billing-row">
          <label class="billing-label">For how many days<input type="number" min="0" max="365" data-f="duration_days" data-u="${it.uid}" value="${it.duration_days}"/></label>
          <label class="billing-label">Bottles / packs to give<input type="number" min="1" max="50" data-f="qty" data-u="${it.uid}" value="${it.qty}"/></label>
        </div>
        <label class="billing-label">Extra instruction (optional)<input data-f="instructions" data-u="${it.uid}" value="${esc(it.instructions)}" placeholder="e.g. shake well, wait 5 min between drops"/></label>
        <label class="rx-check"><input type="checkbox" data-f="no_substitution" data-u="${it.uid}" ${it.no_substitution ? "checked" : ""}/> Do not substitute — give exactly this brand</label>
      </div>`).join("");
    host.querySelectorAll("[data-f]").forEach(el => {
      const handler = () => {
        const it = items.find(x => x.uid === +el.dataset.u); if (!it) return;
        const k = el.dataset.f;
        it[k] = el.type === "checkbox" ? el.checked : (el.type === "number" ? Number(el.value || 0) : el.value);
      };
      el.addEventListener("input", handler); el.addEventListener("change", handler);
    });
    host.querySelectorAll("[data-remove]").forEach(b => b.addEventListener("click", () => { items = items.filter(x => x.uid !== +b.dataset.remove); paint(); }));
    host.querySelectorAll("[data-change]").forEach(b => b.addEventListener("click", () => { const it = items.find(x => x.uid === +b.dataset.change); it.medicine = null; it.drug_name = ""; paint(); }));
    host.querySelectorAll("[data-search]").forEach(inp => bindSearch(inp));
  }

  function bindSearch(inp) {
    const it = items.find(x => x.uid === +inp.dataset.search);
    const menu = inp.nextElementSibling;
    let timer;
    inp.addEventListener("input", () => {
      clearTimeout(timer);
      const q = inp.value.trim();
      if (q.length < 2) { menu.hidden = true; return; }
      timer = setTimeout(async () => {
        try {
          const r = await adminReq(`/pharmacy/medicines?q=${encodeURIComponent(q)}&dispensable_only=true&limit=10`);
          menu.innerHTML = r.items.map((m, i) => `<button type="button" data-i="${i}"><b>${esc(m.display)}</b>
              <span class="rx-stock ${m.stock > 0 ? "ok" : ""}">${m.stock > 0 ? m.stock + " in pharmacy" : "not in stock"}</span>
              <small>${esc(m.company)} · ${esc(m.composition || m.category)}</small></button>`).join("")
            + `<button type="button" data-typed="1"><b>Use “${esc(q)}” as typed</b><small>For a medicine that is not in the catalogue — the pharmacist will match it</small></button>`;
          menu.hidden = false;
          menu.querySelectorAll("[data-i]").forEach(b => b.addEventListener("mousedown", () => { it.medicine = r.items[+b.dataset.i]; it.drug_name = it.medicine.display; paint(); }));
          menu.querySelector("[data-typed]").addEventListener("mousedown", () => { it.medicine = null; it.drug_name = q; paint(); });
        } catch (e) { menu.innerHTML = `<div class="admin-error" style="padding:8px">${esc(e.message)}</div>`; menu.hidden = false; }
      }, 220);
    });
    inp.addEventListener("blur", () => setTimeout(() => { menu.hidden = true; }, 180));
  }

  function reset() {
    items = [blank()];
    $("rx-notes").value = "";
    $("rx-valid").value = "30";
    $("rx-reminders").checked = false;
    paint();
  }

  $("rx-add-item").addEventListener("click", () => { items.push(blank()); paint(); });

  form.addEventListener("submit", async ev => {
    ev.preventDefault();
    const status = $("prescription-status");
    const pid = Number($("prescription-patient").value);
    const fail = m => { status.textContent = m; status.className = "admin-error"; };
    if (!pid) return fail("Select a patient first.");
    const lines = items.filter(it => it.medicine || it.drug_name.trim());
    if (!lines.length) return fail("Add at least one medicine.");
    for (const it of lines) {
      if (!it.dose.trim() && it.route !== "Oral") { /* dose is recommended, not required */ }
      if (it.qty < 1) return fail("Quantity must be at least 1.");
    }
    const payload = {
      patient_id: pid, notes: $("rx-notes").value.trim(), valid_days: Number($("rx-valid").value),
      items: lines.map(it => ({
        medicine_id: it.medicine ? it.medicine.id : null, drug_name: it.drug_name, route: it.route, dose: it.dose.trim(),
        frequency: it.frequency, duration_days: it.duration_days || 0, qty: it.qty, instructions: it.instructions.trim(),
        no_substitution: it.no_substitution,
      })),
    };
    const btn = form.querySelector("button[type=submit]");
    btn.disabled = true; status.textContent = "Sending…"; status.className = "admin-muted";
    try {
      const res = await adminReq("/pharmacy/doctor/prescriptions", { method: "POST", body: JSON.stringify(payload) });
      let msg = `Prescription ${res.rx_no} sent. The patient has been notified and the pharmacy can see it now.`;
      if ($("rx-reminders").checked) {
        const today = new Date().toISOString().slice(0, 10);
        let n = 0;
        for (const it of lines) {
          const times = REMINDER_TIMES[it.frequency];
          if (!times) continue;
          const end = it.duration_days ? new Date(Date.now() + it.duration_days * 864e5).toISOString().slice(0, 10) : null;
          try {
            await adminReq("/medications", { method: "POST", body: JSON.stringify({ patient_id: pid, drug_name: it.drug_name, dosage: it.dose, frequency: it.frequency.toLowerCase(), times_per_day: times, start_date: today, end_date: end, instructions: it.instructions }) });
            n++;
          } catch { /* reminders are an extra; the prescription itself is already saved */ }
        }
        msg += ` Dose reminders set for ${n} medicine${n === 1 ? "" : "s"}.`;
      }
      status.textContent = msg; status.className = "billing-success";
      reset(); await loadIssued(pid);
    } catch (e) { fail(e.message); }
    finally { btn.disabled = false; }
  });

  async function loadIssued(pid) {
    const host = $("rx-issued");
    if (!pid) { host.innerHTML = `<p class="admin-muted">Select a patient to see their prescriptions.</p>`; return; }
    host.innerHTML = `<p class="admin-muted">Loading…</p>`;
    try {
      const { items: list } = await adminReq(`/pharmacy/doctor/prescriptions/${pid}`);
      const label = { issued: "Waiting at pharmacy", partial: "Partly collected", completed: "Collected / closed", cancelled: "Cancelled" };
      host.innerHTML = list.length ? list.map(rx => `
        <article class="rx-issued ${rx.status}">
          <div class="rx-issued-head"><strong>${esc(rx.rx_no)}</strong><span class="rx-badge ${rx.status}">${label[rx.status] || esc(rx.status)}</span>
            ${(rx.status === "issued" || rx.status === "partial") ? `<button type="button" class="admin-btn-ghost small" data-cancel="${rx.id}">Cancel</button>` : ""}</div>
          <small>${esc(String(rx.issued_at).slice(0, 16))} · valid until ${esc(rx.valid_until)}</small>
          <ul>${rx.items.map(i => `<li>${esc(i.drug_name)} <small>${esc([i.route, i.dose, i.frequency, i.duration_days ? i.duration_days + " days" : ""].filter(Boolean).join(" · "))}</small>
            <span class="rx-badge ${i.status}">${{ pending: "pending", dispensed: "given", unavailable: "not available", cancelled: "cancelled" }[i.status] || esc(i.status)}</span></li>`).join("")}</ul>
        </article>`).join("") : `<p class="admin-muted">No prescriptions written for this patient yet.</p>`;
      host.querySelectorAll("[data-cancel]").forEach(b => b.addEventListener("click", async () => {
        if (!confirm("Cancel this prescription? The patient will be told not to collect it.")) return;
        try { await adminReq(`/pharmacy/doctor/prescriptions/${b.dataset.cancel}/cancel`, { method: "POST" }); await loadIssued(pid); }
        catch (e) { host.insertAdjacentHTML("afterbegin", `<p class="admin-error">${esc(e.message)}</p>`); }
      }));
    } catch (e) { host.innerHTML = `<p class="admin-error">${esc(e.message)}</p>`; }
  }

  reset();
  return { onPatient(pid) { loadIssued(pid); } };
}
