import { API }   from "./api.js";
import { Voice } from "./voice.js";

const voice = new Voice();

// ── State ──────────────────────────────────────────────────────────────────
const S = {
  pid:      null,
  lang:     "en",
  voiceOn:  false,
  module:   0,        // 0=welcome, 1-6=agents
  regStep:  0,
  reg:      {},
  user:     null,      // { id, username, contact, contact_type, token }
};

// Layer 1 Agent names for progress bar
const MODULES = [
  { id:1, icon:"📋", label:"Register"  },
  { id:2, icon:"✅", label:"Consent"   },
  { id:3, icon:"📖", label:"History"   },
  { id:5, icon:"📅", label:"Appt."     },
  { id:6, icon:"📚", label:"Education" },
];

const $ = id => document.getElementById(id);

// ── Registration steps ────────────────────────────────────────────────────
// Order: Name → Age (typed directly, converted to an approximate DOB
// client-side — see parseAgeToDob below) → Guardian Relation → Guardian
// Name → Phone (strict 10-digit Indian mobile) → Aadhaar (optional) →
// Address. Gender is no longer asked here — the doctor records it directly
// during the exam instead of the self-service intake. Wording says
// "patient" throughout rather than "child", since this clinic registers
// patients of any age, not only children.

// Converts a typed age ("5", "5 years", "8 months") into an approximate
// ISO date of birth, since the rest of the app (age display, PDF reports,
// doctor's edit form) is all built around child_dob as the source of
// truth. Returns null if nothing usable was typed.
function parseAgeToDob(raw) {
  const text = String(raw || "").trim().toLowerCase();
  const num = parseFloat(text.match(/[\d.]+/)?.[0]);
  if (isNaN(num) || num < 0) return null;
  const isMonths = /month|mahina|maheena|महीने|महीना/.test(text);
  const today = new Date();
  const dob = new Date(today);
  if (isMonths) dob.setMonth(dob.getMonth() - Math.round(num));
  else dob.setFullYear(dob.getFullYear() - Math.floor(num), dob.getMonth() - Math.round((num % 1) * 12));
  return dob.toISOString().slice(0, 10);
}

const REG = [
  { f:"child_name", type:"text",
    p:{ en:"What is the patient's full name?", hi:"मरीज़ का पूरा नाम?", hinglish:"Patient ka poora naam?" },
    validate: async v => {
      const r = await API.validateName(v, "Patient's name").catch(()=>({valid:false,message:"Could not validate name — check your connection."}));
      return r.valid ? null : r.message;
    }
  },
  { f:"child_dob", type:"text",
    p:{ en:"How old is the patient? (Type the age — e.g. 5, or '8 months' for an infant)",
        hi:"मरीज़ की उम्र कितनी है? (उम्र लिखें — जैसे 5, या शिशु के लिए '8 महीने')",
        hinglish:"Patient ki age kitni hai? (Age type karo — jaise 5, ya chhote bachche ke liye '8 months')" },
    validate: async v => {
      const dob = parseAgeToDob(v);
      if (!dob) return "Please type a valid age (e.g. 5, or '8 months').";
      const r = await API.validateAge(ageFromDob(dob)).catch(()=>({valid:false,message:"Could not validate age — check your connection."}));
      return r.valid ? null : r.message;
    },
    transform: v => parseAgeToDob(v),
  },
  { f:"guardian_relation", type:"choice",
    p:{ en:"Who is completing this registration?", hi:"यह रजिस्ट्रेशन कौन भर रहा है?", hinglish:"Yeh registration kaun bhar raha hai?" },
    options: [
      { value:"Self",   label:{ en:"🙋 Self (I'm the patient)", hi:"🙋 स्वयं (मैं मरीज़ हूँ)", hinglish:"🙋 Self (main patient hoon)" } },
      { value:"Father", label:{ en:"👨 Father", hi:"👨 पिता", hinglish:"👨 Father" } },
      { value:"Mother", label:{ en:"👩 Mother", hi:"👩 माँ",  hinglish:"👩 Mother" } },
      { value:"Both",   label:{ en:"👨‍👩‍👧 Both parents", hi:"👨‍👩‍👧 दोनों", hinglish:"👨‍👩‍👧 Both parents" } },
      { value:"Other",  label:{ en:"Other",     hi:"अन्य",   hinglish:"Other" } },
    ]
  },
  { f:"guardian_name", type:"text",
    p:{ en:"Guardian's full name? (or the patient's own name, if registering for yourself)", hi:"अभिभावक का पूरा नाम? (या यदि स्वयं के लिए रजिस्टर कर रहे हैं तो अपना नाम)", hinglish:"Guardian ka poora naam? (ya agar khud ke liye register kar rahe ho toh apna naam)" },
    validate: async v => {
      const r = await API.validateName(v, "Guardian's name").catch(()=>({valid:false,message:"Could not validate name — check your connection."}));
      return r.valid ? null : r.message;
    }
  },
  { f:"phone", type:"text",
    p:{ en:"Your mobile number?", hi:"मोबाइल नंबर?", hinglish:"Mobile number?" },
    validate: async v => {
      const r = await API.validatePhone(v).catch(()=>({valid:false,message:"Could not validate number — check your connection."}));
      return r.valid ? null : r.message;
    }
  },
  { f:"aadhaar_number", type:"text",
    p:{ en:"Aadhaar number? (optional — type 'skip' to skip)", hi:"आधार नंबर? (वैकल्पिक — 'skip' लिख सकते हैं)", hinglish:"Aadhaar number? (optional hai — 'skip' likh sakte ho)" },
    validate: async v => {
      if ((v||"").trim().toLowerCase() === "skip") return null;
      const r = await API.validateAadhaar(v).catch(()=>({valid:false,message:"Could not validate — check your connection."}));
      return r.valid ? null : r.message;
    },
    transform: v => (v||"").trim().toLowerCase() === "skip" ? null : v.replace(/\D/g, ""),
  },
  { f:"address", type:"text",
    p:{ en:"Address? (type 'skip' to skip)", hi:"पता? (skip लिख सकते हैं)", hinglish:"Address? ('skip' bol sakte ho)" } },
];

// ── DOM helpers ──────────────────────────────────────────────────────────────
function addMsg(text, role="assistant") {
  const d = document.createElement("div");
  d.className = `message ${role}`;

  if (role === "user") {
    const lbl = document.createElement("div");
    lbl.className = "msg-role-label";
    lbl.textContent = "You";
    d.appendChild(lbl);
  }

  const row = document.createElement("div");
  row.className = "msg-row";

  if (role === "assistant") {
    const av = document.createElement("div");
    av.className = "msg-avatar";
    av.textContent = "🧠";
    row.appendChild(av);
  }

  const b = document.createElement("div");
  b.className = "bubble"; b.textContent = text;
  row.appendChild(b);
  d.appendChild(row);

  const t = document.createElement("span");
  t.className = "msg-time";
  t.textContent = new Date().toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"});
  d.appendChild(t);

  $("chat-box").appendChild(d);
  $("chat-box").scrollTop = $("chat-box").scrollHeight;
  if (role==="assistant" && S.voiceOn) voice.speakCloud(text, S.lang);
}

function showTyping() {
  const d=document.createElement("div"); d.className="message assistant"; d.id="typing";
  d.innerHTML=`<div class="msg-row"><div class="msg-avatar">🧠</div><div class="bubble typing-dots"><span></span><span></span><span></span></div></div>`;
  $("chat-box").appendChild(d); $("chat-box").scrollTop=$("chat-box").scrollHeight;
}
function hideTyping() { $("typing")?.remove(); }

// ── Progress bar ─────────────────────────────────────────────────────────────
function buildModuleBar() {
  const bar = $("module-bar"); bar.innerHTML = "";
  MODULES.forEach((m, i) => {
    const step = document.createElement("div");
    step.className = "mod-step"; step.id = `mod-${m.id}`;
    step.innerHTML = `<div class="mod-dot">${m.icon}</div><div class="mod-label">${m.label}</div>`;
    bar.appendChild(step);
    if (i < MODULES.length-1) {
      const conn = document.createElement("div");
      conn.className = "mod-connector"; conn.id = `conn-${m.id}`;
      bar.appendChild(conn);
    }
  });
}

function updateModuleBar() {
  MODULES.forEach(m => {
    const el = $(`mod-${m.id}`);
    if (!el) return;
    el.classList.toggle("done",   m.id < S.module);
    el.classList.toggle("active", m.id === S.module);
    const conn = $(`conn-${m.id}`);
    if (conn) conn.classList.toggle("done", m.id < S.module);
  });
  // Scroll active into view
  $(`mod-${S.module}`)?.scrollIntoView({behavior:"smooth", block:"nearest", inline:"center"});
}

// ── Welcome screen ──────────────────────────────────────────────────────────
function showWelcome() {
  const ws = $("welcome-screen"); if (!ws) return;
  ws.style.display = "flex";

  // AI speaks welcome after a short delay
  setTimeout(() => {
    const msg = "Welcome to NeuroVista Eye Care! I am NeuroVista AI, your intelligent assistant. Please select your preferred language to begin.";
    if (voice.ok) voice.speak(msg, "en");
  }, 800);
}

function hideWelcome(lang) {
  S.lang = lang || S.lang || "en";
  updateLangUI();
  const ws = $("welcome-screen");
  if (ws) { ws.style.opacity="0"; ws.style.transition="opacity .4s"; setTimeout(()=>ws.remove(), 400); }
  S.module = 1;
  updateModuleBar();
  setTimeout(() => startRegistration(), 500);
}

// ── Registration flow ────────────────────────────────────────────────────────
function startRegistration() {
  S.module=1; S.regStep=0; S.reg={};
  updateModuleBar();
  const greet = {
    en: "Hello! I'm NeuroVista AI, your eye care assistant. Let's begin registration.",
    hi: "नमस्ते! मैं NeuroVista AI हूँ, आपकी आई केयर असिस्टेंट। रजिस्ट्रेशन शुरू करते हैं।",
    hinglish: "Namaste! Main NeuroVista AI hoon, aapka eye care assistant. Registration shuru karte hain."
  };
  addMsg(greet[S.lang]);
  // Visible pause before the first question — without this, the question
  // appears almost instantly after the intro and feels rushed/robotic.
  showTyping();
  setTimeout(() => { hideTyping(); askReg(); }, 1400);
}

function askReg() {
  if (S.regStep >= REG.length) { submitReg(); return; }
  const step = REG[S.regStep];
  addMsg(step.p[S.lang] || step.p.en);
  if (step.type === "choice")      renderChoiceWidget(step);
  else if (step.type === "date")   renderDateWidget(step);
  else                              showInputBar();
}

function hideInputBar() { const el = $("user-input")?.closest(".input-wrap"); if (el) el.style.display = "none"; }
function showInputBar() { const el = $("user-input")?.closest(".input-wrap"); if (el) el.style.display = ""; }
function removeRegWidget() { $("reg-widget")?.remove(); }

function renderChoiceWidget(step) {
  hideInputBar();
  const wrap = document.createElement("div");
  wrap.className = "message assistant"; wrap.id = "reg-widget";
  const box = document.createElement("div");
  box.className = "bubble reg-widget-box";
  box.style.display = "flex"; box.style.gap = "10px";
  step.options.forEach(opt => {
    const btn = document.createElement("button");
    btn.textContent = opt.label[S.lang] || opt.label.en;
    btn.style.cssText = "padding:10px 18px;border-radius:10px;border:1px solid var(--border,#333);background:var(--accent,#3b82f6);color:#fff;cursor:pointer;font-size:14px;";
    btn.onclick = () => { removeRegWidget(); handleRegAnswer(opt.label[S.lang] || opt.label.en, opt.value); };
    box.appendChild(btn);
  });
  wrap.appendChild(box);
  $("chat-box").appendChild(wrap);
  $("chat-box").scrollTop = $("chat-box").scrollHeight;
}

function renderDateWidget(step) {
  hideInputBar();
  const wrap = document.createElement("div");
  wrap.className = "message assistant"; wrap.id = "reg-widget";
  const box = document.createElement("div");
  box.className = "bubble reg-widget-box";
  box.style.cssText = "display:flex;gap:10px;align-items:center;flex-wrap:wrap;";
  const input = document.createElement("input");
  input.type = "date";
  input.max = new Date().toISOString().split("T")[0]; // no future DOB
  input.style.cssText = "padding:8px;border-radius:8px;border:1px solid var(--border,#333);background:#fff;color:#111;font-size:14px;";
  const btn = document.createElement("button");
  btn.textContent = { en:"Confirm ✅", hi:"पुष्टि करें ✅", hinglish:"Confirm karo ✅" }[S.lang] || "Confirm ✅";
  btn.style.cssText = "padding:8px 16px;border-radius:8px;border:none;background:var(--accent,#3b82f6);color:#fff;cursor:pointer;font-size:14px;";
  btn.onclick = () => {
    if (!input.value) return;
    const [y,m,d] = input.value.split("-");
    removeRegWidget();
    handleRegAnswer(`${d}/${m}/${y}`, input.value); // show DD/MM/YYYY, store ISO
  };
  box.appendChild(input); box.appendChild(btn);
  wrap.appendChild(box);
  $("chat-box").appendChild(wrap);
  $("chat-box").scrollTop = $("chat-box").scrollHeight;
}

async function processRegAnswer(step, storedValue, displayText) {
  if (step.validate) {
    const err = await step.validate(storedValue);
    if (err) {
      $("age-warning").textContent = err;
      $("age-warning").style.display = "block";
      addMsg(`⚠️ ${err}`);
      addMsg(step.p[S.lang] || step.p.en);
      if (step.type === "choice") renderChoiceWidget(step);
      else if (step.type === "date") renderDateWidget(step);
      return false;
    }
    $("age-warning").style.display = "none";
  }
  S.reg[step.f] = step.transform ? step.transform(storedValue) : storedValue;
  S.regStep++;
  askRegWithAck(displayText);
  return true;
}

// Short warm reaction to what the parent just said, before the next fixed
// registration question — best-effort only; if it fails or is slow, the
// question just shows on its own, same as always.
async function askRegWithAck(displayText) {
  showTyping();
  let ack = "";
  try {
    const r = await API.humanize(String(displayText), S.lang);
    ack = r?.ack || "";
  } catch { /* silently skip — never blocks the flow */ }
  hideTyping();
  if (ack) addMsg(ack);
  setTimeout(() => askReg(), ack ? 250 : 100);
}

async function handleRegAnswer(displayText, storedValue) {
  addMsg(displayText, "user");
  const step = REG[S.regStep];
  await processRegAnswer(step, storedValue, displayText);
}

async function submitReg() {
  showInputBar();
  addMsg("⏳ Saving details...");
  showTyping();
  try {
    const r = await API.register({
      child_name:        S.reg.child_name?.trim(),
      child_dob:         S.reg.child_dob,
      guardian_relation: S.reg.guardian_relation,
      guardian_name:     S.reg.guardian_name?.trim(),
      phone:             S.reg.phone?.trim(),
      aadhaar_number:    S.reg.aadhaar_number || null,
      address:           (S.reg.address||"").toLowerCase()==="skip" ? null : S.reg.address,
      language:          S.lang,
      user_id:           S.user?.id || null,
    });
    S.pid = r.patient_id;
    hideTyping();
    addMsg(`✅ Registration complete! Patient ID: #${r.patient_id}`);
    addMsg(r.greeting);
    addDownloadLink(API.registrationReportUrl(S.pid), { en:"📄 Download Registration PDF", hi:"📄 Registration PDF डाउनलोड करें", hinglish:"📄 Registration PDF download karo" });
    updatePatientCard();
    // Optional Aadhaar card photo — separate from the number typed above,
    // since a patient might want to provide one without the other. Needs
    // a real patient_id, so this can only happen after registration saves.
    await offerAadhaarUpload();
    // Move to Module 2
    await goToModule(2);
  } catch(e) {
    hideTyping(); addMsg(`⚠️ Registration failed: ${e.message}`);
  }
}

function offerAadhaarUpload() {
  return new Promise(resolve => {
    addMsg({ en:"Would you like to upload a photo of the Aadhaar card too? (optional)",
              hi:"क्या आप आधार कार्ड की फोटो भी अपलोड करना चाहेंगे? (वैकल्पिक)",
              hinglish:"Aadhaar card ki photo bhi upload karna chahoge? (optional hai)" }[S.lang] ||
           "Would you like to upload a photo of the Aadhaar card too? (optional)");

    const wrap = document.createElement("div");
    wrap.className = "message assistant";
    const box = document.createElement("div");
    box.className = "bubble reg-widget-box";
    box.style.cssText = "display:flex; flex-direction:column; gap:10px; align-items:flex-start";

    const fileInput = document.createElement("input");
    fileInput.type = "file";
    fileInput.accept = ".jpg,.jpeg,.png,.pdf";

    const btnRow = document.createElement("div");
    btnRow.style.cssText = "display:flex; gap:10px";

    const uploadBtn = document.createElement("button");
    uploadBtn.textContent = "Upload";
    uploadBtn.style.cssText = "padding:8px 16px;border-radius:10px;border:none;background:var(--accent,#3b82f6);color:#fff;cursor:pointer;";
    uploadBtn.onclick = async () => {
      if (!fileInput.files[0]) { skipBtn.click(); return; }
      uploadBtn.disabled = true; uploadBtn.textContent = "Uploading…";
      try {
        await API.uploadFile(S.pid, fileInput.files[0], "aadhaar");
        addMsg("📎 Aadhaar card uploaded.");
      } catch (e) {
        addMsg(`⚠️ Could not upload: ${e.message}`);
      }
      wrap.remove();
      resolve();
    };

    const skipBtn = document.createElement("button");
    skipBtn.textContent = "Skip";
    skipBtn.style.cssText = "padding:8px 16px;border-radius:10px;border:1px solid var(--border,#333);background:none;color:inherit;cursor:pointer;";
    skipBtn.onclick = () => { wrap.remove(); resolve(); };

    btnRow.appendChild(uploadBtn); btnRow.appendChild(skipBtn);
    box.appendChild(fileInput); box.appendChild(btnRow);
    wrap.appendChild(box);
    $("chat-box").appendChild(wrap);
    $("chat-box").scrollTop = $("chat-box").scrollHeight;
  });
}

function addDownloadLink(url, label) {
  const wrap = document.createElement("div");
  wrap.className = "message assistant";
  const b = document.createElement("div");
  b.className = "bubble";
  const a = document.createElement("a");
  a.href = url; a.target = "_blank"; a.rel = "noopener";
  a.textContent = label[S.lang] || label.en;
  a.style.cssText = "color:#fff;background:var(--accent,#3b82f6);padding:8px 14px;border-radius:8px;text-decoration:none;display:inline-block;";
  b.appendChild(a);
  wrap.appendChild(b);
  $("chat-box").appendChild(wrap);
  $("chat-box").scrollTop = $("chat-box").scrollHeight;
}

// ── Module navigation ─────────────────────────────────────────────────────────
async function goToModule(mod) {
  S.module = mod; updateModuleBar();
  showTyping();
  try {
    const r = await API.advanceModule({ patient_id: S.pid, module: mod });
    hideTyping();
    addMsg(r.greeting || `Module ${mod} started.`);
    if (r.field === "all_consents") {
      renderConsentCheckboxes();
    } else {
      renderFieldChips(r.field);
    }
  } catch(e) {
    hideTyping(); addMsg(`Starting Module ${mod}...`);
  }
}

// ── Consent: select multiple at once instead of one yes/no at a time ──────
const CONSENT_TEXT = {
  en: {
    title: "Please select everything you consent to:",
    data: "Store medical records securely for clinical use",
    photo: "Photograph the child's eyes for clinical records",
    research: "Use de-identified data for medical research",
    confirm: "Confirm",
  },
  hi: {
    title: "कृपया वे सब चुनें जिनके लिए आप सहमत हैं:",
    data: "मेडिकल रिकॉर्ड सुरक्षित रखना",
    photo: "आँखों की फोटो लेना",
    research: "गोपनीय डेटा शोध के लिए उपयोग",
    confirm: "पुष्टि करें",
  },
  hinglish: {
    title: "Jinke liye consent hai wo sab select karo:",
    data: "Medical records securely store karna",
    photo: "Aankhon ki photo lena",
    research: "De-identified data research ke liye use karna",
    confirm: "Confirm karo",
  },
};

function renderConsentCheckboxes() {
  const old = document.getElementById("consent-checkboxes");
  if (old) old.remove();
  const t = CONSENT_TEXT[S.lang] || CONSENT_TEXT.en;

  const wrap = document.createElement("div");
  wrap.id = "consent-checkboxes";
  wrap.className = "consent-card";
  wrap.innerHTML = `
    <p class="consent-title">${t.title}</p>
    <label class="consent-row"><input type="checkbox" id="cb-data" checked/> ${t.data}</label>
    <label class="consent-row"><input type="checkbox" id="cb-photo" checked/> ${t.photo}</label>
    <label class="consent-row"><input type="checkbox" id="cb-research" checked/> ${t.research}</label>
    <button id="consent-confirm-btn" class="consent-confirm-btn">${t.confirm}</button>
  `;
  $("chat-box").appendChild(wrap);
  $("chat-box").scrollTop = $("chat-box").scrollHeight;
  hideInputBar();

  document.getElementById("consent-confirm-btn").addEventListener("click", async () => {
    const data_consent = document.getElementById("cb-data").checked;
    const photo_consent = document.getElementById("cb-photo").checked;
    const research_consent = document.getElementById("cb-research").checked;
    wrap.remove();
    showInputBar();

    const picks = [];
    if (data_consent) picks.push(t.data);
    if (photo_consent) picks.push(t.photo);
    if (research_consent) picks.push(t.research);
    addMsg(picks.length ? `✅ ${picks.join(", ")}` : "(No consents selected)", "user");

    showTyping();
    try {
      const r = await API.consentMulti({
        patient_id: S.pid, language: S.lang,
        data_consent, photo_consent, research_consent,
      });
      hideTyping();
      addMsg(r.consent_reply);
      addMsg(r.next_module_greeting);
      S.module = 3; updateModuleBar();
      renderFieldChips(r.field);
    } catch (e) {
      hideTyping();
      addMsg(`⚠️ Could not save consent: ${e.message}`);
    }
  });
}

// ── Quick-select chips for certain fields (e.g. common eye symptoms) ───────
// Doesn't replace typing or voice — just gives common answers a one-tap
// shortcut. Clicking a chip sends it exactly like typing it would.
const FIELD_CHIPS = {
  chief_complaint: {
    en: ["Redness", "Swelling", "Itching", "Watering", "Blurry vision", "Squint / eye turn", "Pain or discomfort", "Other — let me describe"],
    hi: ["लालिमा", "सूजन", "खुजली", "पानी आना", "धुंधला दिखना", "भेंगापन", "दर्द", "अन्य — मैं बताता/बताती हूँ"],
    hinglish: ["Redness", "Swelling", "Itching", "Paani aana", "Dhundhla dikhna", "Squint / bhengapan", "Dard", "Other — main batata/batati hoon"],
  },
};

function renderFieldChips(field) {
  const old = document.getElementById("field-chips");
  if (old) old.remove();
  const chipSet = FIELD_CHIPS[field];
  if (!chipSet) return;

  const labels = chipSet[S.lang] || chipSet.en;
  const doneLabel = { en: "Done ✓", hi: "पूर्ण ✓", hinglish: "Done ✓" }[S.lang] || "Done ✓";
  const selected = new Set();

  const wrap = document.createElement("div");
  wrap.id = "field-chips";
  wrap.className = "field-chips";

  labels.forEach((label, i) => {
    const isOther = i === labels.length - 1; // last chip is always the free-text option
    const btn = document.createElement("button");
    btn.className = "field-chip";
    btn.textContent = label;
    btn.addEventListener("click", () => {
      if (isOther) {
        // Let the person actually type/speak their own answer instead of
        // sending the chip's own label as if it were their description.
        wrap.remove();
        const input = $("user-input");
        input.value = "";
        input.focus();
        return;
      }
      // Toggle this chip's selected state — multiple can be picked at once.
      btn.classList.toggle("selected");
      if (selected.has(label)) selected.delete(label); else selected.add(label);
      doneBtn.style.display = selected.size ? "" : "none";
    });
    wrap.appendChild(btn);
  });

  const doneBtn = document.createElement("button");
  doneBtn.className = "field-chip-done-btn";
  doneBtn.textContent = doneLabel;
  doneBtn.style.display = "none";
  doneBtn.addEventListener("click", () => {
    wrap.remove();
    send(Array.from(selected).join(", "));
  });
  wrap.appendChild(doneBtn);

  $("chat-box").appendChild(wrap);
  $("chat-box").scrollTop = $("chat-box").scrollHeight;
}

// ── Chat send ─────────────────────────────────────────────────────────────────
async function send(text) {
  const msg = (text || $("user-input").value).trim();
  if (!msg) return;
  $("user-input").value = "";
  addMsg(msg, "user");

  if (S.module === 0) return; // welcome — shouldn't happen

  // Registration steps (text-type only — choice/date types are handled by
  // their own widgets via handleRegAnswer, input bar is hidden for those)
  if (S.module === 1 && S.regStep < REG.length) {
    const step = REG[S.regStep];
    await processRegAnswer(step, msg, msg);
    return;
  }

  // Modules 2–6: forward to AI agent
  showTyping();
  try {
    const r = await API.chat({
      patient_id: S.pid, message: msg, language: S.lang, module: S.module,
      user_contact: S.user?.contact || null,
      user_contact_type: S.user?.contact_type || null,
    });
    hideTyping();
    addMsg(r.reply);
    renderFieldChips(r.field);

    // Reliable auto-advance: backend tells us explicitly when a module is
    // done (it drives the question sequence itself), instead of guessing
    // from the wording of the AI's reply.
    if (r.completed && S.module === 5) {
      addDownloadLink(API.appointmentReportUrl(S.pid), { en:"📄 Download Appointment PDF", hi:"📄 Appointment PDF डाउनलोड करें", hinglish:"📄 Appointment PDF download karo" });
      setTimeout(() => goToModule(6), 1800);
    } else if (r.completed && S.module === 3) {
      // Module 4 (Symptom Checker) has been removed — History goes straight to Appointment.
      setTimeout(() => goToModule(5), 1500);
    } else if (r.completed && S.module < 6) {
      setTimeout(() => goToModule(S.module + 1), 1500);
    } else if (r.completed && S.module === 6) {
      addMsg("🙏 Your visit is fully registered. See you at the clinic!");
    }
  } catch(e) {
    hideTyping(); addMsg(`⚠️ ${e.message}`);
  }
}

$("send-btn").addEventListener("click", () => send());
$("user-input").addEventListener("keydown", e => {
  if (e.key==="Enter" && !e.shiftKey) { e.preventDefault(); send(); }
});

// Auto-resize textarea
$("user-input").addEventListener("input", function() {
  this.style.height = "auto";
  this.style.height = Math.min(this.scrollHeight, 100) + "px";
});

// ── Voice ─────────────────────────────────────────────────────────────────────
const vBtn = $("voice-btn");
if (!voice.ok) vBtn.classList.add("unsupported");

vBtn.addEventListener("click", async () => {
  if (!voice.ok) { addMsg("Voice not supported in this browser. Please use Chrome."); return; }
  if (voice.listening) { voice.stopSmart(); vBtn.classList.remove("recording"); $("mic-status").textContent="Transcribing..."; return; }
  vBtn.classList.add("recording"); $("mic-status").textContent="🎙️ Listening... (tap again to stop)";
  const t = await voice.startSmart(S.lang);
  vBtn.classList.remove("recording"); $("mic-status").textContent="";
  if (t) { $("user-input").value=t; send(t); }
  else if (voice._sttMode === "browser") { addMsg("Didn't catch that clearly — please try again or type your answer."); }
});

$("voice-toggle")?.addEventListener("change", e => { S.voiceOn = e.target.checked; });

// ── Info sheet (mobile) ───────────────────────────────────────────────────────
function openInfoSheet() {
  $("info-sheet").classList.add("open");
  $("sheet-overlay").classList.add("open");
}
$("info-fab")?.addEventListener("click", openInfoSheet);
$("menu-btn")?.addEventListener("click", openInfoSheet);
$("sheet-overlay")?.addEventListener("click", () => {
  $("info-sheet").classList.remove("open");
  $("sheet-overlay").classList.remove("open");
});

// ── Patient card ─────────────────────────────────────────────────────────────
function ageFromDob(iso) {
  if (!iso) return null;
  const dob = new Date(iso), today = new Date();
  if (isNaN(dob)) return null;
  let age = today.getFullYear() - dob.getFullYear();
  const hadBirthday = (today.getMonth() > dob.getMonth()) ||
                       (today.getMonth() === dob.getMonth() && today.getDate() >= dob.getDate());
  if (!hadBirthday) age--;
  return age;
}

function updatePatientCard() {
  const age = ageFromDob(S.reg.child_dob);
  const guardian = S.reg.guardian_name
    ? `${S.reg.guardian_name}${S.reg.guardian_relation ? ` (${S.reg.guardian_relation})` : ""}`
    : "—";
  const rows = [
    ["Child",    S.reg.child_name||"—"],
    ["Age",      age!==null ? `${age} yrs`:"—"],
    ["DOB",      S.reg.child_dob||"—"],
    ["Sex",      S.reg.child_sex||"—"],
    ["Guardian", guardian],
    ["Phone",    S.reg.phone||"—"],
    ["ID",       S.pid ? `#${S.pid}`:"—"],
  ];
  const html = rows.map(([l,v])=>`<div class="info-row"><span class="lbl">${l}</span><span class="val">${v}</span></div>`).join("");
  const desktop = $("patient-info");
  if (desktop) desktop.innerHTML = html;
  const mobile = $("patient-info-mobile");
  if (mobile) mobile.innerHTML = html;
  $("patient-card-section")?.style && ($("patient-card-section").style.display="block");
  loadPatientVideoSessions();
}

async function loadPatientVideoSessions() {
  if (!S.pid || !$("telemedicine-panel")) return;
  $("telemedicine-panel").style.display = "block";
  try {
    const sessions = await API.getVideoSessions(S.pid);
    $("patient-video-sessions").innerHTML = sessions.length
      ? sessions.map(s => `<div class="patient-video-session"><strong>${new Date(s.scheduled_at).toLocaleString([], { dateStyle:"medium", timeStyle:"short" })}</strong><a href="${s.meeting_url}" target="_blank" rel="noopener">Join video call ↗</a></div>`).join("")
      : `<small>No video sessions scheduled.</small>`;
  } catch { $("patient-video-sessions").innerHTML = `<small>Video scheduling unavailable.</small>`; }
}

$("patient-video-schedule-btn")?.addEventListener("click", async () => {
  const requested = $("patient-video-time").value;
  const status = $("patient-video-status");
  if (!S.pid || !requested) { status.textContent = "Choose a preferred time first."; return; }
  status.textContent = "Scheduling...";
  try {
    const session = await API.scheduleVideoSession(S.pid, new Date(requested).toISOString());
    status.textContent = `Booked for ${new Date(session.scheduled_at).toLocaleString([], { dateStyle:"medium", timeStyle:"short" })}.`;
    loadPatientVideoSessions();
  } catch (e) { status.textContent = `Could not schedule: ${e.message}`; }
});

// ── File uploads ──────────────────────────────────────────────────────────────
// The old sidebar/bottom-sheet "Documents" upload panel has been removed —
// ID proof collection now happens inline in the registration chat (see
// offerAadhaarUpload above). If general document upload (previous reports,
// prescriptions) is wanted back later, it's a good candidate for its own
// step in the chat flow rather than a separate always-visible panel.

// ── Get Started button (welcome screen) ─────────────────────────────────────
$("get-started-btn")?.addEventListener("click", () => {
  voice.stopSpeaking();   // stop any welcome-screen voice immediately
  hideWelcome(S.lang || "en");
});

// ── Language switcher (menu — sidebar on desktop, bottom sheet on mobile) ──
// Language can now be changed any time from the menu, not just on the
// welcome screen. Switching only changes S.lang; it does not restart
// registration or wipe answers already collected.
function updateLangUI() {
  document.querySelectorAll(".menu-lang-pill").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.lang === S.lang);
  });
}

function setLanguage(lang) {
  if (lang === S.lang) return;
  S.lang = lang;
  updateLangUI();
  const msg = {
    en:       "🌐 Language changed to English.",
    hi:       "🌐 भाषा हिंदी में बदल दी गई है।",
    hinglish: "🌐 Language Hinglish mein change kar diya gaya hai.",
  };
  addMsg(msg[lang] || msg.en);
  // Persist to the DB if registration already happened — keeps the backend
  // fallback and admin panel in sync with what's shown here, not just
  // whatever language was picked once at the start.
  if (S.pid) {
    API.setLanguage(S.pid, lang).catch(() => {}); // best-effort; data.language on /chat already covers the live session either way
  }
}

document.querySelectorAll(".menu-lang-pill").forEach(btn => {
  btn.addEventListener("click", () => setLanguage(btn.dataset.lang));
});

updateLangUI(); // reflect default language as active on load

// ── Theme switcher (Dark / Light) ────────────────────────────────────────
// Dark is the original look, kept as default. Preference is saved in
// localStorage (a real browser feature here — this is the deployed app,
// not a sandboxed artifact preview) so it persists across visits.
function updateThemeUI(theme) {
  document.querySelectorAll(".menu-theme-pill").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.theme === theme);
  });
}

function setTheme(theme) {
  document.body.classList.toggle("theme-light", theme === "light");
  updateThemeUI(theme);
  try { localStorage.setItem("neurovista-theme", theme); } catch {}
}

document.querySelectorAll(".menu-theme-pill").forEach(btn => {
  btn.addEventListener("click", () => setTheme(btn.dataset.theme));
});

(function initTheme() {
  let saved = "dark";
  try { saved = localStorage.getItem("neurovista-theme") || "dark"; } catch {}
  setTheme(saved);
})();

// ── Backend status ───────────────────────────────────────────────────────────
async function checkBackend() {
  const dot = $("backend-dot");
  try {
    await API.health(); dot?.classList.add("ok"); dot?.classList.remove("error");
  } catch {
    dot?.classList.add("error"); dot?.classList.remove("ok");
    addMsg("⚠️ Backend offline. Run: cd backend && python main.py");
  }
}

// ── Auth (basic login/signup) ───────────────────────────────────────────────
function setLoggedInUser(user) {
  S.user = user;
  localStorage.setItem("nv_user", JSON.stringify(user));
  const label = `👤 ${user.username}\n${user.contact_type === "email" ? "📧" : "📱"} ${user.contact}`;
  $("account-info").textContent = label;
  $("account-info-mobile") && ($("account-info-mobile").textContent = label);
}

function loadSavedUser() {
  try {
    const raw = localStorage.getItem("nv_user");
    if (!raw) return null;
    return JSON.parse(raw);
  } catch { return null; }
}

function showAuthScreen() {
  const landing = $("landing-screen");
  if (landing) {
    landing.style.opacity = "0";
    landing.style.transition = "opacity .25s ease";
    setTimeout(() => landing.remove(), 250);
  }
  $("auth-screen").style.display = "flex";
}
function hideAuthScreen(instant = false) {
  const as = $("auth-screen");
  if (!as) return;
  if (instant) { as.remove(); return; }
  as.style.opacity = "0"; as.style.transition = "opacity .3s";
  setTimeout(() => as.remove(), 300);
}

$("landing-start-btn")?.addEventListener("click", () => showAuthScreen());
$("landing-login-btn")?.addEventListener("click", () => showAuthScreen());
document.querySelectorAll(".landing-lang-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    S.lang = btn.dataset.lang || "en";
    document.querySelectorAll(".landing-lang-btn").forEach(item => item.classList.toggle("active", item === btn));
  });
});

document.querySelectorAll(".auth-tab").forEach(tab => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".auth-tab").forEach(t => t.classList.remove("active"));
    tab.classList.add("active");
    const isLogin = tab.dataset.tab === "login";
    $("login-form").style.display = isLogin ? "flex" : "none";
    $("signup-form").style.display = isLogin ? "none" : "flex";
    $("auth-error").textContent = "";
  });
});

$("login-form")?.addEventListener("submit", async e => {
  e.preventDefault();
  $("auth-error").textContent = "";
  const identifier = $("login-identifier").value.trim();
  const password = $("login-password").value;
  try {
    const user = await API.login({ identifier, password });
    setLoggedInUser(user);
    await proceedAfterAuth();
  } catch (err) {
    $("auth-error").textContent = err.message || "Login failed.";
  }
});

$("signup-form")?.addEventListener("submit", async e => {
  e.preventDefault();
  $("auth-error").textContent = "";
  const username = $("signup-username").value.trim();
  const contact = $("signup-contact").value.trim();
  const password = $("signup-password").value;
  try {
    const user = await API.signup({ username, contact, password });
    setLoggedInUser(user);
    await proceedAfterAuth();
  } catch (err) {
    $("auth-error").textContent = err.message || "Sign up failed.";
  }
});

// Google Sign-In / Phone OTP result — firebase-client.js does the actual
// Google popup / OTP verification (plain <script>, not a module, so it
// can't import proceedAfterAuth directly) and hands us back the same
// { id, username, contact, contact_type, token } shape API.login() returns.
window.addEventListener("nv-firebase-login", async (e) => {
  setLoggedInUser(e.detail);
  await proceedAfterAuth();
});

function logout() {
  localStorage.removeItem("nv_user");
  location.reload();
}
$("logout-btn")?.addEventListener("click", logout);
$("logout-btn-mobile")?.addEventListener("click", logout);

// ── "Already registered?" check — runs right after login/signup and on
// session restore, so a returning user sees their existing registration
// instead of being walked through the registration chat again. ───────────
const MODULE_LABELS = {
  1: "Registration", 2: "Consent", 3: "Medical History",
  4: "Symptom Assessment", 5: "Appointment Booking", 6: "Education",
};

async function proceedAfterAuth(instant = false) {
  hideAuthScreen(instant);
  if (!S.user?.id) { showWelcome(); return; }
  try {
    const r = await API.getByUser(S.user.id);
    if (r.has_registration) {
      showStatusScreen(r);
    } else {
      showWelcome();
    }
  } catch (e) {
    showWelcome(); // fail open — never block the app on this check
  }
}

function showStatusScreen(r) {
  const p = r.patient;
  const moduleLabel = MODULE_LABELS[r.current_module] || "Registration";
  const done = r.current_module >= 6;
  const currentModule = Math.min(Math.max(Number(r.current_module) || 1, 1), 6);
  const userName = S.user?.username || "there";
  $("dashboard-user-name").textContent = userName;
  $("dashboard-child-name").textContent = p.child_name || "Your child";
  $("dashboard-child-meta").textContent = `Patient #${p.id} · ${moduleLabel}`;
  $("dashboard-status-pill").textContent = done ? "Ready for care" : "In progress";
  $("dashboard-status-pill").classList.toggle("complete", done);
  $("dashboard-progress-label").textContent = `${done ? 6 : currentModule} of 6`;
  $("dashboard-progress-bar").style.width = `${done ? 100 : Math.round((currentModule / 6) * 100)}%`;
  document.querySelectorAll("#dashboard-steps .dashboard-step").forEach((step, index) => {
    const stepNumber = index + 1;
    step.classList.toggle("done", stepNumber < currentModule || done);
    step.classList.toggle("active", stepNumber === currentModule && !done);
  });
  $("status-summary").textContent = done
    ? `${p.child_name}'s registration is complete (Patient ID #${p.id}).`
    : `${p.child_name} is registered (Patient ID #${p.id}) — currently at: ${moduleLabel}.`;
  $("status-continue-btn").textContent = done ? "▶️ View / Continue" : "▶️ Continue Where You Left Off";
  $("status-screen").style.display = "flex";

  $("status-download-btn").onclick = () => window.open(API.registrationReportUrl(p.id), "_blank");

  $("status-continue-btn").onclick = () => {
    $("status-screen").style.display = "none";
    S.pid = p.id;
    S.lang = p.language || S.lang;
    S.reg = {
      child_name: p.child_name, child_dob: p.child_dob, child_sex: p.child_sex,
      guardian_name: p.guardian_name, guardian_relation: p.guardian_relation,
      phone: p.phone,
    };
    updatePatientCard();
    goToModule(r.current_module || 1);
  };

  $("status-new-btn").onclick = () => {
    $("status-screen").style.display = "none";
    S.pid = null; S.regStep = 0; S.reg = {};
    showWelcome();
  };
}

$("dashboard-logout-btn")?.addEventListener("click", logout);

// ── Init ──────────────────────────────────────────────────────────────────────
window.addEventListener("load", async () => {
  window.speechSynthesis?.getVoices();
  buildModuleBar();

  const saved = loadSavedUser();
  if (saved && saved.token) {
    setLoggedInUser(saved);
    await proceedAfterAuth(true);
  } else {
    // New visitors begin with the public care overview; auth opens from its CTA.
    $("landing-screen")?.style.setProperty("display", "block");
  }

  await checkBackend();
});