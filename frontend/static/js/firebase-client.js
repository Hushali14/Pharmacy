// Firebase client — handles the Google Sign-In popup and Phone OTP flow,
// then hands the resulting Firebase ID token to the backend
// (/api/auth/firebase-login), which verifies it and returns our own app
// session token — same shape as the password login response. app.js
// listens for the "nv-firebase-login" event and treats it exactly like a
// password login result.
//
// If firebase-config.js still has placeholder keys, this file disables
// the Google/Phone-OTP buttons with an explanatory title instead of
// throwing — password login keeps working either way.

(function () {
  const cfg = window.FIREBASE_CONFIG || {};
  const configured = cfg.apiKey && cfg.apiKey !== "REPLACE_ME";

  const googleBtn = document.getElementById("google-signin-btn");
  const otpRequestForm = document.getElementById("phone-otp-request-form");
  const otpVerifyForm = document.getElementById("phone-otp-verify-form");
  const otpChangeBtn = document.getElementById("phone-otp-change-number");
  const authError = document.getElementById("auth-error");

  function setError(msg) { if (authError) authError.textContent = msg || ""; }

  function emitLoginResult(user) {
    window.dispatchEvent(new CustomEvent("nv-firebase-login", { detail: user }));
  }

  if (!configured) {
    if (googleBtn) {
      googleBtn.disabled = true;
      googleBtn.title = "Google/Phone sign-in isn't set up yet — ask your developer to fill in firebase-config.js";
      googleBtn.style.opacity = "0.5";
    }
    if (otpRequestForm) {
      [...otpRequestForm.elements].forEach(el => el.disabled = true);
      otpRequestForm.title = googleBtn?.title || "";
    }
    return; // password login still works fine without Firebase
  }

  firebase.initializeApp(cfg);
  const auth = firebase.auth();

  async function finishFirebaseLogin(idToken) {
    try {
      const res = await fetch(`${(window.API_BASE) || (location.origin + "/api")}/auth/firebase-login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id_token: idToken }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || "Sign-in failed.");
      }
      const user = await res.json();
      emitLoginResult(user);
    } catch (e) {
      setError(e.message || "Sign-in failed.");
    }
  }

  // ── Google Sign-In ─────────────────────────────────────────────────────
  googleBtn?.addEventListener("click", async () => {
    setError("");
    try {
      const provider = new firebase.auth.GoogleAuthProvider();
      const result = await auth.signInWithPopup(provider);
      const idToken = await result.user.getIdToken();
      await finishFirebaseLogin(idToken);
    } catch (e) {
      setError(e.message || "Google sign-in failed.");
    }
  });

  // ── Phone OTP ──────────────────────────────────────────────────────────
  // Firebase requires an (invisible) reCAPTCHA verifier before sending an
  // SMS OTP, to stop the free tier from being abused for spam.
  let recaptchaVerifier = null;
  let confirmationResult = null;

  function ensureRecaptcha() {
    if (recaptchaVerifier) return recaptchaVerifier;
    recaptchaVerifier = new firebase.auth.RecaptchaVerifier("recaptcha-container", { size: "invisible" });
    return recaptchaVerifier;
  }

  otpRequestForm?.addEventListener("submit", async e => {
    e.preventDefault();
    setError("");
    const raw = document.getElementById("phone-otp-number").value.trim();
    const digits = raw.replace(/\D/g, "").slice(-10);
    if (digits.length !== 10) { setError("Enter a valid 10-digit mobile number."); return; }
    const e164 = `+91${digits}`;   // NeuroVista Eye Care is India-only for now

    try {
      confirmationResult = await auth.signInWithPhoneNumber(e164, ensureRecaptcha());
      otpRequestForm.style.display = "none";
      otpVerifyForm.style.display = "flex";
    } catch (e) {
      setError(e.message || "Couldn't send OTP — please try again.");
      // A failed send can leave the invisible reCAPTCHA in a bad state —
      // reset it so the next attempt gets a fresh one.
      recaptchaVerifier?.clear();
      recaptchaVerifier = null;
    }
  });

  otpVerifyForm?.addEventListener("submit", async e => {
    e.preventDefault();
    setError("");
    const code = document.getElementById("phone-otp-code").value.trim();
    if (!confirmationResult) { setError("Please request a new OTP."); return; }
    try {
      const result = await confirmationResult.confirm(code);
      const idToken = await result.user.getIdToken();
      await finishFirebaseLogin(idToken);
    } catch (e) {
      setError("Incorrect or expired OTP — please try again.");
    }
  });

  otpChangeBtn?.addEventListener("click", () => {
    otpVerifyForm.style.display = "none";
    otpRequestForm.style.display = "flex";
    document.getElementById("phone-otp-code").value = "";
    confirmationResult = null;
  });
})();
