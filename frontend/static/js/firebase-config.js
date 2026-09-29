// Firebase project config — these are PUBLIC identifiers (not secrets),
// safe to ship in frontend JS. Get them from:
// Firebase Console → Project Settings → General → "Your apps" → Web app → SDK setup.
//
// Until these are filled in, firebase-client.js detects the placeholder
// and disables the Google/Phone-OTP buttons gracefully — the app still
// works fine with username/password login.
window.FIREBASE_CONFIG = {
  apiKey: "REPLACE_ME",
  authDomain: "REPLACE_ME.firebaseapp.com",
  projectId: "REPLACE_ME",
  storageBucket: "REPLACE_ME.appspot.com",
  messagingSenderId: "REPLACE_ME",
  appId: "REPLACE_ME",
};
