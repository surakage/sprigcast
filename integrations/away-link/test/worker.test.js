import assert from "node:assert/strict";
import { generateKeyPairSync } from "node:crypto";
import { test } from "node:test";

import { forgetTokens, pushReady } from "../push.js";
import worker, {
  ALERT_GAP_MS, AwayRoom, CHECK_MS, GRACE_MS, MAX_BINARY, MAX_PHONES, RENEW_MS, ROOM_LIFE_MS, STALE_MS, sha256hex,
} from "../worker.js";

// Workers' globals, small enough for these tests ----------------------------------------------------------

class FakeSocket {
  constructor() {
    this.sent = [];
    this.closed = null;
    this.tags = [];
    this.attachment = null;
    this.pinged = null;
  }
  send(data) {
    if (this.closed) throw new Error("closed");
    this.sent.push(typeof data === "string" ? JSON.parse(data) : data);
  }
  close(code, why) {
    this.closed ||= { code, why };
  }
  serializeAttachment(value) {
    this.attachment = structuredClone(value);
  }
  deserializeAttachment() {
    return this.attachment;
  }
  last() {
    return this.sent[this.sent.length - 1];
  }
}

globalThis.WebSocketPair = class {
  constructor() {
    this[0] = new FakeSocket();
    this[1] = new FakeSocket();
  }
};

const RealResponse = globalThis.Response;
globalThis.Response = class extends RealResponse {
  constructor(body, init = {}) {
    super(body, init.status === 101 ? { ...init, status: 200 } : init);
    if (init.status === 101) {
      Object.defineProperty(this, "status", { value: 101 });
      this.webSocket = init.webSocket;
    }
  }
};

const clock = { at: 1_800_000_000_000 };
Date.now = () => clock.at;

function fakeCtx() {
  const store = new Map();
  const sockets = [];
  let alarm = null;
  let writes = 0;
  return {
    store,
    sockets,
    get alarmAt() {
      return alarm;
    },
    get writes() {
      return writes;
    },
    acceptWebSocket(socket, tags = []) {
      socket.tags = tags;
      sockets.push(socket);
    },
    getWebSockets: (tag) => sockets.filter((s) => !s.closed && (!tag || s.tags.includes(tag))),
    getWebSocketAutoResponseTimestamp: (socket) => socket.pinged,
    setWebSocketAutoResponse() {},
    storage: {
      get: async (key) => structuredClone(store.get(key)),
      put: async (key, value) => {
        writes += 1;
        if (typeof key === "object") for (const [k, v] of Object.entries(key)) store.set(k, v);
        else store.set(key, value);
      },
      delete: async (key) => {
        writes += 1;
        store.delete(key);
      },
      deleteAll: async () => store.clear(),
      setAlarm: async (at) => {
        alarm = at;
      },
      deleteAlarm: async () => {
        alarm = null;
      },
    },
  };
}

/** A Worker env whose ROOMS reach real AwayRoom objects, one per name, that see the same env (its secrets). */
function makeEnv(more = {}) {
  const rooms = new Map();
  const env = {
    rooms,
    LIMITER: { limit: async () => ({ success: true }) },
    ROOMS: {
      idFromName: (name) => name,
      get(name) {
        if (!rooms.has(name)) {
          const ctx = fakeCtx();
          rooms.set(name, { ctx, room: new AwayRoom(ctx, env) });
        }
        const slot = rooms.get(name);
        return { fetch: (request) => slot.room.fetch(request) };
      },
    },
    ...more,
  };
  return env;
}

const BASE = "https://away.slothbloom.com";
const ROOM = "ab".repeat(32);
const PC_TOKEN = "pc-token-".padEnd(43, "x");
const PHONE_TOKEN = "phone-token-".padEnd(43, "y");

async function make(env, { token = PC_TOKEN, phoneToken = PHONE_TOKEN, room = ROOM } = {}) {
  return worker.fetch(new Request(`${BASE}/v1/rooms/${room}`, {
    method: "PUT",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify({ pc_hash: await sha256hex(token), phone_hash: await sha256hex(phoneToken) }),
  }), env);
}

async function join(env, role, token = role === "pc" ? PC_TOKEN : PHONE_TOKEN, room = ROOM) {
  return worker.fetch(new Request(`${BASE}/v1/rooms/${room}/${role}`, {
    headers: { upgrade: "websocket", authorization: `Bearer ${token}` },
  }), env);
}

function serverSide(env, room = ROOM) {
  return env.rooms.get(room).ctx.sockets;
}

function room(env, name = ROOM) {
  return env.rooms.get(name);
}

async function linked(more = {}) {
  const env = makeEnv(more);
  assert.equal((await make(env)).status, 201);
  assert.equal((await join(env, "pc")).status, 101);
  const pc = serverSide(env).at(-1);
  assert.equal((await join(env, "phone")).status, 101);
  const phone = serverSide(env).at(-1);
  return { env, pc, phone, r: room(env) };
}

// The tests -----------------------------------------------------------------------------------------------------

test("health, and only well-formed rooms", async () => {
  const env = makeEnv();
  const health = await worker.fetch(new Request(`${BASE}/v1/health`), env);
  assert.deepEqual(await health.json(), { ok: true, push: { fcm: false, apns: false, apns_sandbox: false } });
  assert.equal((await worker.fetch(new Request(`${BASE}/v1/rooms/short`), env)).status, 400);
  assert.equal((await worker.fetch(new Request(`${BASE}/nope`), env)).status, 404);
  assert.equal((await worker.fetch(new Request(`${BASE}/v1/rooms/${ROOM}/pc`), env)).status, 426);
});

test("a room is made by the PC's token, kept only as hashes, and can't be taken by another PC", async () => {
  const env = makeEnv();
  assert.equal((await make(env)).status, 201);
  const kept = [...room(env).ctx.store.values()].map(String).join(" ");
  assert.ok(!kept.includes(PC_TOKEN) && !kept.includes(PHONE_TOKEN));
  assert.equal((await make(env)).status, 200); // the same PC again renews
  assert.equal((await make(env, { token: "another-pc".padEnd(43, "z") })).status, 409);
  // a token that doesn't match its own hash
  const bad = await worker.fetch(new Request(`${BASE}/v1/rooms/${ROOM}`, {
    method: "PUT", headers: { authorization: `Bearer ${PC_TOKEN}` },
    body: JSON.stringify({ pc_hash: "0".repeat(64), phone_hash: "1".repeat(64) }),
  }), env);
  assert.equal(bad.status, 400);
});

test("each side joins only with its own token; each hears the other is there", async () => {
  const env = makeEnv();
  await make(env);
  assert.equal((await join(env, "pc", PHONE_TOKEN)).status, 403);
  assert.equal((await join(env, "phone", PC_TOKEN)).status, 403);
  assert.equal((await join(env, "phone", "x".repeat(10))).status, 403);
  assert.equal((await join(env, "pc", PC_TOKEN, "cd".repeat(32))).status, 404); // no room there
  await join(env, "pc");
  const pc = serverSide(env).at(-1);
  assert.deepEqual(pc.last(), { t: "hello", phones: 0 });
  await join(env, "phone");
  const phone = serverSide(env).at(-1);
  assert.deepEqual(phone.last(), { t: "hello", pc: true });
  assert.deepEqual(pc.last(), { t: "phones", n: 1 });
  await room(env).room.webSocketClose(phone);
  assert.deepEqual(pc.last(), { t: "phones", n: 0 });
});

test("sealed frames go straight across, never kept; too big closes", async () => {
  const { pc, phone, r } = await linked();
  const writes = r.ctx.writes;
  const frame = new Uint8Array(35 * 1024).fill(7).buffer;
  await r.room.webSocketMessage(pc, frame);
  assert.equal(phone.last(), frame);
  const back = new Uint8Array(40).buffer;
  await r.room.webSocketMessage(phone, back);
  assert.equal(pc.last(), back);
  assert.equal(r.ctx.writes, writes, "no storage for relayed frames");
  await r.room.webSocketMessage(pc, new Uint8Array(MAX_BINARY + 1).buffer);
  assert.equal(pc.closed.code, 1009);
});

test("speed caps drop frames past the burst", async () => {
  const { pc, phone, r } = await linked();
  const before = pc.sent.length;
  for (let i = 0; i < 40; i++) await r.room.webSocketMessage(phone, new Uint8Array(10).buffer);
  assert.equal(pc.sent.length - before, 20, "phone: 10 a second, burst 20");
  clock.at += 1000;
  await r.room.webSocketMessage(phone, new Uint8Array(10).buffer);
  assert.equal(pc.sent.length - before, 21);
});

test("at most two phone sockets: a third replaces the oldest; a new PC socket replaces the old one", async () => {
  const { env, pc, phone } = await linked();
  await join(env, "phone");
  await join(env, "phone");
  assert.equal(phone.closed.code, 4001);
  assert.equal(room(env).ctx.getWebSockets("phone").length, MAX_PHONES);
  await join(env, "pc");
  assert.equal(pc.closed.code, 4001);
});

test("alerts: only while the phone is closed, one per kind every 5 minutes, sealed note passed on as is", async () => {
  const sent = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    sent.push({ url: String(url), init });
    if (String(url).includes("oauth2")) return new RealResponse(JSON.stringify({ access_token: "ya29.t" }));
    return new RealResponse("{}");
  };
  try {
    forgetTokens();
    const { privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
    const env = makeEnv({ FCM_SERVICE_ACCOUNT: JSON.stringify({ client_email: "relay@x.iam.gserviceaccount.com",
      project_id: "sprigcast-test", private_key: privateKey.export({ type: "pkcs8", format: "pem" }) }) });
    assert.equal(pushReady(env).fcm, true);
    await make(env);
    await join(env, "pc");
    const pc = serverSide(env).at(-1);
    await join(env, "phone");
    const phone = serverSide(env).at(-1);
    const r = room(env);
    await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", fcm: "f".repeat(40) }));
    assert.equal(await r.room.alert("frames", "c2VhbGVk"), "phone_open");
    await r.room.webSocketClose(phone);
    assert.equal(await r.room.alert("nope", "c2VhbGVk"), "bad_kind");
    assert.equal(await r.room.alert("frames", "not base64!"), "bad_note");
    await r.room.webSocketMessage(pc, JSON.stringify({ t: "alert", kind: "frames", note: "c2VhbGVk" }));
    const push = sent.find((s) => s.url.includes("fcm.googleapis.com"));
    assert.ok(push, "sent to Firebase");
    assert.ok(push.url.includes("/projects/sprigcast-test/"));
    const body = JSON.parse(push.init.body);
    assert.deepEqual(body.message.data, { k: "frames", n: "c2VhbGVk" });
    assert.equal(body.message.token, "f".repeat(40));
    assert.equal(await r.room.alert("frames", "c2VhbGVk"), "too_soon");
    clock.at += ALERT_GAP_MS;
    assert.equal(await r.room.alert("frames", "c2VhbGVk"), "sent");
    assert.equal(sent.filter((s) => s.url.includes("oauth2")).length, 1, "Google sign-in token reused");
  } finally {
    globalThis.fetch = realFetch;
  }
});

test("a token Firebase no longer knows is forgotten", async () => {
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url) => (String(url).includes("oauth2")
    ? new RealResponse(JSON.stringify({ access_token: "ya29.t" })) : new RealResponse("{}", { status: 404 }));
  try {
    forgetTokens();
    const { privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
    const env = makeEnv({ FCM_SERVICE_ACCOUNT: JSON.stringify({ client_email: "a@b", project_id: "p",
      private_key: privateKey.export({ type: "pkcs8", format: "pem" }) }) });
    await make(env);
    await join(env, "phone");
    const phone = serverSide(env).at(-1);
    const r = room(env);
    await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", fcm: "g".repeat(40) }));
    await r.room.webSocketClose(phone);
    assert.equal(await r.room.alert("platform"), "gone");
    assert.equal(r.ctx.store.get("push"), undefined);
  } finally {
    globalThis.fetch = realFetch;
  }
});

test("Apple straight: an ES256 token and the app's topic", async () => {
  const sent = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    sent.push({ url: String(url), init });
    return new RealResponse("");
  };
  try {
    forgetTokens();
    const { privateKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
    // as piped in from PowerShell: a line break at the end of each
    const env = makeEnv({ APNS_KEY: privateKey.export({ type: "pkcs8", format: "pem" }), APNS_KEY_ID: "KEY1234567\r\n",
      APNS_TEAM_ID: "TEAM123456\r\n", APNS_TOPIC: "com.slothbloom.sprigcastCompanion" });
    await make(env);
    await join(env, "phone");
    const phone = serverSide(env).at(-1);
    const r = room(env);
    await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", apns: "AB".repeat(32), sandbox: true }));
    await r.room.webSocketClose(phone);
    assert.equal(await r.room.alert("recording", "bm90ZQ"), "sent");
    assert.equal(sent[0].url, `https://api.sandbox.push.apple.com/3/device/${"ab".repeat(32)}`);
    assert.equal(sent[0].init.headers["apns-topic"], "com.slothbloom.sprigcastCompanion");
    assert.match(sent[0].init.headers.authorization, /^bearer [\w-]+\.[\w-]+\.[\w-]+$/);
    const [head, claims] = sent[0].init.headers.authorization.slice(7).split(".").slice(0, 2)
      .map((part) => JSON.parse(Buffer.from(part, "base64url").toString()));
    assert.equal(head.kid, "KEY1234567");
    assert.equal(claims.iss, "TEAM123456");
    const body = JSON.parse(sent[0].init.body);
    assert.equal(body.n, "bm90ZQ");
    assert.equal(body.aps.alert.body, "SprigCast alert", "no words in the clear");
  } finally {
    globalThis.fetch = realFetch;
  }
});

test("PC offline: a closed PC while live gets one notification after the grace; back in time gets none", async () => {
  const realFetch = globalThis.fetch;
  const sent = [];
  globalThis.fetch = async (url) => {
    sent.push(String(url));
    return new RealResponse("");
  };
  try {
    forgetTokens();
    const { privateKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
    const { env, pc, phone, r } = await linked({ APNS_KEY: privateKey.export({ type: "pkcs8", format: "pem" }),
      APNS_KEY_ID: "K", APNS_TEAM_ID: "T", APNS_TOPIC: "t" });
    await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", apns: "cd".repeat(32) }));
    await r.room.webSocketMessage(pc, JSON.stringify({ t: "live", on: true }));
    await r.room.webSocketClose(phone); // the phone app is in the background
    // the PC drops and comes back inside the grace: nothing
    await r.room.webSocketClose(pc);
    assert.equal(r.ctx.alarmAt, clock.at + GRACE_MS);
    await join(env, "pc");
    const pc2 = serverSide(env).at(-1);
    clock.at += GRACE_MS;
    await r.room.alarm();
    assert.equal(sent.length, 0);
    assert.equal(r.ctx.alarmAt, clock.at + CHECK_MS, "still checking its pings");
    // now it goes for good
    await r.room.webSocketClose(pc2);
    clock.at += GRACE_MS;
    await r.room.alarm();
    assert.equal(sent.length, 1);
    assert.equal(r.ctx.store.get("live"), false, "one per stream");
    assert.equal(r.ctx.alarmAt, r.ctx.store.get("until"), "then only the room's end");
  } finally {
    globalThis.fetch = realFetch;
  }
});

test("PC offline without a close: no pings for 150 s is the same as gone", async () => {
  const { pc, phone, r } = await linked();
  await r.room.webSocketMessage(pc, JSON.stringify({ t: "live", on: true }));
  pc.pinged = new Date(clock.at);
  clock.at += CHECK_MS;
  await r.room.alarm();
  assert.equal(pc.closed, null, "pinging: fine");
  clock.at += STALE_MS;
  await r.room.alarm();
  assert.equal(pc.closed.code, 4002);
  assert.deepEqual(phone.last(), { t: "pc", on: false });
  assert.equal(r.ctx.alarmAt, clock.at + GRACE_MS);
});

test("not live: the PC leaving sends nothing; the room ends 14 days after its PC was last on it", async () => {
  const { env, pc, r } = await linked();
  await r.room.webSocketClose(pc);
  clock.at += GRACE_MS;
  await r.room.alarm();
  assert.equal(r.ctx.alarmAt, r.ctx.store.get("until"));
  clock.at += ROOM_LIFE_MS;
  await r.room.alarm();
  assert.equal(r.ctx.store.size, 0);
  assert.equal((await join(env, "phone")).status, 404);
});

test("renewal is written at most once an hour", async () => {
  const { env, r } = await linked();
  const until = r.ctx.store.get("until");
  clock.at += 1000;
  await join(env, "pc");
  assert.equal(r.ctx.store.get("until"), until);
  clock.at += RENEW_MS;
  await join(env, "pc");
  assert.ok(r.ctx.store.get("until") > until);
});

test("the PC can drop its room (phone removed); the phone can't", async () => {
  const { env, phone, r } = await linked();
  const drop = (token) => worker.fetch(new Request(`${BASE}/v1/rooms/${ROOM}`, {
    method: "DELETE", headers: { authorization: `Bearer ${token}` } }), env);
  assert.equal((await drop(PHONE_TOKEN)).status, 403);
  assert.equal((await drop(PC_TOKEN)).status, 200);
  assert.equal(phone.closed.code, 4004);
  assert.equal(r.ctx.store.size, 0);
});

test("the phone's notification token: checked, written only on a change, removable", async () => {
  const { phone, r } = await linked();
  await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", fcm: "short" }));
  assert.equal(r.ctx.store.get("push"), undefined);
  await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", fcm: "h".repeat(30), ios: true }));
  const writes = r.ctx.writes;
  clock.at += 1000;
  await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", fcm: "h".repeat(30), ios: true }));
  assert.equal(r.ctx.writes, writes);
  assert.deepEqual(r.ctx.store.get("push"), { fcm: "h".repeat(30), ios: true });
  clock.at += 1000;
  await r.room.webSocketMessage(phone, JSON.stringify({ t: "push" }));
  assert.equal(r.ctx.store.get("push"), undefined);
});

test("the PC's Phone Alerts settings: PC Offline can be off, and 'same kind again' replaces 5 minutes", async () => {
  const { pc, phone, r } = await linked();
  await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", apns: "ef".repeat(32) }));
  await r.room.webSocketClose(phone);
  await r.room.webSocketMessage(pc, JSON.stringify({ t: "alerts", pc_offline: false, again_s: 5 }));
  assert.deepEqual(r.ctx.store.get("alerts"), { pc_offline: false, again_s: 60 }, "clamped to 60..3600");
  const writes = r.ctx.writes;
  clock.at += 1000;
  await r.room.webSocketMessage(pc, JSON.stringify({ t: "alerts", pc_offline: false, again_s: 60 }));
  assert.equal(r.ctx.writes, writes, "no write without a change");
  assert.equal(await r.room.alert("pc_offline"), "off");
  r.ctx.store.set("sent:frames", clock.at);
  clock.at += 60 * 1000;
  assert.notEqual(await r.room.alert("frames", "bm90ZQ"), "too_soon", "60 s later is allowed");
  await r.room.webSocketMessage(pc, JSON.stringify({ t: "alerts", pc_offline: true, again_s: 99999 }));
  assert.deepEqual(r.ctx.store.get("alerts"), { pc_offline: true, again_s: 3600 });
  // the PC can't send PC Offline itself
  r.ctx.store.delete("sent:pc_offline");
  await r.room.webSocketMessage(pc, JSON.stringify({ t: "alert", kind: "pc_offline" }));
  assert.equal(r.ctx.store.get("sent:pc_offline"), undefined);
});

test("Needs You goes out for each item (a 5 s floor only); Apple's key faults keep the phone's token", async () => {
  const realFetch = globalThis.fetch;
  let answer = { status: 200, body: "" };
  const urls = [];
  globalThis.fetch = async (url) => {
    urls.push(String(url));
    return new RealResponse(answer.body, { status: answer.status });
  };
  try {
    forgetTokens();
    const { privateKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
    const sandbox = generateKeyPairSync("ec", { namedCurve: "P-256" }).privateKey;
    const env = makeEnv({ APNS_KEY: privateKey.export({ type: "pkcs8", format: "pem" }), APNS_KEY_ID: "PROD",
      APNS_KEY_SANDBOX: sandbox.export({ type: "pkcs8", format: "pem" }), APNS_KEY_ID_SANDBOX: "SBOX",
      APNS_TEAM_ID: "T", APNS_TOPIC: "t" });
    assert.deepEqual(pushReady(env), { fcm: false, apns: true, apns_sandbox: true });
    await make(env);
    await join(env, "phone");
    const phone = serverSide(env).at(-1);
    const r = room(env);
    await r.room.webSocketMessage(phone, JSON.stringify({ t: "push", apns: "aa".repeat(32), sandbox: true }));
    await r.room.webSocketClose(phone);
    assert.equal(await r.room.alert("needs", "b25l"), "sent");
    assert.equal(await r.room.alert("needs", "dHdv"), "too_soon");
    clock.at += 5000;
    answer = { status: 403, body: JSON.stringify({ reason: "BadEnvironmentKeyInToken" }) };
    assert.equal(await r.room.alert("needs", "dHdv"), "failed");
    assert.ok(r.ctx.store.get("push"), "our key's fault: the phone's token stays");
    assert.ok(urls.every((u) => u.includes("api.sandbox.push.apple.com")));
    clock.at += 5000;
    answer = { status: 400, body: JSON.stringify({ reason: "BadDeviceToken" }) };
    assert.equal(await r.room.alert("needs", "dGhyZWU"), "gone");
    assert.equal(r.ctx.store.get("push"), undefined);
  } finally {
    globalThis.fetch = realFetch;
  }
});
