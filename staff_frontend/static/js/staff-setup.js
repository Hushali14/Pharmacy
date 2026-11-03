// First-time account setup for doctor / pharmacy staff.
// Shown only while the account has never been created. Steps:
//   1) email a code to the authorised mailbox  2) verify it
//   3) choose username + password  -> signed in.
import { portalHeaders } from "./staff-session.js";

const api = (path, opts = {}) =>
  fetch(`${location.origin}/api${path}`, {
    ...opts,
    headers: { "Content-Type": "application/json", ...portalHeaders(), ...(opts.headers || {}) },
  }).then(async r => {
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(body.detail || "Something went wrong.");
    return body;
  });

export async function initStaffSetup(role, card, onSession) {
  if (!card) return;
  let st;
  try { st = await api(`/staff/status?role=${role}`); } catch { return; }
  if (st.setup_done) return;

  const kept = Array.from(card.children).slice(0, 4);          // logo, kicker, title, subtitle
  const hidden = Array.from(card.children).slice(4);
  hidden.forEach(el => { el.dataset.nvWasDisplay = el.style.display; el.style.display = "none"; });
  const sub = kept[3];
  const oldSub = sub?.textContent;
  if (sub) sub.textContent = "First-time setup — create your own username and password.";

  const panel = document.createElement("div");
  panel.className = "staff-setup-panel";
  panel.innerHTML = `
    <div data-step="1">
      <p class="staff-setup-note">For security, a 6-digit code will be emailed to <b>${st.email_hint}</b>. Only that mailbox can create this account.</p>
      <button type="button" class="staff-setup-btn" data-act="send">Send verification code</button>
    </div>
    <div data-step="2" hidden>
      <p class="staff-setup-note">Enter the 6-digit code sent to <b>${st.email_hint}</b>.</p>
      <input type="text" data-f="code" inputmode="numeric" maxlength="6" placeholder="6-digit code" autocomplete="one-time-code"/>
      <button type="button" class="staff-setup-btn" data-act="verify">Verify code</button>
      <button type="button" class="admin-login-reset-link" data-act="resend">Send a new code</button>
    </div>
    <div data-step="3" hidden>
      <p class="staff-setup-note">Email verified. Choose the username and password you'll use from now on.</p>
      <input type="text" data-f="user" placeholder="Choose a username (min 3 chars)" autocomplete="username"/>
      <input type="password" data-f="pw" placeholder="Choose a password (min 8 chars)" autocomplete="new-password"/>
      <input type="password" data-f="pw2" placeholder="Confirm password" autocomplete="new-password"/>
      <button type="button" class="staff-setup-btn" data-act="create">Create account &amp; sign in</button>
    </div>
    <p class="admin-error staff-setup-msg" role="alert"></p>`;
  card.appendChild(panel);

  const q = s => panel.querySelector(s);
  const msg = q(".staff-setup-msg");
  const show = n => panel.querySelectorAll("[data-step]").forEach(el => { el.hidden = el.dataset.step !== String(n); });
  let setupToken = "";

  async function run(btn, fn) {
    msg.textContent = ""; btn.disabled = true;
    try { await fn(); } catch (e) { msg.textContent = e.message; } finally { btn.disabled = false; }
  }
  const send = btn => run(btn, async () => {
    await api("/staff/otp/request", { method: "POST", body: JSON.stringify({ role }) });
    show(2); q('[data-f="code"]').focus();
  });

  q('[data-act="send"]').onclick = e => send(e.target);
  q('[data-act="resend"]').onclick = e => send(e.target);
  q('[data-act="verify"]').onclick = e => run(e.target, async () => {
    const code = q('[data-f="code"]').value.trim();
    if (!/^\d{6}$/.test(code)) throw new Error("Enter the 6-digit code.");
    const r = await api("/staff/otp/verify", { method: "POST", body: JSON.stringify({ role, code }) });
    setupToken = r.setup_token; show(3); q('[data-f="user"]').focus();
  });
  q('[data-act="create"]').onclick = e => run(e.target, async () => {
    const username = q('[data-f="user"]').value.trim();
    const password = q('[data-f="pw"]').value;
    if (username.length < 3 || /\s/.test(username)) throw new Error("Username needs 3+ characters and no spaces.");
    if (password.length < 8) throw new Error("Password must be at least 8 characters.");
    if (password !== q('[data-f="pw2"]').value) throw new Error("Passwords do not match.");
    const session = await api("/staff/setup", {
      method: "POST", body: JSON.stringify({ role, setup_token: setupToken, username, password }),
    });
    panel.remove();
    hidden.forEach(el => { el.style.display = el.dataset.nvWasDisplay || ""; });
    if (sub) sub.textContent = oldSub;
    onSession(session);
  });
}
