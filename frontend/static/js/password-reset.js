const $ = id => document.getElementById(id);
const form = $("password-reset-form");
const token = new URLSearchParams(location.hash.slice(1)).get("token") || "";

form.addEventListener("submit", async event => {
  event.preventDefault();
  const status = $("password-reset-status");
  const submit = $("password-reset-submit");
  const password = $("reset-new-password").value;
  status.textContent = "";
  if (!token) {
    status.textContent = "This reset link is missing or invalid. Request a new one.";
    submit.disabled = true;
    return;
  }
  if (password !== $("reset-confirm-password").value) {
    status.textContent = "The passwords do not match.";
    return;
  }

  submit.disabled = true;
  try {
    const response = await fetch(`${location.origin}/api/auth/password/reset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, new_password: password }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || "Password reset failed.");

    const destinations = {
      patient: "/",
      admin: "/",
      pharmacy: "/",
    };
    const href = destinations[body.account_type];
    if (!href) throw new Error("Password was changed, but the sign-in destination is unavailable.");
    if (body.account_type === "patient") localStorage.removeItem("nv_user");
    history.replaceState(null, "", location.pathname);
    form.hidden = true;
    status.className = "billing-success";
    status.textContent = body.account_type === "patient"
      ? "Password updated. Sign in with your new password."
      : "Password updated. Open your private staff link and sign in with the new password.";
    const link = $("password-reset-login-link");
    link.href = href;
    link.hidden = false;
  } catch (error) {
    status.className = "admin-error";
    status.textContent = error.message || "Password reset failed.";
  } finally {
    submit.disabled = false;
  }
});
