import assert from "node:assert/strict";
import { gzipSync } from "node:zlib";
import { test } from "node:test";

import worker, { BACKUP_GAP_MS, DB_FULL, MAX_BACKUP, MAX_STORED, RECENT_SIGN_IN, deleteUnused, wipeStaleShown }
  from "../worker.js";
import { makeIdentityPass } from "../../signin-helper/pass.js";
import { checkPicture } from "../picture.js";
import { codeAt } from "../totp.js";
import { fakeD1 } from "./fake-d1.js";

const SECRET = "identity-secret-identity-secret-1234";
const env = () => ({
  DB: fakeD1(),
  ACCOUNT_PASS_SECRET: SECRET,
  SESSION_KEY: "session-key-session-key-session-key-12",
  DATA_KEY: Buffer.alloc(32, 7).toString("base64"),
  LOOKUP_KEY: "lookup-key-lookup-key-lookup-key-1234",
  LIMITER: { limit: async () => ({ success: true }) },
  CODE_LIMITER: { limit: async () => ({ success: true }) },
});

const identity = (sub = "twitch:4242", name = "Suraruisuh", pic = "https://static-cdn.jtvnw.net/p.png") =>
  makeIdentityPass(SECRET, sub, name, pic, Math.floor(Date.now() / 1000) + 600);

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

async function newAccount(e, sub) {
  const response = await call(e, "POST", "/v1/session", { body: { identity: await identity(sub), create: true } });
  assert.equal(response.status, 201);
  return response.json();
}

// a tiny real PNG: 2 x 2, no text chunks
const PNG = Buffer.from(
  "89504e470d0a1a0a0000000d4948445200000002000000020802000000fdd49a730000001049444154789c63f8cfc000440c100a001f" +
  "ee03fd8b5f14d40000000049454e44ae426082", "hex");

test("a sign-in that isn't linked asks to make an account; create makes one with the sign-in's name and picture", async () => {
  const e = env();
  const first = await call(e, "POST", "/v1/session", { body: { identity: await identity() } });
  assert.equal(first.status, 404);
  assert.equal((await first.json()).error, "no_account");
  const made = await newAccount(e);
  assert.equal(made.account.name, "Suraruisuh");
  assert.equal(made.account.picture.kind, "link");
  assert.equal(made.account.picture.url, "https://static-cdn.jtvnw.net/p.png");
  assert.equal(made.account.links.length, 1);
  assert.equal(made.account.links[0].place, "twitch");
  const again = await call(e, "POST", "/v1/session", { body: { identity: await identity() } });
  assert.equal(again.status, 200);
  assert.equal((await again.json()).account.id, made.account.id);
});

test("nothing personal is in the database in the clear", async () => {
  const e = env();
  await newAccount(e, "twitch:987654321");
  const dump = JSON.stringify(e.DB.raw.prepare("SELECT * FROM accounts").all()) +
    JSON.stringify(e.DB.raw.prepare("SELECT * FROM links").all());
  for (const secret of ["987654321", "Suraruisuh", "jtvnw", "twitch"]) assert.ok(!dump.includes(secret), secret);
  const bytes = e.DB.raw.prepare("SELECT who, shown, profile FROM links JOIN accounts ON accounts.id = links.account").get();
  for (const blob of Object.values(bytes)) assert.ok(!Buffer.from(blob).toString("latin1").includes("Suraruisuh"));
});

test("a forged, expired or wrong-audience note is refused", async () => {
  const e = env();
  const forged = await makeIdentityPass("other-secret-other-secret-other-1234", "twitch:1", "x", "", Date.now() / 1000 + 600);
  assert.equal((await call(e, "POST", "/v1/session", { body: { identity: forged, create: true } })).status, 401);
  const old = await makeIdentityPass(SECRET, "twitch:1", "x", "", Math.floor(Date.now() / 1000) - 1);
  assert.equal((await call(e, "POST", "/v1/session", { body: { identity: old, create: true } })).status, 401);
  assert.equal((await call(e, "GET", "/v1/me", { session: "sba1.bad.bad" })).status, 401);
});

test("profile: rename, upload a picture, pick a linked one, remove", async () => {
  const e = env();
  const { session } = await newAccount(e);
  let response = await call(e, "PATCH", "/v1/me", { session, body: { name: "  Sura\u0007 " } });
  assert.equal((await response.json()).name, "Sura");
  response = await call(e, "PUT", "/v1/me/picture", { session, raw: PNG, headers: { "content-type": "image/gif" } });
  assert.equal(response.status, 200);
  const shown = await response.json();
  assert.equal(shown.picture.kind, "upload");
  const picture = await call(e, "GET", "/v1/me/picture", { session });
  assert.equal(picture.headers.get("content-type"), "image/png");
  assert.deepEqual(Buffer.from(await picture.arrayBuffer()), PNG);
  const linkId = shown.links[0].id;
  response = await call(e, "PATCH", "/v1/me", { session, body: { picture: linkId } });
  assert.equal((await response.json()).picture.kind, "link");
  response = await call(e, "DELETE", "/v1/me/picture", { session });
  assert.equal((await response.json()).has_upload, false);
  assert.equal((await call(e, "GET", "/v1/me/picture", { session })).status, 404);
});

test("pictures with hidden details, wrong type or too big are refused", () => {
  assert.equal(checkPicture(PNG).type, "image/png");
  const withText = Buffer.concat([PNG.subarray(0, 33), Buffer.from("0000000474455874616263640000000000", "hex"), PNG.subarray(33)]);
  assert.equal(checkPicture(withText).refused, "hidden_details");
  const exifJpeg = Buffer.from("ffd8ffe100104578696600004d4d002a00000008ffd9", "hex");
  assert.equal(checkPicture(exifJpeg).refused, "hidden_details");
  assert.equal(checkPicture(Buffer.concat([PNG, Buffer.from("trailing secret")])).refused, "hidden_details");
  const timed = Buffer.concat([PNG.subarray(0, 33), Buffer.from("0000000774494d4507ea0c1e000000deadbeef", "hex"), PNG.subarray(33)]);
  assert.equal(checkPicture(timed).refused, "hidden_details");
  const big = Buffer.from(PNG);
  big.writeUInt32BE(4000, 16);
  assert.equal(checkPicture(big).refused, "too_big");
  assert.equal(checkPicture(Buffer.from("<svg onload=alert(1)></svg>")).refused, "not_a_picture");
});

test("link a second sign-in, sign in with it, unlink; the last one can't go; a taken one can't be linked", async () => {
  const e = env();
  const { session } = await newAccount(e);
  let response = await call(e, "POST", "/v1/me/links", { session, body: { identity: await identity("discord:123456789012345678", "Sura", "") } });
  const linked = await response.json();
  assert.equal(linked.links.length, 2);
  const again = await call(e, "POST", "/v1/session", { body: { identity: await identity("discord:123456789012345678") } });
  assert.equal((await again.json()).account.id, linked.id);
  const other = await newAccount(e, "kick:77");
  response = await call(e, "POST", "/v1/me/links", { session: other.session, body: { identity: await identity("discord:123456789012345678") } });
  assert.equal(response.status, 409);
  const discord = linked.links.find((link) => link.place === "discord");
  response = await call(e, "DELETE", `/v1/me/links/${discord.id}`, { session });
  assert.equal((await response.json()).links.length, 1);
  const last = (await (await call(e, "GET", "/v1/me", { session })).json()).links[0];
  assert.equal((await call(e, "DELETE", `/v1/me/links/${last.id}`, { session })).status, 400);
});

test("safety net: backups are kept encrypted, the newest 3, with counts; too soon, not gzip and too big are refused", async () => {
  const e = env();
  const { session } = await newAccount(e);
  const file = gzipSync(JSON.stringify({ blooms: ["Starting Soon", "Live"], marker: "SECRET-LAYOUT" }));
  const realNow = Date.now;
  let clock = realNow();
  Date.now = () => clock;
  try {
    const ids = [];
    for (let made = 0; made < 4; made += 1) {
      const response = await call(e, "PUT", "/v1/me/backups", { session, raw: file,
        headers: { "x-backup-label": "Streaming PC", "x-backup-blooms": "7", "x-backup-plugins": "9" } });
      assert.equal(response.status, 201);
      ids.push((await response.json()).id);
      clock += BACKUP_GAP_MS + 1;
    }
    clock -= BACKUP_GAP_MS;
    assert.equal((await call(e, "PUT", "/v1/me/backups", { session, raw: file })).status, 429);
    clock += BACKUP_GAP_MS;
    assert.equal((await call(e, "PUT", "/v1/me/backups", { session, raw: Buffer.from("{}") })).status, 400);
    const big = Buffer.concat([Buffer.from([0x1f, 0x8b]), Buffer.alloc(MAX_BACKUP)]);
    assert.equal((await call(e, "PUT", "/v1/me/backups", { session, raw: big })).status, 413);
    const listed = (await (await call(e, "GET", "/v1/me", { session })).json()).backups;
    assert.equal(listed.length, 3);
    assert.deepEqual(listed.map((one) => one.id), ids.slice(1).reverse());
    assert.equal(listed[0].blooms, 7);
    assert.equal(listed[0].plugins, 9);
    assert.equal(listed[0].label, "Streaming PC");
    const back = await call(e, "GET", `/v1/me/backups/${ids[3]}`, { session });
    assert.deepEqual(Buffer.from(await back.arrayBuffer()), file);
    const stored = e.DB.raw.prepare("SELECT data FROM backups").all();
    for (const row of stored) assert.notDeepEqual(Buffer.from(row.data).subarray(12, 12 + file.length), file);
  } finally {
    Date.now = realNow;
  }
});

test("one account can't read another's backup", async () => {
  const e = env();
  const one = await newAccount(e, "twitch:1");
  const two = await newAccount(e, "twitch:2");
  const put = await call(e, "PUT", "/v1/me/backups", { session: one.session, raw: gzipSync("x") });
  const { id } = await put.json();
  assert.equal((await call(e, "GET", `/v1/me/backups/${id}`, { session: two.session })).status, 404);
  // even with the row moved to the other account, the sealed data won't open there
  e.DB.raw.prepare("UPDATE backups SET account = ?").run(two.account.id);
  assert.equal((await call(e, "GET", `/v1/me/backups/${id}`, { session: two.session })).status, 500);
});

test("racing uploads can't make more than three backups, and a full database refuses new data", async () => {
  const e = env();
  const { session } = await newAccount(e);
  const chunk = Buffer.concat([Buffer.from([0x1f, 0x8b]), Buffer.alloc(MAX_BACKUP - 2, 1)]);
  const realNow = Date.now;
  let clock = realNow();
  Date.now = () => clock;
  try {
    // ten at once: all may pass the gap check, but there are only three slots
    await Promise.all(Array.from({ length: 10 }, () => {
      clock += 1;
      return call(e, "PUT", "/v1/me/backups", { session, raw: chunk });
    }));
    assert.ok(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM backups").get().n <= 3);
    const me = await (await call(e, "GET", "/v1/me", { session })).json();
    assert.ok(me.stored <= MAX_STORED);
    clock += BACKUP_GAP_MS + 1;
    e.DB.sizeAfter = DB_FULL + 1;
    assert.equal((await call(e, "PUT", "/v1/me/backups", { session, raw: chunk })).status, 503);
    const made = await call(e, "POST", "/v1/session", { body: { identity: await identity("kick:9"), create: true } });
    assert.equal((await made.json()).error, "storage_full");
  } finally {
    Date.now = realNow;
  }
});

test("a stolen session can't take over: careful actions need a recent sign-in, and sessions don't live forever", async () => {
  const e = env();
  const { session } = await newAccount(e);
  const realNow = Date.now;
  let clock = realNow();
  Date.now = () => clock;
  try {
    clock += (RECENT_SIGN_IN + 60) * 1000;
    const link = await call(e, "POST", "/v1/me/links", { session, body: { identity: await identity("kick:66") } });
    assert.equal((await link.json()).error, "sign_in_again");
    assert.equal((await call(e, "POST", "/v1/me/recovery-codes", { session, body: {} })).status, 401);
    assert.equal((await call(e, "DELETE", "/v1/me", { session, body: {} })).status, 401);
    assert.equal((await call(e, "POST", "/v1/me/two-step/setup", { session, body: {} })).status, 401);
    // a fresh sign-in allows them again
    const fresh = await (await call(e, "POST", "/v1/session", { body: { identity: await identity() } })).json();
    assert.equal((await call(e, "POST", "/v1/me/recovery-codes", { session: fresh.session, body: {} })).status, 200);
    // renewals keep the first sign-in's time, so after 90 days the session is gone
    let kept = fresh.session;
    for (let day = 25; day <= 75; day += 25) {
      clock += 25 * 86400 * 1000;
      const renewed = await (await call(e, "GET", "/v1/me", { session: kept })).json();
      if (renewed.session) kept = renewed.session;
    }
    assert.notEqual(kept, fresh.session);
    clock += 16 * 86400 * 1000; // day 91 after the real sign-in
    assert.equal((await call(e, "GET", "/v1/me", { session: kept })).status, 401);
  } finally {
    Date.now = realNow;
  }
});

test("ten wrong two-step codes lock it for an hour", async () => {
  const e = env();
  const { session } = await newAccount(e);
  const setup = await (await call(e, "POST", "/v1/me/two-step/setup", { session, body: {} })).json();
  const step = Math.floor(Date.now() / 30000);
  await call(e, "POST", "/v1/me/two-step/confirm", { session, body: { code: await codeAt(setup.secret, step) } });
  let last;
  for (let tries = 0; tries < 10; tries += 1) {
    last = await call(e, "POST", "/v1/session", { body: { identity: await identity(), code: "123456" } });
  }
  assert.equal((await last.json()).error, "locked");
  const right = await codeAt(setup.secret, step + 1);
  const locked = await call(e, "POST", "/v1/session", { body: { identity: await identity(), code: right } });
  assert.equal(locked.status, 429);
});

test("two-step: set up, confirm, sign-in needs a code, a code works once, a recovery code works once", async () => {
  const e = env();
  const { session } = await newAccount(e);
  const setup = await (await call(e, "POST", "/v1/me/two-step/setup", { session, body: {} })).json();
  assert.match(setup.otpauth, /^otpauth:\/\/totp\/SprigCast/);
  const step = Math.floor(Date.now() / 30000);
  assert.equal((await call(e, "POST", "/v1/me/two-step/confirm", { session, body: { code: "000000" } })).status, 401);
  const confirmed = await call(e, "POST", "/v1/me/two-step/confirm", { session, body: { code: await codeAt(setup.secret, step) } });
  const turnedOn = await confirmed.json();
  assert.equal(turnedOn.recovery_codes.length, 10);
  assert.equal((await call(e, "GET", "/v1/me", { session })).status, 401); // the old session ended
  const fresh = turnedOn.session;
  const noCode = await call(e, "POST", "/v1/session", { body: { identity: await identity() } });
  assert.equal((await noCode.json()).error, "code_needed");
  const used = await codeAt(setup.secret, step);
  assert.equal((await call(e, "POST", "/v1/session", { body: { identity: await identity(), code: used } })).status, 401);
  const next = await codeAt(setup.secret, step + 1);
  assert.equal((await call(e, "POST", "/v1/session", { body: { identity: await identity(), code: next } })).status, 200);
  const recovery = turnedOn.recovery_codes[0].toLowerCase().replace(/-/g, " ");
  assert.equal((await call(e, "POST", "/v1/session", { body: { identity: await identity(), code: recovery } })).status, 200);
  assert.equal((await call(e, "POST", "/v1/session", { body: { identity: await identity(), code: recovery } })).status, 401);
  const me = await (await call(e, "GET", "/v1/me", { session: fresh })).json();
  assert.equal(me.two_step, true);
  assert.equal(me.recovery_codes_left, 9);
  assert.equal((await call(e, "DELETE", "/v1/me", { session: fresh, body: {} })).status, 401);
});

test("account recovery: a recovery code plus a brand-new sign-in gets back in and links it", async () => {
  const e = env();
  const { session, account } = await newAccount(e);
  const { recovery_codes: codes } = await (await call(e, "POST", "/v1/me/recovery-codes", { session, body: {} })).json();
  assert.equal(codes.length, 10);
  const lost = await call(e, "POST", "/v1/recover", { body: { identity: await identity("kick:555"), code: "AAAA-BBBB-CCCC-DDDD" } });
  assert.equal(lost.status, 401);
  const back = await call(e, "POST", "/v1/recover", { body: { identity: await identity("kick:555"), code: codes[3] } });
  assert.equal(back.status, 200);
  const body = await back.json();
  assert.equal(body.account.id, account.id);
  assert.equal(body.account.links.length, 2);
  assert.equal((await call(e, "POST", "/v1/recover", { body: { identity: await identity("kick:556"), code: codes[3] } })).status, 401);
});

test("sign out everywhere ends every session", async () => {
  const e = env();
  const { session } = await newAccount(e);
  assert.equal((await call(e, "POST", "/v1/me/sign-out-everywhere", { session, body: {} })).status, 200);
  assert.equal((await call(e, "GET", "/v1/me", { session })).status, 401);
});

test("export opens everything; delete removes every row", async () => {
  const e = env();
  const { session } = await newAccount(e);
  await call(e, "PUT", "/v1/me/picture", { session, raw: PNG });
  await call(e, "PUT", "/v1/me/backups", { session, raw: gzipSync("layout") });
  const exported = await (await call(e, "GET", "/v1/me/export", { session })).json();
  assert.equal(exported.links[0].id, "4242");
  assert.equal(exported.uploaded_picture.download, "/v1/me/picture");
  assert.equal(exported.backups.length, 1);
  assert.equal(exported.backups[0].download, `/v1/me/backups/${exported.backups[0].id}`);
  assert.equal((await call(e, "DELETE", "/v1/me", { session, body: {} })).status, 200);
  for (const table of ["accounts", "links", "pictures", "backups", "recovery"]) {
    assert.equal(e.DB.raw.prepare(`SELECT COUNT(*) AS n FROM ${table}`).get().n, 0, table);
  }
  assert.equal((await call(e, "GET", "/v1/me", { session })).status, 401);
});

test("names and pictures not refreshed in 30 days are wiped; the link stays", async () => {
  const e = env();
  const { session } = await newAccount(e);
  await wipeStaleShown(e, Math.floor(Date.now() / 1000) + 31 * 86400);
  e.DB.raw.prepare("UPDATE links SET refreshed = 0").run();
  await wipeStaleShown(e);
  const me = await (await call(e, "GET", "/v1/me", { session })).json();
  assert.equal(me.links.length, 1);
  assert.equal(me.links[0].name, "");
  assert.equal(me.picture.kind, "none");
  const signIn = await call(e, "POST", "/v1/session", { body: { identity: await identity() } });
  assert.equal((await signIn.json()).account.links[0].name, "Suraruisuh");
});

test("not set up answers 503 and an error never echoes details", async () => {
  const response = await call({ DB: fakeD1() }, "POST", "/v1/session", { body: {} });
  assert.equal(response.status, 503);
  const e = env();
  e.DATA_KEY = "short";
  const broken = await call(e, "POST", "/v1/session", { body: { identity: await identity(), create: true } });
  assert.equal(broken.status, 500);
  assert.deepEqual(await broken.json(), { error: "busy" });
});

test("accounts unused for 2 years are deleted by the daily job", async () => {
  const e = env();
  await newAccount(e, "twitch:1");
  await newAccount(e, "twitch:2");
  e.DB.raw.prepare("UPDATE accounts SET seen_day = 1 WHERE rowid = 1").run();
  await deleteUnused(e);
  assert.equal(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM accounts").get().n, 1);
  assert.equal(e.DB.raw.prepare("SELECT COUNT(*) AS n FROM links").get().n, 1);
});
