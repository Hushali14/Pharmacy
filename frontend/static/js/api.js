// NeuroVista AI — API Client
// Groq key NEVER here — stays on server
// The backend serves this frontend in both local and hosted deployments.
export const BASE = `${location.origin}/api`;

async function req(path, opts = {}) {
  try {
    const res = await fetch(`${BASE}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try { const b = await res.json(); msg = b.detail || msg; } catch {}
      throw new Error(msg);
    }
    return res.json();
  } catch (e) {
    if (e.message?.includes("fetch")) throw new Error("Cannot reach backend server.");
    throw e;
  }
}

export const API = {
  health:          ()    => req("/health"),
  register:        data  => req("/patients/register",   { method:"POST", body:JSON.stringify(data) }),
  chat:            data  => req("/patients/chat",        { method:"POST", body:JSON.stringify(data) }),
  advanceModule:   data  => req("/patients/advance-module", { method:"POST", body:JSON.stringify(data) }),
  consentMulti:    data  => req("/patients/consent-multi", { method:"POST", body:JSON.stringify(data) }),
  setLanguage:     (patient_id, language) => req("/patients/set-language", { method:"POST", body:JSON.stringify({patient_id, language}) }),
  validateAge:     age   => req("/patients/validate-age",{ method:"POST", body:JSON.stringify({age_years:age}) }),
  validateName:    (text, field_label="Name") => req("/patients/validate-name",{ method:"POST", body:JSON.stringify({text, field_label}) }),
  validatePhone:   text  => req("/patients/validate-phone",{ method:"POST", body:JSON.stringify({text}) }),
  validateAadhaar: text  => req("/patients/validate-aadhaar",{ method:"POST", body:JSON.stringify({text}) }),
  detectLanguage: async  text => {
    try { return (await req("/patients/detect-language",{ method:"POST", body:JSON.stringify({text}) })).language; }
    catch { return "en"; }
  },
  uploadFile: (pid, file, type="general") => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("file_type", type);
    return fetch(`${BASE}/files/upload/${pid}`, { method:"POST", body:fd })
      .then(async r => { if (!r.ok) throw new Error(await r.text()); return r.json(); });
  },
  registrationReportUrl: pid => `${BASE}/patients/${pid}/report/registration`,
  appointmentReportUrl:  pid => `${BASE}/patients/${pid}/report/appointment`,
  signup: data => req("/auth/signup", { method:"POST", body:JSON.stringify(data) }),
  login:  data => req("/auth/login",  { method:"POST", body:JSON.stringify(data) }),
  forgotPassword: (account_type, email) => req("/auth/password/forgot", {
    method:"POST", body:JSON.stringify({ account_type, email }),
  }),
  firebaseLogin: idToken => req("/auth/firebase-login", { method:"POST", body:JSON.stringify({ id_token: idToken }) }),
  validateSession: (token, account_type) => req("/auth/session", {
    method:"POST", body:JSON.stringify({ token, account_type }),
  }),
  logoutSession: token => req("/auth/logout", {
    method:"POST", body:JSON.stringify({ token }), keepalive:true,
  }),
  getByUser: userId => req(`/patients/by-user/${userId}`),
  getVideoSessions: pid => req(`/patients/${pid}/video-sessions`),
  scheduleVideoSession: (pid, requested_at) => req(`/patients/${pid}/video-sessions`, { method:"POST", body:JSON.stringify({ patient_id: pid, requested_at }) }),
};