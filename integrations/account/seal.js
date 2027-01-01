// Encryption for SprigCast accounts (user 2026-12-30: "encrypt the data make sure nothing can be leaked").
//
// Every account gets its own random AES-256-GCM key. That key is stored only wrapped (sealed) with DATA_KEY, a
// Worker secret that never sits in the database. Everything personal in the database is sealed with the account's
// key: the profile, every linked sign-in, the picture, every backup and the 2FA secret. Each sealed value carries
// the account id and the field it belongs to as extra checked data, so a sealed value copied into another row or
// another account fails to open. Sign-ins are found by an HMAC of "place:id" with LOOKUP_KEY (another secret), so
// the database holds no platform ids in the clear either. Delete Account drops the rows and the wrapped key at once.
// Cloudflare's database recovery copies (up to 30 days) still hold them sealed; we never restore from those.

const encoder = new TextEncoder();
const decoder = new TextDecoder();

function fromBase64(text) {
  return Uint8Array.from(atob(String(text || "")), (char) => char.charCodeAt(0));
}

export function toBase64Url(bytes) {
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function fromBase64Url(text) {
  return fromBase64(String(text).replace(/-/g, "+").replace(/_/g, "/"));
}

const keyCache = new Map();

// DATA_KEY: 32 random bytes, base64. Anything else is refused, so a short or empty secret can't seal anything.
export async function masterKey(env) {
  const raw = fromBase64(env.DATA_KEY);
  if (raw.length !== 32) throw new Error("DATA_KEY must be 32 bytes");
  const cached = keyCache.get(env.DATA_KEY);
  if (cached) return cached;
  const key = await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
  keyCache.set(env.DATA_KEY, key);
  return key;
}

async function rawSeal(key, bytes, aad) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const box = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: encoder.encode(aad) },
    key, bytes));
  const out = new Uint8Array(12 + box.length);
  out.set(iv);
  out.set(box, 12);
  return out;
}

async function rawOpen(key, sealed, aad) {
  const bytes = sealed instanceof Uint8Array ? sealed : new Uint8Array(sealed);
  if (bytes.length < 29) throw new Error("sealed value too short");
  return new Uint8Array(await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: bytes.slice(0, 12), additionalData: encoder.encode(aad) }, key, bytes.slice(12)));
}

// A new account key: {key, wrapped} where wrapped is what goes in the database.
export async function newAccountKey(env, account) {
  const raw = crypto.getRandomValues(new Uint8Array(32));
  const wrapped = await rawSeal(await masterKey(env), raw, `key:${account}`);
  const key = await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
  return { key, wrapped };
}

export async function openAccountKey(env, account, wrapped) {
  const raw = await rawOpen(await masterKey(env), wrapped, `key:${account}`);
  return crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]);
}

export function seal(key, account, field, bytes) {
  return rawSeal(key, bytes, `${account}:${field}`);
}

export function open(key, account, field, sealed) {
  return rawOpen(key, sealed, `${account}:${field}`);
}

export async function sealJson(key, account, field, value) {
  return seal(key, account, field, encoder.encode(JSON.stringify(value)));
}

export async function openJson(key, account, field, sealed) {
  return JSON.parse(decoder.decode(await open(key, account, field, sealed)));
}

async function hmac(secret, text) {
  if (!secret || String(secret).length < 32) throw new Error("secret too short");
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false,
    ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", key, encoder.encode(text)));
}

// How a sign-in ("twitch:123") is found without keeping it in the clear.
export async function lookupOf(env, sub) {
  return toBase64Url(await hmac(env.LOOKUP_KEY, `link:${sub}`));
}

// How a recovery code is found (and checked) without keeping it.
export async function recoveryHash(env, code) {
  return toBase64Url(await hmac(env.LOOKUP_KEY, `recovery:${code}`));
}

// The account session the app keeps in the system keychain: "sba1.<payload>.<signature>", payload {acc, g, at, exp,
// sid}. sid names the device's row in the sessions table (the device list); sessions made before it have none.
// g is the account's sign-in generation: Sign Out Everywhere and 2FA changes raise it, which ends every session.
// at is when the person really signed in (renewals keep it), so careful actions can ask for a recent sign-in and a
// session can't be renewed forever.
const SESSION_PREFIX = "sba1";

async function sessionKey(env) {
  if (!env.SESSION_KEY || String(env.SESSION_KEY).length < 32) throw new Error("SESSION_KEY too short");
  return crypto.subtle.importKey("raw", encoder.encode(env.SESSION_KEY), { name: "HMAC", hash: "SHA-256" }, false,
    ["sign", "verify"]);
}

export async function makeSession(env, acc, g, at, exp, sid = "") {
  const note = sid ? { acc, g, at, exp, sid } : { acc, g, at, exp };
  const body = `${SESSION_PREFIX}.${toBase64Url(encoder.encode(JSON.stringify(note)))}`;
  const signature = await crypto.subtle.sign("HMAC", await sessionKey(env), encoder.encode(body));
  return `${body}.${toBase64Url(new Uint8Array(signature))}`;
}

export async function readSession(env, token, now = Math.floor(Date.now() / 1000)) {
  if (typeof token !== "string" || token.length > 1024) return null;
  const parts = token.split(".");
  if (parts.length !== 3 || parts[0] !== SESSION_PREFIX) return null;
  try {
    const good = await crypto.subtle.verify("HMAC", await sessionKey(env), fromBase64Url(parts[2]),
      encoder.encode(`${parts[0]}.${parts[1]}`));
    if (!good) return null;
    const note = JSON.parse(decoder.decode(fromBase64Url(parts[1])));
    if (typeof note.acc !== "string" || typeof note.g !== "number" || typeof note.exp !== "number" ||
      typeof note.at !== "number" || (note.sid !== undefined && typeof note.sid !== "string")) return null;
    return note.exp > now ? note : null;
  } catch {
    return null;
  }
}
