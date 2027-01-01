// Phone accounts (user 2027-01-01): Sign In a Phone with the PC's Allow, the device list, the phone's own backup,
// and the delete that waits a day.
import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import { test } from "node:test";

import worker, { CHAT_GAP, DELETE_WAIT, MAX_DEVICES, MAX_PHONE_BACKUP, PHONE_CODE_LIFE, RECENT_SIGN_IN, dropOldDevices,
  finishDeletes, wipeStaleShown } from "../worker.js";
import { makeIdentityPass } from "../../signin-helper/pass.js";
import { codeAt } from "../totp.js";
import { fakeD1 } from "./fake-d1.js";

const SECRET = "identity-secret-identity-secret-1234";
const env = (more = {}) => ({
  DB: fakeD1(),
  ACCOUNT_PASS_SECRET: SECRET,
  SESSION_KEY: "session-key-session-key-session-key-12",
  DATA_KEY: Buffer.alloc(32, 7).toString("base64"),
  LOOKUP_KEY: "lookup-key-lookup-key-lookup-key-1234",
  LIMITER: { limit: async () => ({ success: true }) },
  CODE_LIMITER: { limit: async () => ({ success: true }) },
  ...more,
});

const identity = (sub = "twitch:4242") =>
  makeIdentityPass(SECRET, sub, "Suraruisuh", "", Math.floor(Date.now() / 1000) + 600);

function call(e, method, path, { body, session, headers = {}, raw } = {}) {
  const init = { method, headers: { ...headers } };
  if (session) init.headers.authorization = `Bearer ${session}`;
  if (raw) init.body = raw;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers["content-type"] = "application/json";
  }
  return worker.fetch(new Request(`https://account.example${path}`, init), e);
}

async function pc(e) {
  const made = await call(e, "POST", "/v1/session", { body: { identity: await identity(), create: true, device: "windows" } });
  assert.equal(made.status, 201);
  return made.json();
}

function withClock(run) {
  return async () => {
    const realNow = Date.now;
    const clock = { at: realNow() };
    Date.now = () => clock.at;
    try {
      await run(clock);
    } finally {
      Date.now = realNow;
    }
  };
}

// PC makes a code, the phone claims it, the PC allows: the phone's own session.
async function signInPhone(e, session, device = "iphone") {
  const code = await (await call(e, "POST", "/v1/me/phone-code", { session, body: {} })).json();
  const claim = await (await call(e, "POST", "/v1/phone/claim", { body: { code: code.code, device } })).json();
  await call(e, "POST", `/v1/me/phone-code/${code.id}/allow`, { session, body: {} });
  return (await call(e, "POST", "/v1/phone/wait", { body: { claim: claim.claim } })).json();
}

test("sign in a phone: code, asking with the phone's kind, Allow, then the phone's own session", async () => {
  const e = env();
  const { session } = await pc(e);
  const made = await call(e, "POST", "/v1/me/phone-code", { session, body: {} });
  assert.equal(made.status, 201);
  const code = await made.json();
  assert.match(code.code, /^[2-9A-HJKMNP-TV-Z]{8}$/);
  assert.equal(code.link, `https://account.slothbloom.com/p#${code.code}`);
  assert.ok(code.expires_at - Date.now() / 1000 <= PHONE_CODE_LIFE);
  const waiting = await (await call(e, "GET", `/v1/me/phone-code/${code.id}`, { session })).json();
  assert.deepEqual(waiting, { state: "waiting", kind: "" });
  // typed with a space and lower case still works
  const typed = `${code.code.slice(0, 4).toLowerCase()} ${code.code.slice(4)}`;
  const claim = await call(e, "POST", "/v1/phone/claim", { body: { code: typed, device: "iphone" } });
  assert.equal(claim.status, 200);
  const { claim: secret } = await claim.json();
  // the code works once
  assert.equal((await call(e, "POST", "/v1/phone/claim", { body: { code: code.code, device: "android" } })).status, 409);
  assert.deepEqual(await (await call(e, "GET", `/v1/me/phone-code/${code.id}`, { session })).json(),
    { state: "asking", kind: "iphone" });
  // nothing for the phone until the PC answers
  assert.equal((await call(e, "POST", "/v1/phone/wait", { body: { claim: secret } })).status, 202);
  assert.equal((await call(e, "POST", `/v1/me/phone-code/${code.id}/allow`, { session, body: {} })).status, 200);
  const phone = await (await call(e, "POST", "/v1/phone/wait", { body: { claim: secret } })).json();
  assert.equal(phone.state, "allowed");
  assert.ok(phone.session);
  assert.equal(phone.account.name, "Suraruisuh");
  const devices = phone.account.devices;
  assert.deepEqual(devices.map((d) => d.kind).sort(), ["iphone", "windows"]);
  assert.equal(devices.find((d) => d.this).kind, "iphone");
  // collected once; the code is gone
  assert.equal((await call(e, "POST", "/v1/phone/wait", { body: { claim: secret } })).status, 409);
  assert.equal(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM phone_codes").get().n, 0);
  assert.equal((await call(e, "GET", "/v1/me", { session: phone.session })).status, 200);
});

test("deny, a wrong code and a code that ran out get nobody in", withClock(async (clock) => {
  const e = env();
  const { session } = await pc(e);
  assert.equal((await call(e, "POST", "/v1/phone/claim", { body: { code: "ABCDEFGH" } })).status, 401);
  let code = await (await call(e, "POST", "/v1/me/phone-code", { session, body: {} })).json();
  const claim = await (await call(e, "POST", "/v1/phone/claim", { body: { code: code.code } })).json();
  assert.equal((await call(e, "POST", `/v1/me/phone-code/${code.id}/deny`, { session, body: {} })).status, 200);
  assert.equal((await call(e, "POST", "/v1/phone/wait", { body: { claim: claim.claim } })).status, 403);
  // Allow only while a phone is asking
  code = await (await call(e, "POST", "/v1/me/phone-code", { session, body: {} })).json();
  assert.equal((await call(e, "POST", `/v1/me/phone-code/${code.id}/allow`, { session, body: {} })).status, 409);
  clock.at += (PHONE_CODE_LIFE + 1) * 1000;
  assert.equal((await (await call(e, "GET", `/v1/me/phone-code/${code.id}`, { session })).json()).state, "ran_out");
  assert.equal((await call(e, "POST", "/v1/phone/claim", { body: { code: code.code } })).status, 410);
  // a new code replaces the old one
  const first = await (await call(e, "POST", "/v1/me/phone-code", { session, body: {} })).json();
  await call(e, "POST", "/v1/me/phone-code", { session, body: {} });
  assert.equal((await call(e, "POST", "/v1/phone/claim", { body: { code: first.code } })).status, 401);
  // another account can't see or answer this one's code
  const other = await (await call(e, "POST", "/v1/session",
    { body: { identity: await identity("kick:9"), create: true } })).json();
  assert.equal((await call(e, "POST", `/v1/me/phone-code/${first.id}/allow`, { session: other.session, body: {} })).status, 404);
}));

test("with two-step on, the PC needs the six digits for a code unless it signed in under 15 minutes ago", withClock(async (clock) => {
  const e = env();
  let { session } = await pc(e);
  const setup = await (await call(e, "POST", "/v1/me/two-step/setup", { session, body: {} })).json();
  const step = Math.floor(Date.now() / 30000);
  session = (await (await call(e, "POST", "/v1/me/two-step/confirm",
    { session, body: { code: await codeAt(setup.secret, step) } })).json()).session;
  assert.equal((await call(e, "POST", "/v1/me/phone-code", { session, body: {} })).status, 201);
  clock.at += (RECENT_SIGN_IN + 60) * 1000;
  const asked = await call(e, "POST", "/v1/me/phone-code", { session, body: {} });
  assert.equal((await asked.json()).error, "code_needed");
  const now = Math.floor(Date.now() / 30000);
  const given = await call(e, "POST", "/v1/me/phone-code", { session, body: { code: await codeAt(setup.secret, now) } });
  assert.equal(given.status, 201);
}));

test("sign out one device: the lost phone learns it was signed out elsewhere; the PC stays in", async () => {
  const e = env();
  const { session, account } = await pc(e);
  assert.ok(Math.abs(account.signed_in_at - Date.now() / 1000) < 5);
  assert.equal(account.devices.length, 1);
  assert.equal(account.devices[0].kind, "windows");
  assert.ok(account.devices[0].this);
  const phone = await signInPhone(e, session, "android");
  const mine = await (await call(e, "GET", "/v1/me", { session })).json();
  const lost = mine.devices.find((d) => !d.this);
  assert.equal(lost.kind, "android");
  const after = await call(e, "DELETE", `/v1/me/devices/${lost.id}`, { session, body: {} });
  assert.equal(after.status, 200);
  assert.equal((await after.json()).devices.length, 1);
  const gone = await call(e, "GET", "/v1/me", { session: phone.session });
  assert.equal(gone.status, 401);
  assert.equal((await gone.json()).error, "signed_out_elsewhere");
  assert.equal((await call(e, "GET", "/v1/me", { session })).status, 200);
  // only a bare note stays: no kind
  assert.equal(Buffer.from(e.DB.raw.prepare("SELECT kind FROM sessions WHERE id = ?").get(lost.id).kind).length, 0);
  // Sign Out Everywhere: everyone is told it was elsewhere
  const again = await signInPhone(e, session, "iphone");
  await call(e, "POST", "/v1/me/sign-out-everywhere", { session, body: {} });
  for (const one of [session, again.session]) {
    assert.equal((await (await call(e, "GET", "/v1/me", { session: one })).json()).error, "signed_out_elsewhere");
  }
});

test("turning two-step on ends other devices plainly, not as signed out elsewhere", async () => {
  const e = env();
  const { session } = await pc(e);
  const phone = await signInPhone(e, session);
  const setup = await (await call(e, "POST", "/v1/me/two-step/setup", { session, body: {} })).json();
  const done = await (await call(e, "POST", "/v1/me/two-step/confirm",
    { session, body: { code: await codeAt(setup.secret, Math.floor(Date.now() / 30000)) } })).json();
  assert.equal((await (await call(e, "GET", "/v1/me", { session: phone.session })).json()).error, "signed_out");
  const mine = await (await call(e, "GET", "/v1/me", { session: done.session })).json();
  assert.equal(mine.devices.length, 1);
  assert.ok(mine.devices[0].this);
});

test("a session from before the device list gets a row on its next read", async () => {
  const e = env();
  const { session } = await pc(e);
  // make it look old: no sid in the note, no row
  const { makeSession } = await import("../seal.js");
  const row = e.DB.raw.prepare("SELECT id, gen FROM accounts").get();
  e.DB.raw.prepare("DELETE FROM sessions").run();
  const at = Math.floor(Date.now() / 1000);
  const old = await makeSession(e, row.id, row.gen, at, at + 3600);
  const read = await (await call(e, "GET", "/v1/me", { session: old, headers: { "x-device-kind": "mac" } })).json();
  assert.ok(read.session);
  assert.equal(read.devices.length, 1);
  assert.equal(read.devices[0].kind, "mac");
  assert.ok(read.devices[0].this);
  assert.ok(session);
});

test("devices past the cap sign out the longest unused one; device kinds are sealed", async () => {
  const e = env();
  const first = await pc(e);
  for (let one = 0; one < MAX_DEVICES; one += 1) {
    await call(e, "POST", "/v1/session", { body: { identity: await identity(), device: "linux" } });
  }
  e.DB.raw.prepare("UPDATE sessions SET seen_day = seen_day - 5 WHERE rowid = 1").run();
  await call(e, "POST", "/v1/session", { body: { identity: await identity(), device: "mac" } });
  assert.equal(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM sessions WHERE ended = 0").get().n, MAX_DEVICES);
  assert.equal((await (await call(e, "GET", "/v1/me", { session: first.session })).json()).error, "signed_out_elsewhere");
  const dump = JSON.stringify(e.DB.raw.prepare("SELECT kind FROM sessions").all().map((r) => Buffer.from(r.kind).toString("latin1")));
  assert.ok(!dump.includes("linux") && !dump.includes("mac"));
});

test("the phone's own backup: one, sealed, apart from the garden backups, with its own limits", async () => {
  const e = env();
  const { session } = await pc(e);
  await call(e, "PUT", "/v1/me/backups", { session, raw: gzipSync("garden") });
  const put = await call(e, "PUT", "/v1/me/phone-backup", { session, raw: gzipSync("phone setup"),
    headers: { "x-backup-label": "iPhone" } });
  assert.equal(put.status, 201);
  const me = await (await call(e, "GET", "/v1/me", { session })).json();
  assert.equal(me.backups.length, 1);
  assert.equal(me.phone_backup.label, "iPhone");
  const back = await call(e, "GET", "/v1/me/phone-backup", { session });
  assert.equal(Buffer.from(await back.arrayBuffer()).equals(gzipSync("phone setup")), true);
  const soon = await call(e, "PUT", "/v1/me/phone-backup", { session, raw: gzipSync("again") });
  assert.equal(soon.status, 429);
  assert.equal((await soon.json()).error, "too_soon");
  const big = await call(e, "PUT", "/v1/me/phone-backup", { session, raw: Buffer.alloc(MAX_PHONE_BACKUP + 1, 0x1f) });
  assert.equal(big.status, 413);
  const blob = Buffer.from(e.DB.raw.prepare("SELECT data FROM phone_backups").get().data).toString("latin1");
  assert.ok(!blob.includes("phone setup"));
  const exported = await (await call(e, "GET", "/v1/me/export", { session })).json();
  assert.equal(exported.phone_backup.download, "/v1/me/phone-backup");
  assert.equal((await (await call(e, "DELETE", "/v1/me/phone-backup", { session, body: {} })).json()).phone_backup, null);
});

test("delete without a recent sign-in waits a day, any device can keep it, and the hourly job finishes it", withClock(async (clock) => {
  const e = env();
  const { session } = await pc(e);
  const phone = await signInPhone(e, session);
  clock.at += (RECENT_SIGN_IN + 60) * 1000;
  const asked = await call(e, "DELETE", "/v1/me", { session: phone.session, body: {} });
  assert.equal(asked.status, 401);
  assert.deepEqual(await asked.json(), { error: "sign_in_again", can_wait: true });
  const started = await call(e, "DELETE", "/v1/me", { session: phone.session, body: { confirm: "DELETE" } });
  assert.equal(started.status, 202);
  const { deleting_at: at } = await started.json();
  assert.ok(Math.abs(at - (Date.now() / 1000 + DELETE_WAIT)) < 5);
  assert.equal((await (await call(e, "GET", "/v1/me", { session })).json()).deleting_at, at);
  // the PC keeps it
  assert.equal((await (await call(e, "POST", "/v1/me/keep", { session, body: {} })).json()).deleting_at, 0);
  // asked again, nobody stops it
  await call(e, "DELETE", "/v1/me", { session: phone.session, body: { confirm: "DELETE" } });
  clock.at += (DELETE_WAIT + 60) * 1000;
  await finishDeletes(e, Math.floor(clock.at / 1000));
  for (const table of ["accounts", "links", "sessions", "phone_backups", "phone_codes"]) {
    assert.equal(e.DB.raw.prepare(`SELECT COUNT(*) AS n FROM ${table}`).get().n, 0, table);
  }
  assert.equal((await call(e, "GET", "/v1/me", { session })).status, 401);
}));

test("with two-step on, the code deletes at once from the phone, with no wait", withClock(async (clock) => {
  const e = env();
  let { session } = await pc(e);
  const setup = await (await call(e, "POST", "/v1/me/two-step/setup", { session, body: {} })).json();
  session = (await (await call(e, "POST", "/v1/me/two-step/confirm",
    { session, body: { code: await codeAt(setup.secret, Math.floor(Date.now() / 30000)) } })).json()).session;
  clock.at += 60 * 1000;
  const code = await (await call(e, "POST", "/v1/me/phone-code", { session, body: {} })).json();
  const claim = await (await call(e, "POST", "/v1/phone/claim", { body: { code: code.code, device: "android" } })).json();
  await call(e, "POST", `/v1/me/phone-code/${code.id}/allow`, { session, body: {} });
  const phone = await (await call(e, "POST", "/v1/phone/wait", { body: { claim: claim.claim } })).json();
  clock.at += (RECENT_SIGN_IN + 60) * 1000;
  assert.equal((await (await call(e, "DELETE", "/v1/me", { session: phone.session, body: { confirm: "DELETE" } })).json())
    .error, "code_needed");
  const gone = await call(e, "DELETE", "/v1/me", { session: phone.session,
    body: { code: await codeAt(setup.secret, Math.floor(Date.now() / 30000)) } });
  assert.deepEqual(await gone.json(), { deleted: true });
}));

test("App Review's code signs in to the demo account again and again, and is off unless set", async () => {
  const plain = env();
  assert.equal((await call(plain, "POST", "/v1/phone/claim", { body: { code: "REVIEWREVIEW1" } })).status, 401);
  const e = env({ REVIEW_CODE: "REVIEWREVIEW1" });
  const { account } = await pc(e);
  e.REVIEW_ACCOUNT = account.id;
  for (let time = 0; time < 2; time += 1) {
    const claim = await (await call(e, "POST", "/v1/phone/claim", { body: { code: "reviewreview1", device: "ipad" } })).json();
    const phone = await (await call(e, "POST", "/v1/phone/wait", { body: { claim: claim.claim } })).json();
    assert.equal(phone.state, "allowed");
    assert.equal(phone.account.id, account.id);
  }
});

test("old codes and dead devices are cleared by the hourly job; the QR page never sees the code", async () => {
  const e = env();
  const { session } = await pc(e);
  await call(e, "POST", "/v1/me/phone-code", { session, body: {} });
  const later = Math.floor(Date.now() / 1000) + 91 * 86400;
  await dropOldDevices(e, later);
  assert.equal(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM phone_codes").get().n, 0);
  assert.equal(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM sessions").get().n, 0);
  const page = await call(e, "GET", "/p");
  assert.equal(page.status, 200);
  assert.match(await page.text(), /scan this code/);
});

test("the owner's delete for a request without the app: off unless set, needs the key, finds by the sign-in", async () => {
  const off = env();
  await pc(off);
  assert.equal((await call(off, "POST", "/v1/admin/delete", { body: { place: "twitch", id: "4242" } })).status, 404);
  const key = "admin-key-admin-key-admin-key-admin-1";
  const e = env({ ADMIN_KEY: key });
  await pc(e);
  const wrong = await call(e, "POST", "/v1/admin/delete", { body: { place: "twitch", id: "4242" },
    headers: { authorization: "Admin nope" } });
  assert.equal(wrong.status, 404);
  assert.equal(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM accounts").get().n, 1);
  const none = await call(e, "POST", "/v1/admin/delete", { body: { place: "kick", id: "1" },
    headers: { authorization: `Admin ${key}` } });
  assert.equal((await none.json()).error, "no_account");
  const done = await call(e, "POST", "/v1/admin/delete", { body: { place: "twitch", id: "4242" },
    headers: { authorization: `Admin ${key}` } });
  assert.deepEqual(await done.json(), { deleted: true });
  for (const table of ["accounts", "links", "sessions"]) {
    assert.equal(e.DB.raw.prepare(`SELECT COUNT(*) AS n FROM ${table}`).get().n, 0, table);
  }
});

test("chat names: the PC's own channels, sealed, at most every 30 s unless live changes, gone after 30 days", withClock(async (clock) => {
  const e = env();
  const { session } = await pc(e);
  const put = (body) => call(e, "PUT", "/v1/me/chat", { session, body });
  const first = await put({ twitch: "Suraruisuh", kick: "sura-kick", youtube: "@Suraruisuh", live: false });
  assert.equal(first.status, 200);
  let me = await (await call(e, "GET", "/v1/me", { session })).json();
  assert.deepEqual({ ...me.chat, at: 0 }, { twitch: "suraruisuh", kick: "sura-kick", youtube: "@Suraruisuh", live: false, at: 0 });
  assert.equal((await put({ twitch: "other", live: false })).status, 429);
  assert.equal((await put({ twitch: "suraruisuh", kick: "sura-kick", youtube: "@Suraruisuh", live: true })).status, 200);
  // junk and tokens don't get in
  clock.at += (CHAT_GAP + 1) * 1000;
  await put({ twitch: "bad name!", kick: "sura-kick", youtube: "https://evil", token: "oauth:abc", live: true });
  me = await (await call(e, "GET", "/v1/me", { session })).json();
  assert.equal(me.chat.twitch, "");
  assert.equal(me.chat.youtube, "");
  assert.ok(!("token" in me.chat));
  const blob = Buffer.from(e.DB.raw.prepare("SELECT data FROM chat_names").get().data).toString("latin1");
  assert.ok(!blob.includes("sura-kick"));
  const exported = await (await call(e, "GET", "/v1/me/export", { session })).json();
  assert.equal(exported.chat.kick, "sura-kick");
  await wipeStaleShown(e, Math.floor(clock.at / 1000) + 31 * 86400);
  assert.equal(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM chat_names").get().n, 0);
  // an empty set removes it
  clock.at += (CHAT_GAP + 1) * 1000;
  await put({ twitch: "suraruisuh", live: true });
  assert.deepEqual(await (await put({})).json(), { chat: null });
}));
