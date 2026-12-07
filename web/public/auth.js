// Amazon Cognito sign-in for the dashboard, using plain fetch (no SDK, no third-party script).
// Settings come from /config.json: written by the deploy workflow in production and by
// scripts/dev.sh locally (where "endpoint" points at the local Cognito stand-in).
// The session lives in sessionStorage: it survives a reload but ends when the tab is closed.

const KEY = "nyc-taxi-session";
let cfg = null;
let session = load();
const listeners = [];

export async function init() {
  const r = await fetch("/config.json", { cache: "no-store" });
  if (!r.ok) throw new Error("Login is not configured (config.json missing).");
  cfg = await r.json();
  return cfg;
}

function endpoint() {
  return cfg.endpoint || `https://cognito-idp.${cfg.region}.amazonaws.com/`;
}

async function call(action, body) {
  const r = await fetch(endpoint(), {
    method: "POST",
    headers: { "Content-Type": "application/x-amz-json-1.1", "X-Amz-Target": `AWSCognitoIdentityProviderService.${action}` },
    body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const e = new Error(data.message || data.Message || `${action} failed`);
    e.code = String(data.__type || "").split("#").pop();
    throw e;
  }
  return data;
}

// Read (not verify) the token's claims: the API verifies the signature on every call.
function claims(jwt) {
  const b64 = jwt.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  return JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))));
}

function load() {
  try { return JSON.parse(sessionStorage.getItem(KEY)); } catch { return null; }
}

function save(result) {
  const c = claims(result.IdToken);
  session = { id: result.IdToken, refresh: result.RefreshToken || session?.refresh, email: c.email, exp: c.exp };
  try { sessionStorage.setItem(KEY, JSON.stringify(session)); } catch { /* private mode: memory only */ }
}

function notify() {
  listeners.forEach((fn) => fn(currentUser()));
}

export function currentUser() {
  return session ? { email: session.email } : null;
}

export function onChange(fn) {
  listeners.push(fn);
}

export async function signIn(email, password) {
  const r = await call("InitiateAuth", {
    ClientId: cfg.clientId, AuthFlow: "USER_PASSWORD_AUTH",
    AuthParameters: { USERNAME: email, PASSWORD: password },
  });
  if (!r.AuthenticationResult) throw Object.assign(new Error("Extra sign-in step required"), { code: r.ChallengeName });
  save(r.AuthenticationResult);
  notify();
}

// Returns true when the account is ready; false when the emailed code must be entered first.
export async function signUp(email, password) {
  const r = await call("SignUp", {
    ClientId: cfg.clientId, Username: email, Password: password,
    UserAttributes: [{ Name: "email", Value: email }],
  });
  return !!r.UserConfirmed;
}

export async function confirmSignUp(email, code) {
  await call("ConfirmSignUp", { ClientId: cfg.clientId, Username: email, ConfirmationCode: code });
}

export async function resendCode(email) {
  await call("ResendConfirmationCode", { ClientId: cfg.clientId, Username: email });
}

export const SESSION_EXPIRED = "Your session expired. Please sign in again.";
let refreshing = null;

// A valid ID token for the API; refreshed silently a minute before it expires (tokens last 1 hour).
// The dashboard asks for several tables at once, so they share one refresh.
export async function idToken() {
  if (!session) throw new Error("Not signed in");
  if (session.exp - 60 > Date.now() / 1000) return session.id;
  refreshing ||= refresh().finally(() => { refreshing = null; });
  return refreshing;
}

async function refresh() {
  try {
    const r = await call("InitiateAuth", {
      ClientId: cfg.clientId, AuthFlow: "REFRESH_TOKEN_AUTH",
      AuthParameters: { REFRESH_TOKEN: session.refresh },
    });
    save(r.AuthenticationResult);
    return session.id;
  } catch (e) {
    // Cognito refused the refresh token (it lasts 1 day, or it was revoked, or the account was
    // removed): end the session and show the sign-in page, not a dashboard that can't load data.
    if (["NotAuthorizedException", "UserNotFoundException", "InvalidParameterException"].includes(e.code)) {
      signOut(SESSION_EXPIRED);
      throw new Error(SESSION_EXPIRED);
    }
    throw new Error("Could not reach the sign-in service. Check your connection and try again.");
  }
}

// reason: optional message for the sign-in page (e.g. SESSION_EXPIRED).
export async function signOut(reason = "") {
  if (!session) return;
  const token = session.refresh;
  session = null;
  try { sessionStorage.removeItem(KEY); } catch { /* ignore */ }
  listeners.forEach((fn) => fn(null, reason));
  // Revoke the refresh token too, so a copied token can't mint new sessions.
  if (token) call("RevokeToken", { ClientId: cfg.clientId, Token: token }).catch(() => {});
}
