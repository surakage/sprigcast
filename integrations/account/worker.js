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
// most every 10 minutes and never while live; three fixed backup slots per account (so racing uploads can't grow
// it) and a guard on the database's own size; "last seen" written at most once a day; rate limits are bindings.
//
// Security review (2026-12-30): careful actions (link, unlink, new recovery codes, two-step changes, delete) need a
// two-step code when two-step is on, or a sign-in in the last 15 minutes when it's off, so a stolen session can't be
// turned into lasting control; sessions end 90 days after the real sign-in however often they're renewed; ten wrong
// codes lock two-step for an hour; a code works once even when two requests race.

import { cleanName, cleanPicture, readIdentityPass } from "../signin-helper/pass.js";
import { checkPicture, MAX_PICTURE } from "./picture.js";
import {
  lookupOf, makeSession, newAccountKey, open, openAccountKey, openJson, readSession, recoveryHash, seal, sealJson,
  toBase64Url,
} from "./seal.js";
import { checkCode, cleanRecoveryCode, newRecoveryCodes, newSecret, otpauthUri } from "./totp.js";

export const MAX_BACKUP = 256 * 1024; // gzip settings are tens of KB; this keeps the free 500 MB database roomy
export const KEEP_BACKUPS = 3;
export const MAX_STORED = KEEP_BACKUPS * MAX_BACKUP + 64 * 1024 + MAX_PICTURE; // per account, by construction
export const DB_FULL = 400 * 1024 * 1024; // refuse new data past this, well before D1's 500 MB per database
export const RECENT_SIGN_IN = 15 * 60;
export const SESSION_MAX_AGE = 90 * 24 * 60 * 60;
export const MAX_FAILS = 10;
export const LOCK_FOR = 60 * 60;
export const UNUSED_DAYS = 730; // accounts unused for 2 years are deleted
export const BACKUP_GAP_MS = 10 * 60 * 1000;
export const MAX_LINKS = 10;
export const MAX_PHONE_BACKUP = 64 * 1024; // the phone's own setup: places, Go Live cards, titles, effects, look
export const PHONE_CODE_LIFE = 5 * 60; // Sign In a Phone: a code works once, for 5 minutes
export const DELETE_WAIT = 24 * 60 * 60; // a delete from a device without a recent sign-in runs a day later
export const MAX_DEVICES = 20; // signed-in devices per account; the longest unused one is signed out past this
export const CHAT_GAP = 30; // the PC sends its chat names at most every 30 s (a change of live always goes)
export const DEVICE_KINDS = ["android", "iphone", "ipad", "windows", "mac", "linux"];
const CODE_LETTERS = "23456789ABCDEFGHJKMNPQRSTVWXYZ"; // no 0/O, 1/I/L or U, so a typed code is hard to get wrong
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
  return { id, row, key, profile, totp, step: Number(row.totp_step ?? -1) };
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
  const phone = await env.DB.prepare("SELECT size FROM phone_backups WHERE account = ?").bind(accountId).first();
  return Number(backups.total || 0) + Number((picture && picture.size) || 0) + Number((phone && phone.size) || 0);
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
  const phoneRow = await env.DB.prepare("SELECT made, size, label FROM phone_backups WHERE account = ?")
    .bind(account.id).first();
  const phone = phoneRow ? { id: String(phoneRow.made), made: phoneRow.made, size: phoneRow.size,
    label: (await openJson(account.key, account.id, `phone:${phoneRow.made}`, phoneRow.label)).label } : null;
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
    phone_backup: phone,
    devices: await devicesOf(env, account),
    chat: await chatOf(env, account),
    deleting_at: Number(account.row.delete_at || 0),
    // when this session's real sign-in was (renewals keep it): careful actions need it under 15 minutes old
    signed_in_at: account.session ? account.session.at : now(),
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

// at = when the person really signed in. A renewal keeps it, and no session outlives at + 90 days.
// sid = the device's row (the device list); the same one is kept when a session is renewed.
async function sessionFor(env, account, at = now(), sid = account.sid || "", exp = 0) {
  exp = exp || Math.min(now() + SESSION_LIFE, at + SESSION_MAX_AGE);
  return { session: await makeSession(env, account.id, account.row.gen, at, exp, sid),
    session_expires_in: exp - now() };
}

// ---- devices ----

function cleanKind(value) {
  const kind = String(value || "").toLowerCase();
  return DEVICE_KINDS.includes(kind) ? kind : "unknown";
}

// A new device row; past MAX_DEVICES the longest unused one is signed out. Sets account.sid.
async function newDevice(env, account, kind) {
  const id = randomId();
  const sealed = await sealJson(account.key, account.id, `device:${id}`, { kind: cleanKind(kind) });
  await env.DB.prepare("INSERT INTO sessions (id, account, kind, made, seen_day, ended) VALUES (?, ?, ?, ?, ?, 0)")
    .bind(id, account.id, sealed, now(), Math.floor(now() / DAY)).run();
  const { results } = await env.DB.prepare(
    "SELECT id FROM sessions WHERE account = ? AND ended = 0 ORDER BY seen_day DESC, made DESC").bind(account.id).all();
  const extra = (results || []).slice(MAX_DEVICES).map((row) => row.id);
  for (const old of extra) await env.DB.prepare("UPDATE sessions SET ended = 1, kind = X'' WHERE id = ?").bind(old).run();
  account.sid = id;
  return id;
}

async function devicesOf(env, account) {
  const { results } = await env.DB.prepare(
    "SELECT id, kind, seen_day FROM sessions WHERE account = ? AND ended = 0 AND made > ? ORDER BY seen_day DESC, made DESC")
    .bind(account.id, now() - SESSION_MAX_AGE).all();
  const out = [];
  for (const row of results || []) {
    const { kind } = await openJson(account.key, account.id, `device:${row.id}`, row.kind);
    out.push({ id: row.id, kind, last_used: row.seen_day * DAY, this: row.id === account.sid });
  }
  return out;
}

// Two-step changes end every other session: their rows go (a plain sign-out, not "signed out elsewhere").
async function dropOtherDevices(env, account) {
  await env.DB.prepare("DELETE FROM sessions WHERE account = ? AND id != ?").bind(account.id, account.sid || "").run();
}

// Is the database close to D1's free size? Every D1 answer says how big the database is now.
async function dbFull(env) {
  const probe = await env.DB.prepare("SELECT 1").run();
  return Number((probe.meta && probe.meta.size_after) || 0) > DB_FULL;
}

// Two-step check for sign-in and for the careful actions. A recovery code works in place of an app code.
// true when it passed (or two-step is off); otherwise the reply to send.
async function secondStep(env, account, fields) {
  const totp = account.totp;
  if (!totp || !totp.on) return true;
  if (totp.locked_until && totp.locked_until > now()) return fail("locked", 429, { until: totp.locked_until });
  if (await limited(env.CODE_LIMITER, `acc:${account.id}`)) return fail("slow_down", 429);
  const code = String(fields.code || "").trim();
  if (!code) return fail("code_needed", 401);
  let passed = false;
  if (/^\d{6}$/.test(code)) {
    const step = await checkCode(totp.secret, code, account.step);
    // the code's step is claimed in one conditional write, so two racing requests can't both use it
    if (step !== null) {
      const claimed = await env.DB.prepare("UPDATE accounts SET totp_step = ? WHERE id = ? AND totp_step < ?")
        .bind(step, account.id, step).run();
      passed = !!(claimed.meta && claimed.meta.changes);
    }
  } else {
    const recovery = cleanRecoveryCode(code);
    passed = !!recovery && (await spendRecovery(env, account.id, recovery));
  }
  if (passed) {
    if (totp.fails) await saveTotp(env, account, { ...totp, fails: 0, locked_until: 0 });
    return true;
  }
  const fails = (totp.fails || 0) + 1;
  await saveTotp(env, account, fails >= MAX_FAILS ? { ...totp, fails: 0, locked_until: now() + LOCK_FOR }
    : { ...totp, fails });
  return fail(fails >= MAX_FAILS ? "locked" : "wrong_code", fails >= MAX_FAILS ? 429 : 401);
}

// Careful actions: a two-step code when two-step is on, otherwise a real sign-in in the last 15 minutes.
async function careful(env, account, fields) {
  if (account.totp && account.totp.on) return secondStep(env, account, fields);
  if (now() - account.session.at > RECENT_SIGN_IN) return fail("sign_in_again", 401);
  return true;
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
async function signIn(env, fields, ip) {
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
    await newDevice(env, account, fields.device);
    const links = await linksOf(env, account);
    return json({ ...(await sessionFor(env, account)), account: await view(env, account, links) });
  }
  if (fields.create !== true) return fail("no_account", 404);
  if (await limited(env.NEW_LIMITER, ip)) return fail("slow_down", 429);
  if (await dbFull(env)) return fail("storage_full", 503);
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
  await newDevice(env, account, fields.device);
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
  // spent first, so a code can't be tested without using it up
  if (!(await spendRecovery(env, found.account, code))) return fail("wrong_code", 401);
  const account = await loadAccount(env, found.account);
  if (!account) return fail("wrong_code", 401);
  const lookup = await lookupOf(env, identity.sub);
  const taken = await env.DB.prepare("SELECT account FROM links WHERE lookup = ?").bind(lookup).first();
  if (taken && taken.account !== account.id) return fail("linked_elsewhere", 409);
  if (!taken) {
    const sealed = await linkRow(account, lookup, identity);
    await env.DB.prepare("INSERT INTO links (lookup, account, who, shown, linked, refreshed) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(lookup, account.id, sealed.who, sealed.shown, now(), now()).run();
  }
  await newDevice(env, account, fields.device);
  const links = await linksOf(env, account);
  return json({ ...(await sessionFor(env, account)), account: await view(env, account, links) });
}

// The signed-in account, or {out: <error word>}: "signed_out", or "signed_out_elsewhere" when another device (or
// Sign Out Everywhere) ended this one, so the app clears its own sign-ins and pairing too.
async function signedIn(env, request) {
  const header = request.headers.get("authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7) : "";
  const note = await readSession(env, token);
  if (!note) return { out: "signed_out" };
  const account = await loadAccount(env, note.acc);
  if (!account) return { out: "signed_out" };
  if (account.row.delete_at && account.row.delete_at <= now()) {
    await env.DB.batch(removeStatements(env, account.id));
    return { out: "signed_out" };
  }
  const today = Math.floor(now() / DAY);
  if (note.sid) {
    const device = await env.DB.prepare("SELECT ended, seen_day FROM sessions WHERE id = ? AND account = ?")
      .bind(note.sid, account.id).first();
    if (!device) return { out: "signed_out" };
    if (device.ended) return { out: "signed_out_elsewhere" };
    if (device.seen_day !== today) {
      await env.DB.prepare("UPDATE sessions SET seen_day = ? WHERE id = ?").bind(today, note.sid).run();
    }
  }
  if (account.row.gen !== note.g) return { out: "signed_out" };
  if (account.row.seen_day !== today) {
    await env.DB.prepare("UPDATE accounts SET seen_day = ? WHERE id = ?").bind(today, account.id).run();
  }
  account.session = note;
  account.sid = note.sid || "";
  return account;
}

async function me(env, account, request = null) {
  const { at, exp } = account.session;
  let renewed = null;
  if (!account.sid && request) {
    // a session from before the device list: give it a row, same life as before
    await newDevice(env, account, request.headers.get("x-device-kind"));
    renewed = await sessionFor(env, account, at, account.sid, exp);
  }
  const out = await view(env, account, await linksOf(env, account));
  if (exp - now() < RENEW_BEFORE && at + SESSION_MAX_AGE - now() > RENEW_BEFORE) {
    renewed = await sessionFor(env, account, at);
  }
  if (renewed) Object.assign(out, renewed);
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
  if (await dbFull(env)) return fail("storage_full", 503);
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
  const passed = await careful(env, account, fields);
  if (passed !== true) return passed;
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
  const passed = await careful(env, account, fields);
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
  const { results } = await env.DB.prepare("SELECT slot, made FROM backups WHERE account = ? ORDER BY made")
    .bind(account.id).all();
  const rows = results || [];
  const made = Date.now();
  const newest = rows.length ? rows[rows.length - 1].made : 0;
  if (newest && made - newest < BACKUP_GAP_MS) return fail("too_soon", 429);
  if (await dbFull(env)) return fail("storage_full", 503);
  const label = cleanName(request.headers.get("x-backup-label") || "") || "SprigCast";
  const count = (name) => Math.max(0, Math.min(99999, Number.parseInt(request.headers.get(name) || "0", 10) || 0));
  const blooms = count("x-backup-blooms");
  const plugins = count("x-backup-plugins");
  // a free slot, else the oldest backup's: never more than three rows, even when uploads race
  const used = new Set(rows.map((row) => row.slot));
  const free = [0, 1, 2].find((slot) => !used.has(slot));
  const slot = free !== undefined ? free : rows[0].slot;
  await env.DB.prepare("INSERT OR REPLACE INTO backups (account, slot, made, size, label, data) VALUES (?, ?, ?, ?, ?, ?)")
    .bind(account.id, slot, made, bytes.length,
      await sealJson(account.key, account.id, `label:${made}`, { label, blooms, plugins }),
      await seal(account.key, account.id, `backup:${made}`, bytes)).run();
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
async function twoStepSetup(env, account, fields) {
  if (account.totp && account.totp.on) return fail("already_on", 400);
  const passed = await careful(env, account, fields);
  if (passed !== true) return passed;
  const secret = newSecret();
  await saveTotp(env, account, { secret, on: false, fails: 0, locked_until: 0 });
  return json({ secret, otpauth: otpauthUri(secret, account.profile.name) });
}

// POST /v1/me/two-step/confirm {code}: turns it on, ends other sessions and hands back 10 fresh recovery codes.
async function twoStepConfirm(env, account, fields) {
  if (!account.totp || account.totp.on) return fail("no_setup", 400);
  if (await limited(env.CODE_LIMITER, `acc:${account.id}`)) return fail("slow_down", 429);
  const step = await checkCode(account.totp.secret, String(fields.code || "").trim(), -1);
  if (step === null) return fail("wrong_code", 401);
  await env.DB.prepare("UPDATE accounts SET totp_step = ? WHERE id = ?").bind(step, account.id).run();
  await saveTotp(env, account, { ...account.totp, on: true }, true);
  await dropOtherDevices(env, account);
  const codes = await newCodes(env, account);
  return json({ two_step: true, recovery_codes: codes, ...(await sessionFor(env, account, account.session.at)) });
}

async function twoStepOff(env, account, fields) {
  if (!account.totp || !account.totp.on) return fail("not_on", 400);
  const passed = await secondStep(env, account, fields);
  if (passed !== true) return passed;
  await saveTotp(env, account, null, true);
  await dropOtherDevices(env, account);
  return json({ two_step: false, ...(await sessionFor(env, account, account.session.at)) });
}

// POST /v1/me/recovery-codes {code?}: 10 new codes (the old ones stop working). Needs a code when two-step is on.
async function recoveryCodes(env, account, fields) {
  const passed = await careful(env, account, fields);
  if (passed !== true) return passed;
  return json({ recovery_codes: await newCodes(env, account) });
}

async function signOutEverywhere(env, account) {
  await env.DB.batch([
    env.DB.prepare("UPDATE sessions SET ended = 1, kind = X'' WHERE account = ?").bind(account.id),
    env.DB.prepare("UPDATE accounts SET gen = gen + 1 WHERE id = ?").bind(account.id),
  ]);
  return json({ ok: true });
}

// DELETE /v1/me/devices/<id>: sign out one device (a lost phone). It learns "signed_out_elsewhere" the next time it
// calls, and clears its own sign-ins. This device's own id signs this one out.
async function signOutDevice(env, account, id) {
  // the kind goes too: only a bare "signed out" note stays (up to 30 days) so that device learns it
  const done = await env.DB.prepare(
    "UPDATE sessions SET ended = 1, kind = X'' WHERE id = ? AND account = ? AND ended = 0").bind(id, account.id).run();
  if (!(done.meta && done.meta.changes)) return fail("not_found", 404);
  if (id === account.sid) return json({ ok: true });
  return me(env, account);
}

// ---- Sign In a Phone ----
// The signed-in PC asks for a code (two-step code first when two-step is on and the sign-in isn't recent) and shows
// it as a QR code and as 8 letters. The phone sends it and gets a claim; the PC sees "asking" with the phone's
// kind and answers Allow or Deny; only after Allow does the phone's claim turn into its own session. A leaked code
// alone gets nobody in. The PC asks for the state only while the code is on screen.

function newPhoneCode() {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  let code = "";
  for (const byte of bytes) code += CODE_LETTERS[byte % CODE_LETTERS.length];
  return code;
}

function cleanPhoneCode(value) {
  const code = String(value || "").toUpperCase().replace(/[\s-]/g, "");
  return code.length >= 8 && code.length <= 64 && /^[A-Z0-9]+$/.test(code) ? code : "";
}

async function phoneCodeHash(env, code) {
  return lookupOf(env, `phone-code:${code}`);
}

async function claimHash(env, claim) {
  return lookupOf(env, `phone-claim:${claim}`);
}

function codeState(row) {
  if (row.state === "allowed" || row.state === "denied") return row.state;
  if (row.expires <= now()) return "ran_out";
  return row.state;
}

async function makePhoneCode(env, account, fields) {
  if (account.totp && account.totp.on && now() - account.session.at > RECENT_SIGN_IN) {
    const passed = await secondStep(env, account, fields);
    if (passed !== true) return passed;
  }
  if (await dbFull(env)) return fail("storage_full", 503);
  const code = newPhoneCode();
  const id = randomId();
  const expires = now() + PHONE_CODE_LIFE;
  await env.DB.batch([
    env.DB.prepare("DELETE FROM phone_codes WHERE account = ?").bind(account.id),
    env.DB.prepare("INSERT INTO phone_codes (hash, id, account, expires, state) VALUES (?, ?, ?, ?, 'waiting')")
      .bind(await phoneCodeHash(env, code), id, account.id, expires),
  ]);
  return json({ id, code, link: `https://account.slothbloom.com/p#${code}`, expires_at: expires }, 201);
}

async function phoneCodeRow(env, account, id) {
  return env.DB.prepare("SELECT * FROM phone_codes WHERE id = ? AND account = ?").bind(id, account.id).first();
}

async function phoneCodeStatus(env, account, id) {
  const row = await phoneCodeRow(env, account, id);
  if (!row) return json({ state: "used", kind: "" });
  return json({ state: codeState(row), kind: row.state === "waiting" ? "" : row.kind });
}

async function answerPhone(env, account, id, allow) {
  const row = await phoneCodeRow(env, account, id);
  if (!row) return fail("not_found", 404);
  if (!allow) {
    await env.DB.prepare("UPDATE phone_codes SET state = 'denied' WHERE id = ?").bind(id).run();
    return json({ state: "denied" });
  }
  if (codeState(row) !== "asking") return fail("not_asking", 409, { state: codeState(row) });
  const phone = { ...account, sid: "" };
  const sid = await newDevice(env, phone, row.kind);
  const done = await env.DB.prepare("UPDATE phone_codes SET state = 'allowed', sid = ? WHERE id = ? AND state = 'asking'")
    .bind(sid, id).run();
  if (!(done.meta && done.meta.changes)) {
    await env.DB.prepare("DELETE FROM sessions WHERE id = ?").bind(sid).run();
    return fail("not_asking", 409);
  }
  return json({ state: "allowed" });
}

// POST /v1/phone/claim {code, device}: the phone sends the code it scanned or typed. Works once.
async function claimPhoneCode(env, fields, ip) {
  if (await limited(env.CODE_LIMITER, `ip:${ip}`)) return fail("slow_down", 429);
  const code = cleanPhoneCode(fields.code);
  if (!code) return fail("wrong_code", 401);
  const kind = cleanKind(fields.device);
  const claim = randomId() + randomId();
  const claimed = await claimHash(env, claim);
  if (await reviewCode(env, code)) return reviewClaim(env, claimed, claim, kind);
  const hash = await phoneCodeHash(env, code);
  const row = await env.DB.prepare("SELECT state, expires FROM phone_codes WHERE hash = ?").bind(hash).first();
  if (!row) return fail("wrong_code", 401);
  if (row.expires <= now()) return fail("ran_out", 410);
  const done = await env.DB.prepare(
    "UPDATE phone_codes SET state = 'asking', kind = ?, claim = ?, expires = ? WHERE hash = ? AND state = 'waiting' AND expires > ?")
    .bind(kind, claimed, now() + PHONE_CODE_LIFE, hash, now()).run();
  if (!(done.meta && done.meta.changes)) return fail("used", 409);
  return json({ claim, expires_in: PHONE_CODE_LIFE });
}

// App Review only (Hawthorn, 2027-01-01): the reviewer has no PC, so a secret code (REVIEW_CODE) signs in to one
// demo account (REVIEW_ACCOUNT, two-step off) again and again, with no Allow step. Off unless both are set.
async function reviewCode(env, code) {
  const secret = String(env.REVIEW_CODE || "").toUpperCase();
  if (secret.length < 12 || !env.REVIEW_ACCOUNT) return false;
  return (await phoneCodeHash(env, code)) === (await phoneCodeHash(env, secret));
}

async function reviewClaim(env, claimed, claim, kind) {
  const account = await loadAccount(env, env.REVIEW_ACCOUNT);
  if (!account || (account.totp && account.totp.on)) return fail("wrong_code", 401);
  const sid = await newDevice(env, account, kind);
  await env.DB.prepare(
    "INSERT INTO phone_codes (hash, id, account, expires, state, kind, claim, sid) VALUES (?, ?, ?, ?, 'allowed', ?, ?, ?)")
    .bind(`review:${randomId()}`, randomId(), account.id, now() + PHONE_CODE_LIFE, kind, claimed, sid).run();
  return json({ claim, expires_in: PHONE_CODE_LIFE });
}

// POST /v1/phone/wait {claim}: the phone asks every few seconds until the PC answers. Allowed = the phone's own
// session (its sign-in time is now), and the code is gone.
async function waitPhone(env, fields) {
  if (typeof fields.claim !== "string" || fields.claim.length > 128) return fail("invalid_request", 400);
  const claimed = await claimHash(env, fields.claim);
  const row = await env.DB.prepare("SELECT * FROM phone_codes WHERE claim = ?").bind(claimed).first();
  if (!row) return fail("used", 409);
  const state = codeState(row);
  if (state === "asking") return json({ state: "asking" }, 202);
  if (state === "denied" || state === "ran_out") {
    await env.DB.prepare("DELETE FROM phone_codes WHERE hash = ?").bind(row.hash).run();
    return fail(state, state === "denied" ? 403 : 410);
  }
  const gone = await env.DB.prepare("DELETE FROM phone_codes WHERE hash = ? AND state = 'allowed'").bind(row.hash).run();
  if (!(gone.meta && gone.meta.changes)) return fail("used", 409);
  const account = await loadAccount(env, row.account);
  if (!account) return fail("signed_out", 401);
  account.sid = row.sid;
  const links = await linksOf(env, account);
  return json({ state: "allowed", ...(await sessionFor(env, account)), account: await view(env, account, links) });
}

// ---- chat names (2027-01-01): the PC's own channels, so the phone can read that chat away from home ----

function cleanChat(fields) {
  const twitch = String(fields.twitch || "").toLowerCase();
  const kick = String(fields.kick || "").toLowerCase();
  const youtube = String(fields.youtube || "");
  const out = {
    twitch: /^[a-z0-9_]{1,25}$/.test(twitch) ? twitch : "",
    kick: /^[a-z0-9_-]{1,40}$/.test(kick) ? kick : "",
    youtube: /^(channel\/UC[A-Za-z0-9_-]{22}|@[A-Za-z0-9._-]{3,40})$/.test(youtube) ? youtube : "",
    live: fields.live === true,
  };
  return out;
}

async function chatOf(env, account) {
  const row = await env.DB.prepare("SELECT at, data FROM chat_names WHERE account = ?").bind(account.id).first();
  if (!row || row.at < now() - SHOWN_LIFE) return null;
  return { ...(await openJson(account.key, account.id, "chat", row.data)), at: row.at };
}

// PUT /v1/me/chat {twitch, kick, youtube, live}: names only, never a token. An empty set removes it.
async function putChat(env, account, fields) {
  const chat = cleanChat(fields);
  if (!chat.twitch && !chat.kick && !chat.youtube) {
    await env.DB.prepare("DELETE FROM chat_names WHERE account = ?").bind(account.id).run();
    return json({ chat: null });
  }
  const old = await env.DB.prepare("SELECT at, data FROM chat_names WHERE account = ?").bind(account.id).first();
  if (old && now() - old.at < CHAT_GAP) {
    const was = await openJson(account.key, account.id, "chat", old.data);
    if (was.live === chat.live) return fail("too_soon", 429, { next_at: old.at + CHAT_GAP });
  }
  await env.DB.prepare("INSERT OR REPLACE INTO chat_names (account, at, data) VALUES (?, ?, ?)")
    .bind(account.id, now(), await sealJson(account.key, account.id, "chat", chat)).run();
  return json({ chat: { ...chat, at: now() } });
}

// ---- the phone's own setup backup ----

async function putPhoneBackup(env, account, request) {
  const bytes = await readCapped(request, MAX_PHONE_BACKUP);
  if (!bytes) return fail("too_big", 413, { max: MAX_PHONE_BACKUP });
  if (bytes.length < 2 || bytes[0] !== 0x1f || bytes[1] !== 0x8b) return fail("not_gzip", 400);
  const old = await env.DB.prepare("SELECT made FROM phone_backups WHERE account = ?").bind(account.id).first();
  const made = Date.now();
  if (old && made - old.made < BACKUP_GAP_MS) return fail("too_soon", 429, { next_at: old.made + BACKUP_GAP_MS });
  if (await dbFull(env)) return fail("storage_full", 503);
  const label = cleanName(request.headers.get("x-backup-label") || "") || "Phone";
  await env.DB.prepare("INSERT OR REPLACE INTO phone_backups (account, made, size, label, data) VALUES (?, ?, ?, ?, ?)")
    .bind(account.id, made, bytes.length, await sealJson(account.key, account.id, `phone:${made}`, { label }),
      await seal(account.key, account.id, `phone-backup:${made}`, bytes)).run();
  return json({ id: String(made), made, size: bytes.length, label }, 201);
}

async function getPhoneBackup(env, account) {
  const row = await env.DB.prepare("SELECT made, data FROM phone_backups WHERE account = ?").bind(account.id).first();
  if (!row) return fail("not_found", 404);
  const bytes = await open(account.key, account.id, `phone-backup:${row.made}`, row.data);
  return new Response(bytes, { headers: { "content-type": "application/gzip", "cache-control": "private, no-store" } });
}

async function removePhoneBackup(env, account) {
  await env.DB.prepare("DELETE FROM phone_backups WHERE account = ?").bind(account.id).run();
  return me(env, account);
}

// GET /v1/me/export: everything in the account, opened, as one JSON file. Backups and the picture are listed with
// the address that downloads each one as it is (base64 of 1 MB would go past the free plan's CPU limit).
async function exportData(env, account) {
  const links = await linksOf(env, account);
  const out = await view(env, account, links);
  out.links = links.map(({ place, sub, name, pic, linked }) => ({ place, id: sub.split(":").slice(1).join(":"), name,
    picture: pic, linked }));
  if (out.has_upload) out.uploaded_picture = { download: "/v1/me/picture" };
  for (const backup of out.backups) backup.download = `/v1/me/backups/${backup.id}`;
  if (out.phone_backup) out.phone_backup.download = "/v1/me/phone-backup";
  out.exported = new Date().toISOString();
  return new Response(JSON.stringify(out), {
    headers: { "content-type": "application/json", "cache-control": "no-store",
      "content-disposition": 'attachment; filename="sprigcast-account.json"' },
  });
}

// DELETE /v1/me {code?, confirm?}: everything goes at once, the wrapped key with it. With two-step off and no
// recent sign-in (a phone signed in weeks ago, the PC lost), {"confirm": "DELETE"} starts a delete that runs 24 hours
// later instead; any signed-in device can stop it (POST /v1/me/keep). That stops a thief deleting it at once.
async function deleteAccount(env, account, fields) {
  const twoStep = !!(account.totp && account.totp.on);
  if (!twoStep && now() - account.session.at > RECENT_SIGN_IN) {
    if (fields.confirm !== "DELETE") return fail("sign_in_again", 401, { can_wait: true });
    const at = account.row.delete_at || now() + DELETE_WAIT;
    await env.DB.prepare("UPDATE accounts SET delete_at = ? WHERE id = ?").bind(at, account.id).run();
    return json({ deleted: false, deleting_at: at }, 202);
  }
  const passed = await careful(env, account, fields);
  if (passed !== true) return passed;
  await env.DB.batch(removeStatements(env, account.id));
  return json({ deleted: true });
}

async function keepAccount(env, account) {
  await env.DB.prepare("UPDATE accounts SET delete_at = 0 WHERE id = ?").bind(account.id).run();
  account.row.delete_at = 0;
  return me(env, account);
}

// POST /v1/admin/delete {place, id} with "Authorization: Admin <ADMIN_KEY>": the owner's tool for a deletion asked
// for without the app (Contact on slothbloom.com; Cedar 2027-01-01: confirmed through that platform first, then
// deleted within 7 days). Off unless ADMIN_KEY (32+ characters) is set. Finds the account only by the sign-in's
// one-way lookup, and answers nothing about what it held.
async function adminDelete(env, request, fields, ip) {
  const key = String(env.ADMIN_KEY || "");
  if (key.length < 32) return fail("not_found", 404);
  if (await limited(env.CODE_LIMITER, `admin:${ip}`)) return fail("slow_down", 429);
  const header = request.headers.get("authorization") || "";
  const given = header.startsWith("Admin ") ? header.slice(6) : "";
  if ((await lookupOf(env, `admin:${given}`)) !== (await lookupOf(env, `admin:${key}`))) return fail("not_found", 404);
  const place = String(fields.place || "").toLowerCase();
  const id = String(fields.id || "");
  if (!/^[a-z]{2,12}$/.test(place) || !id || id.length > 128) return fail("invalid_request", 400);
  const row = await env.DB.prepare("SELECT account FROM links WHERE lookup = ?").bind(await lookupOf(env, `${place}:${id}`))
    .first();
  if (!row) return fail("no_account", 404);
  await env.DB.batch(removeStatements(env, row.account));
  return json({ deleted: true });
}

// Hourly: deletes that were asked for 24 hours ago.
export async function finishDeletes(env, at = now()) {
  const { results } = await env.DB.prepare("SELECT id FROM accounts WHERE delete_at > 0 AND delete_at <= ? LIMIT 20")
    .bind(at).all();
  for (const { id } of results || []) await env.DB.batch(removeStatements(env, id));
}

// Hourly: codes past their life, and device rows no session can still use (older than 90 days, or ended a while).
export async function dropOldDevices(env, at = now()) {
  await env.DB.prepare("DELETE FROM phone_codes WHERE expires < ?").bind(at - PHONE_CODE_LIFE).run();
  await env.DB.prepare("DELETE FROM sessions WHERE made < ? OR (ended = 1 AND seen_day < ?)")
    .bind(at - SESSION_MAX_AGE, Math.floor(at / DAY) - 30).run();
}

// Daily: wipe the shown name and picture of sign-ins not refreshed in 30 days (YouTube policy III.E.4).
export async function wipeStaleShown(env, at = now()) {
  await env.DB.prepare("UPDATE links SET shown = NULL WHERE shown IS NOT NULL AND refreshed < ?")
    .bind(at - SHOWN_LIFE).run();
  await env.DB.prepare("DELETE FROM chat_names WHERE at < ?").bind(at - SHOWN_LIFE).run();
}

// Daily: delete accounts nobody used for 2 years (a few at a time, to stay light).
export async function deleteUnused(env, at = now()) {
  const { results } = await env.DB.prepare("SELECT id FROM accounts WHERE seen_day < ? LIMIT 20")
    .bind(Math.floor(at / DAY) - UNUSED_DAYS).all();
  for (const { id } of results || []) await env.DB.batch(removeStatements(env, id));
}

function removeStatements(env, id) {
  return ["backups", "pictures", "links", "recovery", "sessions", "phone_codes", "phone_backups", "chat_names"]
    .map((table) =>
    env.DB.prepare(`DELETE FROM ${table} WHERE account = ?`).bind(id))
    .concat([env.DB.prepare("DELETE FROM accounts WHERE id = ?").bind(id)]);
}

// What a phone camera opens when it scans the PC's code outside SprigCast. The code is after "#", so it never
// reaches the server.
function phonePage() {
  return new Response("<!doctype html><meta charset=utf-8><meta name=viewport content=\"width=device-width\">" +
    "<title>SprigCast</title><body style=\"font:16px system-ui;margin:2em;background:#102016;color:#e8f0e8\">" +
    "<h1>Sign in on your phone</h1><p>Open the SprigCast phone app, go to Me &gt; Account, and scan this code there." +
    "</p></body>", { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "public, max-age=3600",
    "x-content-type-options": "nosniff", "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'",
    "referrer-policy": "no-referrer" } });
}

function ready(env) {
  const long = (value) => typeof value === "string" && value.length >= 32;
  return !!(env.DB && long(env.ACCOUNT_PASS_SECRET) && long(env.SESSION_KEY) && env.DATA_KEY && long(env.LOOKUP_KEY));
}

async function route(request, env) {
  const url = new URL(request.url);
  const path = url.pathname;
  const method = request.method;
  if (path === "/v1/health") return json({ ok: true });
  if (!ready(env)) return fail("not_set_up", 503);
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  if (await limited(env.LIMITER, ip)) return fail("slow_down", 429);

  if (path === "/p" && method === "GET") return phonePage();
  const bodyless = method === "GET" || (method === "PUT" &&
    (path === "/v1/me/picture" || path === "/v1/me/backups" || path === "/v1/me/phone-backup"));
  const fields = bodyless ? {} : await readFields(request);
  if (!fields) return fail("invalid_request", 400);

  if (path === "/v1/session" && method === "POST") return signIn(env, fields, ip);
  if (path === "/v1/recover" && method === "POST") return recover(env, fields, ip);
  if (path === "/v1/phone/claim" && method === "POST") return claimPhoneCode(env, fields, ip);
  if (path === "/v1/phone/wait" && method === "POST") return waitPhone(env, fields);
  if (path === "/v1/admin/delete" && method === "POST") return adminDelete(env, request, fields, ip);
  if (!path.startsWith("/v1/me")) return fail("not_found", 404);

  const account = await signedIn(env, request);
  if (account.out) return fail(account.out, 401);
  if (path === "/v1/me") {
    if (method === "GET") return me(env, account, request);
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
  if (path === "/v1/me/two-step/setup" && method === "POST") return twoStepSetup(env, account, fields);
  if (path === "/v1/me/two-step/confirm" && method === "POST") return twoStepConfirm(env, account, fields);
  if (path === "/v1/me/two-step/off" && method === "POST") return twoStepOff(env, account, fields);
  if (path === "/v1/me/recovery-codes" && method === "POST") return recoveryCodes(env, account, fields);
  if (path === "/v1/me/sign-out-everywhere" && method === "POST") return signOutEverywhere(env, account);
  if (path === "/v1/me/export" && method === "GET") return exportData(env, account);
  if (path === "/v1/me/keep" && method === "POST") return keepAccount(env, account);
  if (path === "/v1/me/chat" && method === "PUT") return putChat(env, account, fields);
  const deviceMatch = path.match(/^\/v1\/me\/devices\/([A-Za-z0-9_-]{22})$/);
  if (deviceMatch && method === "DELETE") return signOutDevice(env, account, deviceMatch[1]);
  if (path === "/v1/me/phone-code" && method === "POST") return makePhoneCode(env, account, fields);
  const codeMatch = path.match(/^\/v1\/me\/phone-code\/([A-Za-z0-9_-]{22})(\/allow|\/deny)?$/);
  if (codeMatch && method === "GET" && !codeMatch[2]) return phoneCodeStatus(env, account, codeMatch[1]);
  if (codeMatch && method === "POST" && codeMatch[2]) return answerPhone(env, account, codeMatch[1], codeMatch[2] === "/allow");
  if (path === "/v1/me/phone-backup") {
    if (method === "PUT") return putPhoneBackup(env, account, request);
    if (method === "GET") return getPhoneBackup(env, account);
    if (method === "DELETE") return removePhoneBackup(env, account);
  }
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
  // hourly: deletes that were asked for a day ago, old codes and devices; once a day (09:17 UTC) the rest
  async scheduled(event, env) {
    if (!env.DB) return;
    await finishDeletes(env);
    await dropOldDevices(env);
    if (new Date((event && event.scheduledTime) || Date.now()).getUTCHours() !== 9) return;
    await wipeStaleShown(env);
    await deleteUnused(env);
  },
};
