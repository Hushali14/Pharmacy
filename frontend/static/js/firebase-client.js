// Firebase signs users in in the browser; the API verifies every ID token.
(function () {
  const googleBtn = document.getElementById("google-signin-btn");
  const staffGoogleBtn = document.getElementById("staff-google-signin-btn");
  const otpRequestForm = document.getElementById("phone-otp-request-form");
  const otpVerifyForm = document.getElementById("phone-otp-verify-form");
  const otpChangeBtn = document.getElementById("phone-otp-change-number");
  const staffFirebaseStatus = document.getElementById("staff-firebase-status");
  const authError = document.getElementById("auth-error") || staffFirebaseStatus;
  const configStatus = document.getElementById("firebase-config-status") || staffFirebaseStatus;
  let auth = null;
  let recaptchaVerifier = null;
  let confirmationResult = null;

  function setError(message) {
    if (authError) {
      authError.classList.remove("auth-success");
      authError.textContent = message || "";
    }
  }

  function emitLoginResult(user) {
    window.dispatchEvent(new CustomEvent("nv-firebase-login", { detail: user }));
  }

  function setFirebaseEnabled(enabled, message = "") {
    if (googleBtn) {
      googleBtn.disabled = !enabled;
      googleBtn.title = message;
      googleBtn.style.opacity = enabled ? "" : "0.5";
    }
    if (staffGoogleBtn) {
      staffGoogleBtn.disabled = !enabled;
      staffGoogleBtn.title = message;
      staffGoogleBtn.style.opacity = enabled ? "" : "0.5";
    }
    if (otpRequestForm) {
      [...otpRequestForm.elements].forEach(element => { element.disabled = !enabled; });
      otpRequestForm.title = message;
    }
    if (configStatus) configStatus.textContent = message;
  }

  function isCompleteConfig(config) {
    return ["apiKey", "authDomain", "projectId", "storageBucket", "messagingSenderId", "appId"]
      .every(key => typeof config[key] === "string" && config[key].trim() && config[key] !== "REPLACE_ME");
  }

  async function finishFirebaseLogin(idToken) {
    const response = await fetch(`${location.origin}/api/auth/firebase-login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id_token: idToken }),
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || "Sign-in failed.");
    }
    emitLoginResult(await response.json());
  }

  async function finishStaffFirebaseLogin(idToken, role) {
    const portalKey = (location.pathname.match(/^\/s\/([^/]+)\//) || [])[1] || "";
    const response = await fetch(`${location.origin}/api/auth/firebase-staff-login`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Portal-Key": portalKey },
      body: JSON.stringify({ id_token: idToken, role }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "Staff Google sign-in failed.");
    window.dispatchEvent(new CustomEvent("nv-staff-firebase-login", { detail: body }));
  }

  async function initializeFirebase() {
    setFirebaseEnabled(false, "Checking Firebase sign-in configuration…");
    let config = window.FIREBASE_CONFIG || {};
    let serverVerificationConfigured = false;
    try {
      const response = await fetch(`${location.origin}/api/auth/firebase-config`, { cache: "no-store" });
      if (!response.ok) throw new Error(`Configuration request failed (${response.status}).`);
      const result = await response.json();
      serverVerificationConfigured = result.serverVerificationConfigured === true;
      if (result.configured) config = result.config;
      else if (!isCompleteConfig(config)) {
        setFirebaseEnabled(
          false,
          "Firebase sign-in is not configured. Add the Web App SDK values from Firebase Console to backend/.env.",
        );
        return;
      }
    } catch (error) {
      if (!isCompleteConfig(config)) {
        setFirebaseEnabled(false, `Could not load Firebase settings: ${error.message}`);
        return;
      }
    }

    if (!isCompleteConfig(config)) {
      setFirebaseEnabled(false, "Firebase Web App settings are incomplete. Password login remains available.");
      return;
    }
    if (!serverVerificationConfigured) {
      setFirebaseEnabled(
        false,
        "Firebase sign-in is unavailable because backend service-account verification is not configured. Password login remains available.",
      );
      return;
    }
    if (!window.firebase?.auth) {
      setFirebaseEnabled(false, "Firebase SDK did not load. Check the network connection and reload.");
      return;
    }

    try {
      const app = window.firebase.apps.length ? window.firebase.app() : window.firebase.initializeApp(config);
      auth = app.auth();
    } catch (error) {
      setFirebaseEnabled(false, `Firebase could not start: ${error.message}`);
      return;
    }
    setFirebaseEnabled(true);

    googleBtn?.addEventListener("click", async () => {
      setError("");
      googleBtn.disabled = true;
      try {
        const result = await auth.signInWithPopup(new window.firebase.auth.GoogleAuthProvider());
        await finishFirebaseLogin(await result.user.getIdToken());
      } catch (error) {
        setError(error.message || "Google sign-in failed.");
      } finally {
        googleBtn.disabled = false;
      }
    });

    staffGoogleBtn?.addEventListener("click", async () => {
      setError("");
      const status = document.getElementById("staff-firebase-status");
      if (status) status.textContent = "";
      staffGoogleBtn.disabled = true;
      try {
        const result = await auth.signInWithPopup(new window.firebase.auth.GoogleAuthProvider());
        await finishStaffFirebaseLogin(
          await result.user.getIdToken(),
          staffGoogleBtn.dataset.staffRole,
        );
      } catch (error) {
        const message = error.message || "Staff Google sign-in failed.";
        if (status) status.textContent = message;
        else setError(message);
      } finally {
        staffGoogleBtn.disabled = false;
      }
    });

    otpRequestForm?.addEventListener("submit", async event => {
      event.preventDefault();
      setError("");
      const raw = document.getElementById("phone-otp-number").value.trim();
      const digits = raw.replace(/\D/g, "").slice(-10);
      if (digits.length !== 10) {
        setError("Enter a valid 10-digit mobile number.");
        return;
      }
      const submit = otpRequestForm.querySelector('button[type="submit"]');
      submit.disabled = true;
      try {
        if (!recaptchaVerifier) {
          recaptchaVerifier = new window.firebase.auth.RecaptchaVerifier(
            "recaptcha-container", { size: "invisible" },
          );
        }
        confirmationResult = await auth.signInWithPhoneNumber(`+91${digits}`, recaptchaVerifier);
        otpRequestForm.style.display = "none";
        otpVerifyForm.style.display = "flex";
      } catch (error) {
        setError(error.message || "Couldn't send OTP. Check Firebase phone provider and authorized domains.");
        recaptchaVerifier?.clear();
        recaptchaVerifier = null;
      } finally {
        submit.disabled = false;
      }
    });

    otpVerifyForm?.addEventListener("submit", async event => {
      event.preventDefault();
      setError("");
      const code = document.getElementById("phone-otp-code").value.trim();
      if (!confirmationResult) {
        setError("Please request a new OTP.");
        return;
      }
      const submit = otpVerifyForm.querySelector('button[type="submit"]');
      submit.disabled = true;
      try {
        const result = await confirmationResult.confirm(code);
        await finishFirebaseLogin(await result.user.getIdToken());
      } catch (error) {
        setError(error.message || "Incorrect or expired OTP. Please try again.");
      } finally {
        submit.disabled = false;
      }
    });

    otpChangeBtn?.addEventListener("click", () => {
      otpVerifyForm.style.display = "none";
      otpRequestForm.style.display = "flex";
      document.getElementById("phone-otp-code").value = "";
      confirmationResult = null;
    });

    window.addEventListener("nv-logout", () => auth.signOut());
  }

  initializeFirebase();
})();
