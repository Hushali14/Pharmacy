// Sessions live in sessionStorage: closing the tab/app (or opening it fresh)
// always lands on the login screen. Old persistent sessions are wiped.
try { ["admin", "pharmacy"].forEach(r => localStorage.removeItem(`nv_staff_session_${r}`)); } catch {}

// The secret portal key is the 2nd segment of /s/<key>/page — sent with every
// staff sign-in call so the server can treat outsiders as if the API isn't there.
export const portalKey = () => (location.pathname.match(/^\/s\/([^/]+)\//) || [])[1] || "";
export const portalHeaders = () => ({ "X-Portal-Key": portalKey() });

const sessionKey = role => `nv_staff_session_${role}`;

export function readStaffSession(role) {
  try {
    const session = JSON.parse(sessionStorage.getItem(sessionKey(role)) || "null");
    if (!session?.token || !Number.isFinite(Date.parse(session.expires_at)) ||
        Date.parse(session.expires_at) <= Date.now()) {
      sessionStorage.removeItem(sessionKey(role));
      return null;
    }
    return session;
  } catch {
    sessionStorage.removeItem(sessionKey(role));
    return null;
  }
}

export function saveStaffSession(role, session) {
  sessionStorage.setItem(sessionKey(role), JSON.stringify(session));
}

export function clearStaffSession(role) {
  const session = readStaffSession(role);
  sessionStorage.removeItem(sessionKey(role));
  return session?.token || "";
}

export function staffSessionHeaders(role) {
  const session = readStaffSession(role);
  return session ? { "X-Staff-Session": session.token } : {};
}

export async function validateStaffSession(role, session) {
  const response = await fetch(`${location.origin}/api/auth/session`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token: session.token, account_type: role }),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "Please sign in again.");
  return body;
}
