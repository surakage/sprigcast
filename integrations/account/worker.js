// SprigCast accounts (optional, user 2026-12-30): account.slothbloom.com. SprigCast works the same without one.
// An account gives a streamer a profile (name + picture), several linked sign-ins (Twitch, YouTube, Kick, TikTok,
// Discord), a safety net of settings backups (last 3), optional two-step sign-in with an authenticator app, and
// recovery codes for when a sign-in is lost.
//
// How a sign-in works: the app signs in with a place as it already does, the sign-in helper (signin.slothbloom.com)
// checks who that is and hands back a 10-minute identity note (../signin-helper/pass.js), and the app posts the note
// here. This Worker never sees a platform token. Everything personal is sealed with the account's own key (seal.js),
// pictures are checked again here (picture.js), and nothing is logged: no bodies, names or ids.
//
// Free plan rules (Cypress, 2026-12-30): one D1 database, no R2, no polling; the app backs up after a change, at
// most every 10 minutes and never while live; per-account storage cap; "last seen" written at most once a day;
// rate limits are bindings (no D1 writes).

import { cleanName, cleanPicture, readIdentityPass } from "../signin-helper/pass.js";
import { checkPicture, MAX_PICTURE } from "./picture.js";
import {
  lookupOf, makeSession, newAccountKey, open, openAccountKey, openJson, readSession, recoveryHash, seal, sealJson,
  toBase64Url,
} from "./seal.js";
import { checkCode, cleanRecoveryCode, newRecoveryCodes, newSecret, otpauthUri } from "./totp.js";

export const MAX_BACKUP = 1024 * 1024;
export const MAX_STORED = 2 * 1024 * 1024; // backups + picture, per account
export const KEEP_BACKUPS = 3;
export const BACKUP_GAP_MS = 10 * 60 * 1000;
export const MAX_LINKS = 10;
const SESSION_LIFE = 30 * 24 * 60 * 60;
const RENEW_BEFORE = 7 * 24 * 60 * 60;
const SHOWN_LIFE = 30 * 24 * 60 * 60;
const DAY = 24 * 60 * 60;
const PICTURE_TYPES = ["", "image/png", "image/jpeg", "image/webp"];

const now = () => Math.floor(Date.now() / 1000);

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff" },
  });
}

const fail = (error, status, extra = {}) => json({ error, ...extra }, status);

// The body, read with a cap so a huge upload is refused before it is all read.
async function readCapped(request, cap) {
  const said = Number(request.headers.get("content-length") || "0");
  if (said > cap) return null;
  if (!request.body) return new Uint8Array();
  const reader = request.body.getReader();
  const parts = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.length;
    if (total > cap) {
      reader.cancel().catch(() => {});
      return null;
    }
    parts.push(value);
  }
  const out = new Uint8Array(total);
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

async function readFields(request) {
  const bytes = await readCapped(request, 16 * 1024);
  if (!bytes) return null;
  try {
    const value = JSON.parse(new TextDecoder().decode(bytes) || "{}");
    return value && typeof value === "object" && !Array.isArray(value) ? value : null;
  } catch {
    return null;
  }
}

async function limited(binding, key) {
  if (!binding) return false;
  return !(await binding.limit({ key })).success;
}

// ---- the account as loaded for a request ----

async function loadAccount(env, id) {
  const row = await env.DB.prepare("SELECT * FROM accounts WHERE id = ?").bind(id).first();
  if (!row) return null;
  const key = await openAccountKey(env, id, row.wrapped);
  const profile = await openJson(key, id, "profile", row.profile);
  const totp = row.totp ? await openJson(key, id, "totp", row.totp) : null;
  return { id, row, key, profile, totp };
}

async function linksOf(env, account) {
  const { results } = await env.DB.prepare(
    "SELECT lookup, who, shown, linked, refreshed FROM links WHERE account = ? ORDER BY linked").bind(account.id).all();
  const out = [];
  for (const row of results || []) {
    const who = await openJson(account.key, account.id, `who:${row.lookup}`, row.who);
    const fresh = row.shown && row.refreshed > now() - SHOWN_LIFE;
    const shown = fresh ? await openJson(account.key, account.id, `shown:${row.lookup}`, row.shown) : { name: "", pic: "" };
    out.push({ id: row.lookup.slice(0, 16), lookup: row.lookup, sub: who.sub, place: who.sub.split(":")[0],
      name: shown.name, pic: shown.pic, linked: row.linked });
  }
  return out;
}

async function storedBytes(env, accountId) {
  const backups = await env.DB.prepare("SELECT COALESCE(SUM(size), 0) AS total FROM backups WHERE account = ?")
    .bind(accountId).first();
  const picture = await env.DB.prepare("SELECT size FROM pictures WHERE account = ?").bind(accountId).first();
  return Number(backups.total || 0) + Number((picture && picture.size) || 0);
}

async function view(env, account, links) {
  const picture = await env.DB.prepare("SELECT ver FROM pictures WHERE account = ?").bind(account.id).first();
  const { results } = await env.DB.prepare(
    "SELECT made, size, label FROM backups WHERE account = ? ORDER BY made DESC").bind(account.id).all();
  const backups = [];
  for (const row of results || []) {
    const label = await openJson(account.key, account.id, `label:${row.made}`, row.label);
    backups.push({ id: String(row.made), made: row.made, size: row.size, label: label.label,
      blooms: label.blooms || 0, plugins: label.plugins || 0 });
  }
  const codes = await env.DB.prepare("SELECT COUNT(*) AS left FROM recovery WHERE account = ?").bind(account.id).first();
  let pic = { kind: "none" };
  const chosen = account.profile.pic;
  if (chosen === "upload" && picture) pic = { kind: "upload", ver: picture.ver };
  else if (chosen && chosen !== "none" && chosen !== "upload") {
    const from = links.find((link) => link.id === chosen);
    if (from && from.pic) pic = { kind: "link", from: from.id, url: from.pic };
  }
  return {
    id: account.id,
    created: account.row.created,
    name: account.profile.name,
    picture: pic,
    has_upload: !!picture,
    links: links.map(({ id, place, name, pic: linkPic, linked }) => ({ id, place, name, picture: linkPic, linked })),
    backups,
    stored: await storedBytes(env, account.id),
    stored_max: MAX_STORED,
    two_step: !!(account.totp && account.totp.on),
    recovery_codes_left: Number(codes.left || 0),
  };
}

async function saveProfile(env, account) {
  const sealed = await sealJson(account.key, account.id, "profile", account.profile);
  await env.DB.prepare("UPDATE accounts SET profile = ? WHERE id = ?").bind(sealed, account.id).run();
}

async function saveTotp(env, account, totp, raiseGen = false) {
  const sealed = totp ? await sealJson(account.key, account.id, "totp", totp) : null;
  await env.DB.prepare(`UPDATE accounts SET totp = ?${raiseGen ? ", gen = gen + 1" : ""} WHERE id = ?`)
    .bind(sealed, account.id).run();
  account.totp = totp;
  if (raiseGen) account.row.gen += 1;
}

// A link's sealed rows for one identity note.
async function linkRow(account, lookup, identity) {
  return {
    who: await sealJson(account.key, account.id, `who:${lookup}`, { sub: identity.sub }),
    shown: await sealJson(account.key, account.id, `shown:${lookup}`, { name: identity.n, pic: identity.pic }),
  };
}

// Refresh the name and picture shown for a sign-in. Writes only when they changed or a day has passed.
async function refreshLink(env, account, existing, lookup, identity) {
  const links = await linksOf(env, account);
  const link = links.find((one) => one.lookup === lookup);
  const same = link && link.name === identity.n && link.pic === identity.pic;
  if (same && existing.refreshed > now() - DAY) return;
  const sealed = await linkRow(account, lookup, identity);
  await env.DB.prepare("UPDATE links SET shown = ?, refreshed = ? WHERE lookup = ?")
    .bind(sealed.shown, now(), lookup).run();
}

async function sessionFor(env, account) {
  const exp = now() + SESSION_LIFE;
  return { session: await makeSession(env, account.id, account.row.gen, exp), session_expires_in: SESSION_LIFE };
}

// Two-step check for sign-in and for the careful actions. A recovery code works in place of an app code.
// true when it passed (or two-step is off); otherwise the reply to send.
async function secondStep(env, account, fields, { required = false } = {}) {
  const on = !!(account.totp && account.totp.on);
  if (!on && !required) return true;
  if (await limited(env.CODE_LIMITER, `acc:${account.id}`)) return fail("slow_down", 429);
  const code = String(fields.code || "").trim();
  if (!code) return fail("code_needed", 401);
  if (on && /^\d{6}$/.test(code)) {
    const step = await checkCode(account.totp.secret, code, account.totp.last ?? -1);
    if (step === null) return fail("wrong_code", 401);
    await saveTotp(env, account, { ...account.totp, last: step });
    return true;
  }
  const recovery = cleanRecoveryCode(code);
  if (recovery && (await spendRecovery(env, account.id, recovery))) return true;
  return fail("wrong_code", 401);
}

async function spendRecovery(env, accountId, code) {
  const hash = await recoveryHash(env, code);
  const done = await env.DB.prepare("DELETE FROM recovery WHERE hash = ? AND account = ?").bind(hash, accountId).run();
  return !!(done.meta && done.meta.changes);
}

async function newCodes(env, account) {
  const codes = newRecoveryCodes();
  const statements = [env.DB.prepare("DELETE FROM recovery WHERE account = ?").bind(account.id)];
  for (const code of codes) {
    statements.push(env.DB.prepare("INSERT INTO recovery (hash, account) VALUES (?, ?)")
      .bind(await recoveryHash(env, code), account.id));
  }
  await env.DB.batch(statements);
  return codes;
}

function randomId() {
  return toBase64Url(crypto.getRandomValues(new Uint8Array(16)));
}

// ---- routes ----

// POST /v1/session {identity, code?, create?}: sign in, or (create: true, after the app showed the 13+ line) make
// the account. A sign-in that isn't linked yet answers "no_account" so the app can show the create step.
async function signIn(env, fields) {
  const identity = await readIdentityPass(env.ACCOUNT_PASS_SECRET, fields.identity);
  if (!identity) return fail("signed_out", 401);
  const lookup = await lookupOf(env, identity.sub);
  const existing = await env.DB.prepare("SELECT account, refreshed FROM links WHERE lookup = ?").bind(lookup).first();
  if (existing) {
    const account = await loadAccount(env, existing.account);
    if (!account) return fail("busy", 503);
    const passed = await secondStep(env, account, fields);
    if (passed !== true) return passed;
    await refreshLink(env, account, existing, lookup, identity);
    const links = await linksOf(env, account);
    return json({ ...(await sessionFor(env, account)), account: await view(env, account, links) });
  }
  if (fields.create !== true) return fail("no_account", 404);
  const id = randomId();
  const { key, wrapped } = await newAccountKey(env, id);
  const account = { id, key, row: { created: now(), gen: 0 }, profile: { name: identity.n || "Streamer", pic: "none" },
    totp: null };
  if (identity.pic) account.profile.pic = lookup.slice(0, 16);
  const sealed = await linkRow(account, lookup, identity);
  await env.DB.batch([
    env.DB.prepare("INSERT INTO accounts (id, created, wrapped, profile, gen, seen_day) VALUES (?, ?, ?, ?, 0, ?)")
      .bind(id, account.row.created, wrapped, await sealJson(key, id, "profile", account.profile),
        Math.floor(now() / DAY)),
    env.DB.prepare("INSERT INTO links (lookup, account, who, shown, linked, refreshed) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(lookup, id, sealed.who, sealed.shown, now(), now()),
  ]);
  const links = await linksOf(env, account);
  return json({ ...(await sessionFor(env, account)), account: await view(env, account, links), created: true }, 201);
}

// POST /v1/recover {identity, code}: lost every sign-in (or the authenticator)? A recovery code plus any new sign-in
// gets back in; that sign-in is linked to the account and the code is spent. Two-step stays as it was.
async function recover(env, fields, ip) {
  if (await limited(env.CODE_LIMITER, `ip:${ip}`)) return fail("slow_down", 429);
  const identity = await readIdentityPass(env.ACCOUNT_PASS_SECRET, fields.identity);
  if (!identity) return fail("signed_out", 401);
  const code = cleanRecoveryCode(fields.code);
  if (!code) return fail("wrong_code", 401);
  const hash = await recoveryHash(env, code);
  const found = await env.DB.prepare("SELECT account FROM recovery WHERE hash = ?").bind(hash).first();
  if (!found) return fail("wrong_code", 401);
  const lookup = await lookupOf(env, identity.sub);
  const taken = await env.DB.prepare("SELECT account FROM links WHERE lookup = ?").bind(lookup).first();
  if (taken && taken.account !== found.account) return fail("linked_elsewhere", 409);
  const account = await loadAccount(env, found.account);
  if (!account) return fail("wrong_code", 401);
  if (!(await spendRecovery(env, account.id, code))) return fail("wrong_code", 401);
  if (!taken) {
    const sealed = await linkRow(account, lookup, identity);
    await env.DB.prepare("INSERT INTO links (lookup, account, who, shown, linked, refreshed) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(lookup, account.id, sealed.who, sealed.shown, now(), now()).run();
  }
  const links = await linksOf(env, account);
  return json({ ...(await sessionFor(env, account)), account: await view(env, account, links) });
}

async function signedIn(env, request) {
  const header = request.headers.get("authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7) : "";
  const note = await readSession(env, token);
  if (!note) return null;
  const account = await loadAccount(env, note.acc);
  if (!account || account.row.gen !== note.g) return null;
  const today = Math.floor(now() / DAY);
  if (account.row.seen_day !== today) {
    await env.DB.prepare("UPDATE accounts SET seen_day = ? WHERE id = ?").bind(today, account.id).run();
  }
  account.session = note;
  return account;
}

async function me(env, account) {
  const out = await view(env, account, await linksOf(env, account));
  if (account.session.exp - now() < RENEW_BEFORE) Object.assign(out, await sessionFor(env, account));
  return json(out);
}

async function editProfile(env, account, fields) {
  if (fields.name !== undefined) {
    const name = cleanName(fields.name);
    if (!name) return fail("invalid_name", 400);
    account.profile.name = name;
  }
  if (fields.picture !== undefined) {
    const links = await linksOf(env, account);
    const pick = String(fields.picture || "");
    if (pick === "none") account.profile.pic = "none";
    else if (pick === "upload") {
      const has = await env.DB.prepare("SELECT ver FROM pictures WHERE account = ?").bind(account.id).first();
      if (!has) return fail("no_upload", 400);
      account.profile.pic = "upload";
    } else if (links.some((link) => link.id === pick)) account.profile.pic = pick;
    else return fail("invalid_picture", 400);
  }
  await saveProfile(env, account);
  return me(env, account);
}

async function putPicture(env, account, request) {
  const bytes = await readCapped(request, MAX_PICTURE);
  if (!bytes) return fail("too_big", 413, { max: MAX_PICTURE });
  const found = checkPicture(bytes);
  if (found.refused) return fail(found.refused, 400);
  const old = await env.DB.prepare("SELECT size, ver FROM pictures WHERE account = ?").bind(account.id).first();
  const stored = (await storedBytes(env, account.id)) - Number((old && old.size) || 0);
  if (stored + bytes.length > MAX_STORED) return fail("storage_full", 413, { max: MAX_STORED });
  const ver = Number((old && old.ver) || 0) + 1;
  const plain = new Uint8Array(bytes.length + 1);
  plain[0] = PICTURE_TYPES.indexOf(found.type);
  plain.set(bytes, 1);
  const data = await seal(account.key, account.id, "picture", plain);
  account.profile.pic = "upload";
  await env.DB.batch([
    env.DB.prepare("INSERT OR REPLACE INTO pictures (account, ver, size, data) VALUES (?, ?, ?, ?)")
      .bind(account.id, ver, bytes.length, data),
    env.DB.prepare("UPDATE accounts SET profile = ? WHERE id = ?")
      .bind(await sealJson(account.key, account.id, "profile", account.profile), account.id),
  ]);
  return me(env, account);
}

async function getPicture(env, account) {
  const row = await env.DB.prepare("SELECT data FROM pictures WHERE account = ?").bind(account.id).first();
  if (!row) return fail("not_found", 404);
  const plain = await open(account.key, account.id, "picture", row.data);
  return new Response(plain.slice(1), {
    headers: { "content-type": PICTURE_TYPES[plain[0]] || "application/octet-stream", "cache-control": "private, no-store",
      "x-content-type-options": "nosniff", "content-security-policy": "default-src 'none'" },
  });
}

async function removePicture(env, account) {
  if (account.profile.pic === "upload") account.profile.pic = "none";
  await env.DB.batch([
    env.DB.prepare("DELETE FROM pictures WHERE account = ?").bind(account.id),
    env.DB.prepare("UPDATE accounts SET profile = ? WHERE id = ?")
      .bind(await sealJson(account.key, account.id, "profile", account.profile), account.id),
  ]);
  return me(env, account);
}

async function addLink(env, account, fields) {
  const identity = await readIdentityPass(env.ACCOUNT_PASS_SECRET, fields.identity);
  if (!identity) return fail("signed_out", 401);
  const lookup = await lookupOf(env, identity.sub);
  const taken = await env.DB.prepare("SELECT account, refreshed FROM links WHERE lookup = ?").bind(lookup).first();
  if (taken && taken.account !== account.id) return fail("linked_elsewhere", 409);
  if (taken) {
    await refreshLink(env, account, taken, lookup, identity);
    return me(env, account);
  }
  const count = await env.DB.prepare("SELECT COUNT(*) AS n FROM links WHERE account = ?").bind(account.id).first();
  if (Number(count.n) >= MAX_LINKS) return fail("too_many_links", 400);
  const sealed = await linkRow(account, lookup, identity);
  await env.DB.prepare("INSERT INTO links (lookup, account, who, shown, linked, refreshed) VALUES (?, ?, ?, ?, ?, ?)")
    .bind(lookup, account.id, sealed.who, sealed.shown, now(), now()).run();
  return me(env, account);
}

async function removeLink(env, account, id, fields) {
  const links = await linksOf(env, account);
  const link = links.find((one) => one.id === id);
  if (!link) return fail("not_found", 404);
  if (links.length < 2) return fail("last_link", 400);
  const passed = await secondStep(env, account, fields);
  if (passed !== true) return passed;
  if (account.profile.pic === id) {
    account.profile.pic = "none";
    await saveProfile(env, account);
  }
  await env.DB.prepare("DELETE FROM links WHERE lookup = ? AND account = ?").bind(link.lookup, account.id).run();
  return me(env, account);
}

async function putBackup(env, account, request) {
  const bytes = await readCapped(request, MAX_BACKUP);
  if (!bytes) return fail("too_big", 413, { max: MAX_BACKUP });
  if (bytes.length < 2 || bytes[0] !== 0x1f || bytes[1] !== 0x8b) return fail("not_gzip", 400);
  const last = await env.DB.prepare("SELECT MAX(made) AS made FROM backups WHERE account = ?").bind(account.id).first();
  const made = Date.now();
  if (last && last.made && made - last.made < BACKUP_GAP_MS) return fail("too_soon", 429);
  const label = cleanName(request.headers.get("x-backup-label") || "") || "SprigCast";
  const count = (name) => Math.max(0, Math.min(99999, Number.parseInt(request.headers.get(name) || "0", 10) || 0));
  const blooms = count("x-backup-blooms");
  const plugins = count("x-backup-plugins");
  const { results } = await env.DB.prepare("SELECT made, size FROM backups WHERE account = ? ORDER BY made DESC")
    .bind(account.id).all();
  const picture = await env.DB.prepare("SELECT size FROM pictures WHERE account = ?").bind(account.id).first();
  // keep the newest ones that fit beside the new backup: at most 3 in all, inside the account's storage cap
  let room = MAX_STORED - Number((picture && picture.size) || 0) - bytes.length;
  if (room < 0) return fail("storage_full", 413, { max: MAX_STORED });
  const drop = [];
  let kept = 1;
  for (const row of results || []) {
    if (kept < KEEP_BACKUPS && row.size <= room) {
      kept += 1;
      room -= row.size;
    } else drop.push(row.made);
  }
  const statements = [
    env.DB.prepare("INSERT INTO backups (account, made, size, label, data) VALUES (?, ?, ?, ?, ?)").bind(
      account.id, made, bytes.length, await sealJson(account.key, account.id, `label:${made}`, { label, blooms, plugins }),
      await seal(account.key, account.id, `backup:${made}`, bytes)),
  ];
  for (const old of drop) {
    statements.push(env.DB.prepare("DELETE FROM backups WHERE account = ? AND made = ?").bind(account.id, old));
  }
  await env.DB.batch(statements);
  return json({ id: String(made), made, size: bytes.length, label, blooms, plugins }, 201);
}

async function getBackup(env, account, made) {
  const row = await env.DB.prepare("SELECT data FROM backups WHERE account = ? AND made = ?")
    .bind(account.id, Number(made)).first();
  if (!row) return fail("not_found", 404);
  const bytes = await open(account.key, account.id, `backup:${made}`, row.data);
  return new Response(bytes, { headers: { "content-type": "application/gzip", "cache-control": "private, no-store" } });
}

async function removeBackup(env, account, made) {
  await env.DB.prepare("DELETE FROM backups WHERE account = ? AND made = ?").bind(account.id, Number(made)).run();
  return me(env, account);
}

// POST /v1/me/two-step/setup: a new secret to show as a QR code; not on until confirmed with a code from the app.
async function twoStepSetup(env, account) {
  if (account.totp && account.totp.on) return fail("already_on", 400);
  const secret = newSecret();
  await saveTotp(env, account, { secret, last: -1, on: false });
  return json({ secret, otpauth: otpauthUri(secret, account.profile.name) });
}

// POST /v1/me/two-step/confirm {code}: turns it on, ends other sessions and hands back 10 fresh recovery codes.
async function twoStepConfirm(env, account, fields) {
  if (!account.totp || account.totp.on) return fail("no_setup", 400);
  if (await limited(env.CODE_LIMITER, `acc:${account.id}`)) return fail("slow_down", 429);
  const step = await checkCode(account.totp.secret, String(fields.code || "").trim(), -1);
  if (step === null) return fail("wrong_code", 401);
  await saveTotp(env, account, { ...account.totp, last: step, on: true }, true);
  const codes = await newCodes(env, account);
  return json({ two_step: true, recovery_codes: codes, ...(await sessionFor(env, account)) });
}

async function twoStepOff(env, account, fields) {
  if (!account.totp || !account.totp.on) return fail("not_on", 400);
  const passed = await secondStep(env, account, fields);
  if (passed !== true) return passed;
  await saveTotp(env, account, null, true);
  return json({ two_step: false, ...(await sessionFor(env, account)) });
}

// POST /v1/me/recovery-codes {code?}: 10 new codes (the old ones stop working). Needs a code when two-step is on.
async function recoveryCodes(env, account, fields) {
  const passed = await secondStep(env, account, fields);
  if (passed !== true) return passed;
  return json({ recovery_codes: await newCodes(env, account) });
}

async function signOutEverywhere(env, account) {
  await env.DB.prepare("UPDATE accounts SET gen = gen + 1 WHERE id = ?").bind(account.id).run();
  return json({ ok: true });
}

function base64Of(bytes) {
  let text = "";
  for (let at = 0; at < bytes.length; at += 8192) text += String.fromCharCode(...bytes.subarray(at, at + 8192));
  return btoa(text);
}

// GET /v1/me/export: everything in the account, opened, as one JSON file (backups as base64 gzip).
async function exportData(env, account) {
  const links = await linksOf(env, account);
  const out = await view(env, account, links);
  out.links = links.map(({ place, sub, name, pic, linked }) => ({ place, id: sub.split(":").slice(1).join(":"), name,
    picture: pic, linked }));
  const row = await env.DB.prepare("SELECT data FROM pictures WHERE account = ?").bind(account.id).first();
  if (row) {
    const plain = await open(account.key, account.id, "picture", row.data);
    out.uploaded_picture = { type: PICTURE_TYPES[plain[0]], base64: base64Of(plain.subarray(1)) };
  }
  for (const backup of out.backups) {
    const data = await env.DB.prepare("SELECT data FROM backups WHERE account = ? AND made = ?")
      .bind(account.id, backup.made).first();
    if (!data) continue;
    backup.gzip_base64 = base64Of(await open(account.key, account.id, `backup:${backup.made}`, data.data));
  }
  out.exported = new Date().toISOString();
  return new Response(JSON.stringify(out, null, 2), {
    headers: { "content-type": "application/json", "cache-control": "no-store",
      "content-disposition": 'attachment; filename="sprigcast-account.json"' },
  });
}

// DELETE /v1/me {code?}: everything goes at once, the wrapped key with it.
async function deleteAccount(env, account, fields) {
  const passed = await secondStep(env, account, fields);
  if (passed !== true) return passed;
  await env.DB.batch(["backups", "pictures", "links", "recovery"].map((table) =>
    env.DB.prepare(`DELETE FROM ${table} WHERE account = ?`).bind(account.id))
    .concat([env.DB.prepare("DELETE FROM accounts WHERE id = ?").bind(account.id)]));
  return json({ deleted: true });
}

// Daily: wipe the shown name and picture of sign-ins not refreshed in 30 days (YouTube policy III.E.4).
export async function wipeStaleShown(env, at = now()) {
  await env.DB.prepare("UPDATE links SET shown = NULL WHERE shown IS NOT NULL AND refreshed < ?")
    .bind(at - SHOWN_LIFE).run();
}

function ready(env) {
  return !!(env.DB && env.ACCOUNT_PASS_SECRET && env.SESSION_KEY && env.DATA_KEY && env.LOOKUP_KEY);
}

async function route(request, env) {
  const url = new URL(request.url);
  const path = url.pathname;
  const method = request.method;
  if (path === "/v1/health") return json({ ok: true });
  if (!ready(env)) return fail("not_set_up", 503);
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  if (await limited(env.LIMITER, ip)) return fail("slow_down", 429);

  const bodyless = method === "GET" || (method === "PUT" && (path === "/v1/me/picture" || path === "/v1/me/backups"));
  const fields = bodyless ? {} : await readFields(request);
  if (!fields) return fail("invalid_request", 400);

  if (path === "/v1/session" && method === "POST") return signIn(env, fields);
  if (path === "/v1/recover" && method === "POST") return recover(env, fields, ip);
  if (!path.startsWith("/v1/me")) return fail("not_found", 404);

  const account = await signedIn(env, request);
  if (!account) return fail("signed_out", 401);
  if (path === "/v1/me") {
    if (method === "GET") return me(env, account);
    if (method === "PATCH") return editProfile(env, account, fields);
    if (method === "DELETE") return deleteAccount(env, account, fields);
  }
  if (path === "/v1/me/picture") {
    if (method === "GET") return getPicture(env, account);
    if (method === "PUT") return putPicture(env, account, request);
    if (method === "DELETE") return removePicture(env, account);
  }
  if (path === "/v1/me/links" && method === "POST") return addLink(env, account, fields);
  const linkMatch = path.match(/^\/v1\/me\/links\/([A-Za-z0-9_-]{16})$/);
  if (linkMatch && method === "DELETE") return removeLink(env, account, linkMatch[1], fields);
  if (path === "/v1/me/backups" && method === "PUT") return putBackup(env, account, request);
  const backupMatch = path.match(/^\/v1\/me\/backups\/(\d{10,16})$/);
  if (backupMatch && method === "GET") return getBackup(env, account, backupMatch[1]);
  if (backupMatch && method === "DELETE") return removeBackup(env, account, backupMatch[1]);
  if (path === "/v1/me/two-step/setup" && method === "POST") return twoStepSetup(env, account);
  if (path === "/v1/me/two-step/confirm" && method === "POST") return twoStepConfirm(env, account, fields);
  if (path === "/v1/me/two-step/off" && method === "POST") return twoStepOff(env, account, fields);
  if (path === "/v1/me/recovery-codes" && method === "POST") return recoveryCodes(env, account, fields);
  if (path === "/v1/me/sign-out-everywhere" && method === "POST") return signOutEverywhere(env, account);
  if (path === "/v1/me/export" && method === "GET") return exportData(env, account);
  return fail("not_found", 404);
}

export default {
  async fetch(request, env) {
    try {
      return await route(request, env);
    } catch {
      // never echo the error: it could hold data
      return fail("busy", 500);
    }
  },
  async scheduled(_event, env) {
    if (env.DB) await wipeStaleShown(env);
  },
};
