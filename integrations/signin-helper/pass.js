// SlothBloom membership pass: a short signed note that says "this Discord account has these paid extras until
// this time". The sign-in helper makes one after it checks the member's roles in the SprigCast Discord; the
// Workers that run the paid extras (SlothBloom AI, Harvest) only check the signature, so they never need to
// ask Discord themselves. Every Worker that checks passes gets the same PASS_SECRET.
//
// Shape: "sbp1.<payload>.<signature>", both base64url. Payload = {"sub": Discord user id, "f": [features],
// "exp": unix seconds}. Nothing else goes in it: no name, no email.

const PREFIX = "sbp1";
const encoder = new TextEncoder();

function toBase64Url(bytes) {
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function fromBase64Url(text) {
  const plain = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(plain, (char) => char.charCodeAt(0));
}

async function key(secret) {
  return crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false,
    ["sign", "verify"]);
}

export async function makePass(secret, sub, features, exp) {
  const payload = toBase64Url(encoder.encode(JSON.stringify({ sub, f: features, exp })));
  const body = `${PREFIX}.${payload}`;
  const signature = await crypto.subtle.sign("HMAC", await key(secret), encoder.encode(body));
  return `${body}.${toBase64Url(new Uint8Array(signature))}`;
}

// The pass's {sub, f, exp} when it is ours, unchanged and not run out yet; otherwise null.
export async function readPass(secret, pass, now = Math.floor(Date.now() / 1000)) {
  if (!secret || typeof pass !== "string" || pass.length > 2048) return null;
  const parts = pass.split(".");
  if (parts.length !== 3 || parts[0] !== PREFIX) return null;
  try {
    const good = await crypto.subtle.verify("HMAC", await key(secret), fromBase64Url(parts[2]),
      encoder.encode(`${parts[0]}.${parts[1]}`));
    if (!good) return null;
    const note = JSON.parse(new TextDecoder().decode(fromBase64Url(parts[1])));
    if (typeof note.exp !== "number" || note.exp <= now || !Array.isArray(note.f)) return null;
    return note;
  } catch {
    return null;
  }
}

// Viewer pass (the companion app's viewer side, user 2026-12-25/26): "this phone signed in as this Twitch, YouTube or
// Kick viewer, until this time". The sign-in helper makes one after it checks the viewer's own sign-in with that
// place; the extension helper only checks the signature. Its own prefix and its own secret (VIEWER_PASS_SECRET), so
// a membership pass is never a viewer pass and the other way round.
//
// Shape: "sbv1.<payload>.<signature>". Payload = {"sub": "twitch:123" | "youtube:UC..." | "kick:678", "n": the
// name the place shows (at most 40), "exp": unix seconds}. Nothing else: no email, no token.

const VIEWER_PREFIX = "sbv1";
export const VIEWER_SUB = /^(twitch:\d{1,20}|youtube:UC[A-Za-z0-9_-]{22}|kick:\d{1,20})$/;

export async function makeViewerPass(secret, sub, name, exp) {
  const payload = toBase64Url(encoder.encode(JSON.stringify({ sub, n: String(name || "").slice(0, 40), exp })));
  const body = `${VIEWER_PREFIX}.${payload}`;
  const signature = await crypto.subtle.sign("HMAC", await key(secret), encoder.encode(body));
  return `${body}.${toBase64Url(new Uint8Array(signature))}`;
}

// The pass's {sub, n, exp} when it is ours, unchanged and not run out yet; otherwise null.
export async function readViewerPass(secret, pass, now = Math.floor(Date.now() / 1000)) {
  if (!secret || typeof pass !== "string" || pass.length > 1024) return null;
  const parts = pass.split(".");
  if (parts.length !== 3 || parts[0] !== VIEWER_PREFIX) return null;
  try {
    const good = await crypto.subtle.verify("HMAC", await key(secret), fromBase64Url(parts[2]),
      encoder.encode(`${parts[0]}.${parts[1]}`));
    if (!good) return null;
    const note = JSON.parse(new TextDecoder().decode(fromBase64Url(parts[1])));
    if (typeof note.exp !== "number" || note.exp <= now || !VIEWER_SUB.test(String(note.sub))) return null;
    return { sub: note.sub, n: String(note.n || "").slice(0, 40), exp: note.exp };
  } catch {
    return null;
  }
}
