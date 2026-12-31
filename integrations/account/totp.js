// Two-step sign-in with an authenticator app (optional, user 2026-12-30): standard TOTP (RFC 6238), 6 digits,
// 30 seconds, SHA-1, as every authenticator app reads it. One step either side is allowed for clock drift, and a
// code that already worked can't be used again.

const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";

export function base32(bytes) {
  let bits = 0;
  let value = 0;
  let out = "";
  for (const byte of bytes) {
    value = (value << 8) | byte;
    bits += 8;
    while (bits >= 5) {
      out += ALPHABET[(value >>> (bits - 5)) & 31];
      bits -= 5;
    }
  }
  if (bits > 0) out += ALPHABET[(value << (5 - bits)) & 31];
  return out;
}

export function fromBase32(text) {
  let bits = 0;
  let value = 0;
  const out = [];
  for (const char of String(text).replace(/=+$/, "").toUpperCase()) {
    const index = ALPHABET.indexOf(char);
    if (index < 0) throw new Error("not base32");
    value = (value << 5) | index;
    bits += 5;
    if (bits >= 8) {
      out.push((value >>> (bits - 8)) & 255);
      bits -= 8;
    }
  }
  return new Uint8Array(out);
}

export function newSecret() {
  return base32(crypto.getRandomValues(new Uint8Array(20)));
}

export async function codeAt(secret, step) {
  const key = await crypto.subtle.importKey("raw", fromBase32(secret), { name: "HMAC", hash: "SHA-1" }, false,
    ["sign"]);
  const counter = new Uint8Array(8);
  let rest = step;
  for (let index = 7; index >= 0; index -= 1) {
    counter[index] = rest % 256;
    rest = Math.floor(rest / 256);
  }
  const mac = new Uint8Array(await crypto.subtle.sign("HMAC", key, counter));
  const offset = mac[19] & 15;
  const number = ((mac[offset] & 127) << 24) | (mac[offset + 1] << 16) | (mac[offset + 2] << 8) | mac[offset + 3];
  return String(number % 1000000).padStart(6, "0");
}

// The step the code matched (to remember, so it can't be used twice), or null.
export async function checkCode(secret, code, lastStep = -1, now = Date.now()) {
  if (!/^\d{6}$/.test(String(code || ""))) return null;
  const step = Math.floor(now / 30000);
  for (const tried of [step - 1, step, step + 1]) {
    if (tried <= lastStep) continue;
    if ((await codeAt(secret, tried)) === code) return tried;
  }
  return null;
}

export function otpauthUri(secret, label) {
  const name = encodeURIComponent(`SprigCast:${label || "account"}`);
  return `otpauth://totp/${name}?secret=${secret}&issuer=SprigCast&algorithm=SHA1&digits=6&period=30`;
}

// Recovery codes: 10 of them, each 16 letters/digits (about 80 bits), shown once, kept only as HMACs.
const CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";

export function newRecoveryCodes(count = 10) {
  const codes = [];
  for (let made = 0; made < count; made += 1) {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    let code = "";
    for (const byte of bytes) code += CODE_LETTERS[byte & 31];
    codes.push(`${code.slice(0, 4)}-${code.slice(4, 8)}-${code.slice(8, 12)}-${code.slice(12)}`);
  }
  return codes;
}

export function cleanRecoveryCode(text) {
  const plain = String(text || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (plain.length !== 16) return "";
  return `${plain.slice(0, 4)}-${plain.slice(4, 8)}-${plain.slice(8, 12)}-${plain.slice(12)}`;
}
