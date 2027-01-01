// Phone notifications for the away link: Firebase (FCM HTTP v1) and Apple (APNs, token auth).
//
// The room never sees an alert's words: the PC seals them with the phone's key and the room passes on only
// {k: kind, n: sealed note}. The phone opens the note and shows the words (Android: a data message; iPhone: a
// notification service extension replaces the plain "SprigCast alert" text). "pc_offline" has no note: the phone
// writes that one itself.
//
// Sign-in tokens for Google and Apple are made at most once every 50 minutes per Worker copy (RS256 / ES256 cost
// ~1 ms of CPU each), and kept only in memory.

const TOKEN_LIFE_MS = 50 * 60 * 1000;
const FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging";
const GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token";
const PLAIN_TITLE = "SprigCast";
const PLAIN_BODY = "SprigCast alert";

const cache = { fcm: null, apns: null, apns_sandbox: null };

/** Only for tests: forget the cached sign-in tokens. */
export function forgetTokens() {
  cache.fcm = null;
  cache.apns = null;
  cache.apns_sandbox = null;
}

function b64url(bytes) {
  let text = "";
  for (const b of bytes) text += String.fromCharCode(b);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

const b64urlText = (text) => b64url(new TextEncoder().encode(text));

function pemBytes(pem) {
  const body = String(pem).replace(/-----[^-]+-----/g, "").replace(/\s+/g, "");
  return Uint8Array.from(atob(body), (c) => c.charCodeAt(0));
}

async function signJwt(header, claims, key, algorithm) {
  const unsigned = `${b64urlText(JSON.stringify(header))}.${b64urlText(JSON.stringify(claims))}`;
  const signature = await crypto.subtle.sign(algorithm, key, new TextEncoder().encode(unsigned));
  return `${unsigned}.${b64url(new Uint8Array(signature))}`;
}

function serviceAccount(env) {
  try {
    const account = JSON.parse(String(env.FCM_SERVICE_ACCOUNT || "").replace(/^\uFEFF/, ""));
    return account.client_email && account.private_key && account.project_id ? account : null;
  } catch {
    return null;
  }
}

/** Which kinds of phone this Worker can notify, from the secrets it has. */
export function pushReady(env) {
  return { fcm: !!serviceAccount(env), apns: !!apnsKey(env, false), apns_sandbox: !!apnsKey(env, true) };
}

/** The Apple key for this kind of build: one "Sandbox & Production" key, or a sandbox-only one beside it. */
// Secrets piped in from Windows PowerShell end with a line break: ids and names are trimmed before use.
const plain = (value) => String(value || "").trim();

function apnsKey(env, sandbox) {
  if (!plain(env.APNS_TEAM_ID) || !plain(env.APNS_TOPIC)) return null;
  if (sandbox && env.APNS_KEY_SANDBOX && plain(env.APNS_KEY_ID_SANDBOX)) {
    return { pem: env.APNS_KEY_SANDBOX, id: plain(env.APNS_KEY_ID_SANDBOX), slot: "apns_sandbox" };
  }
  return env.APNS_KEY && plain(env.APNS_KEY_ID) ? { pem: env.APNS_KEY, id: plain(env.APNS_KEY_ID), slot: "apns" } : null;
}

// Apple's and Google's answers that mean the PHONE's token is no longer good (forget it). Anything else, such as
// BadEnvironmentKeyInToken or ExpiredProviderToken, is our key's fault and keeps the phone's token.
const APPLE_GONE = ["BadDeviceToken", "DeviceTokenNotForTopic", "Unregistered"];
const GOOGLE_GONE = ["UNREGISTERED"];

async function reason(reply) {
  try {
    const body = await reply.json();
    if (body.reason) return String(body.reason);
    const details = (body.error && body.error.details) || [];
    const code = details.map((d) => d.errorCode).find(Boolean);
    return String(code || (body.error && body.error.status) || "");
  } catch {
    return "";
  }
}

async function fcmToken(env, account) {
  if (cache.fcm && cache.fcm.until > Date.now()) return cache.fcm.token;
  const key = await crypto.subtle.importKey("pkcs8", pemBytes(account.private_key),
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["sign"]);
  const iat = Math.floor(Date.now() / 1000);
  const jwt = await signJwt({ alg: "RS256", typ: "JWT" },
    { iss: account.client_email, scope: FCM_SCOPE, aud: GOOGLE_TOKEN_URL, iat, exp: iat + 3600 },
    key, "RSASSA-PKCS1-v1_5");
  const reply = await fetch(GOOGLE_TOKEN_URL, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: `grant_type=${encodeURIComponent("urn:ietf:params:oauth:grant-type:jwt-bearer")}&assertion=${jwt}`,
  });
  if (!reply.ok) return "";
  const { access_token: token } = await reply.json();
  if (!token) return "";
  cache.fcm = { token, until: Date.now() + TOKEN_LIFE_MS };
  return token;
}

async function apnsToken(env, apple) {
  const held = cache[apple.slot];
  if (held && held.until > Date.now()) return held.token;
  const key = await crypto.subtle.importKey("pkcs8", pemBytes(apple.pem), { name: "ECDSA", namedCurve: "P-256" },
    false, ["sign"]);
  const token = await signJwt({ alg: "ES256", kid: apple.id },
    { iss: plain(env.APNS_TEAM_ID), iat: Math.floor(Date.now() / 1000) }, key, { name: "ECDSA", hash: "SHA-256" });
  cache[apple.slot] = { token, until: Date.now() + TOKEN_LIFE_MS };
  return token;
}

/**
 * Send one notification. target = {fcm, ios} or {apns, sandbox}; data = {k, n?}.
 * Returns "sent", "gone" (the phone's notification token is no longer valid: forget it), "off" (no key for this
 * kind of phone) or "failed".
 */
export async function sendPush(env, target, data) {
  try {
    if (target.fcm) {
      const account = serviceAccount(env);
      if (!account) return "off";
      const token = await fcmToken(env, account);
      if (!token) return "failed";
      const message = { token: target.fcm, data, android: { priority: "high", ttl: "300s" } };
      if (target.ios) {
        message.apns = { headers: { "apns-priority": "10", "apns-expiration": String(Math.floor(Date.now() / 1000) + 300) },
          payload: { aps: { alert: { title: PLAIN_TITLE, body: PLAIN_BODY }, "mutable-content": 1 } } };
      }
      const reply = await fetch(`https://fcm.googleapis.com/v1/projects/${account.project_id}/messages:send`, {
        method: "POST",
        headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
        body: JSON.stringify({ message }),
      });
      if (reply.ok) return "sent";
      if (reply.status === 401) cache.fcm = null;
      const why = await reason(reply);
      if (reply.status === 404 || GOOGLE_GONE.includes(why)) return "gone";
      return "failed";
    }
    if (target.apns) {
      const apple = apnsKey(env, target.sandbox);
      if (!apple) return "off";
      const host = target.sandbox ? "api.sandbox.push.apple.com" : "api.push.apple.com";
      const reply = await fetch(`https://${host}/3/device/${target.apns}`, {
        method: "POST",
        headers: {
          authorization: `bearer ${await apnsToken(env, apple)}`,
          "apns-topic": plain(env.APNS_TOPIC),
          "apns-push-type": "alert",
          "apns-priority": "10",
          "apns-expiration": String(Math.floor(Date.now() / 1000) + 300),
          "content-type": "application/json",
        },
        body: JSON.stringify({ aps: { alert: { title: PLAIN_TITLE, body: PLAIN_BODY }, "mutable-content": 1 }, ...data }),
      });
      if (reply.ok) return "sent";
      if (reply.status === 403) cache[apple.slot] = null; // ExpiredProviderToken and the like: a new one next time
      const why = await reason(reply);
      if (reply.status === 410 || APPLE_GONE.includes(why)) return "gone";
      return "failed";
    }
    return "off";
  } catch {
    return "failed";
  }
}
