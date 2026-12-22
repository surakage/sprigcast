import assert from "node:assert/strict";
import { test } from "node:test";

import worker, { Room, sameKey, sha256hex, shared } from "../worker.js";

const { FAILED, GUEST_PAGE, HOST_PAGE, MAX_MESSAGE, ROOM_LIFE_MS, PHONE_LIFE_MS, RENEW_MS, PHONE_GONE_WHY, STUN } = shared();

// Workers' globals, small enough for these tests ----------------------------------------------------------

class FakeSocket {
  constructor() {
    this.sent = [];
    this.closed = null;
    this.tags = [];
    this.attachment = null;
  }
  accept() {}
  send(text) {
    if (this.closed) throw new Error("closed");
    this.sent.push(JSON.parse(text));
  }
  close(code, why) {
    this.closed = { code, why };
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

function fakeCtx() {
  const store = new Map();
  let alarm = null;
  const sockets = [];
  return {
    sockets,
    store,
    get alarmAt() {
      return alarm;
    },
    acceptWebSocket(socket, tags = []) {
      socket.tags = tags;
      sockets.push(socket);
    },
    getWebSockets: (tag) => sockets.filter((s) => !s.closed && (!tag || s.tags.includes(tag))),
    setWebSocketAutoResponse() {},
    storage: {
      get: async (key) => store.get(key),
      put: async (key, value) => {
        if (typeof key === "object") for (const [k, v] of Object.entries(key)) store.set(k, v);
        else store.set(key, value);
      },
      deleteAll: async () => store.clear(),
      getAlarm: async () => alarm,
      setAlarm: async (at) => {
        alarm = at;
      },
      deleteAlarm: async () => {
        alarm = null;
      },
    },
  };
}

/** A Worker env whose ROOMS reach real Room objects, one per name. */
function fakeEnv(limit = true) {
  const rooms = new Map();
  return {
    rooms,
    LIMITER: { limit: async () => ({ success: limit }) },
    ROOMS: {
      idFromName: (name) => name,
      get(name) {
        if (!rooms.has(name)) rooms.set(name, new Room(fakeCtx(), {}));
        const room = rooms.get(name);
        return { fetch: (request) => room.fetch(request) };
      },
    },
  };
}

const BASE = "https://guest.slothbloom.com";

async function makeRoom(env) {
  const reply = await worker.fetch(new Request(`${BASE}/v1/rooms`, { method: "POST" }), env);
  assert.equal(reply.status, 200);
  return reply.json();
}

async function join(env, room, role) {
  const reply = await worker.fetch(new Request(`${BASE}/v1/room/${room}?role=${role}`,
    { headers: { upgrade: "websocket" } }), env);
  assert.equal(reply.status, 101);
  const object = env.rooms.get(room);
  const server = object ? object.ctx.sockets[object.ctx.sockets.length - 1] : null;
  return { reply, object, server };
}

async function say(object, socket, data) {
  await object.webSocketMessage(socket, typeof data === "string" ? data : JSON.stringify(data));
}

// Tests ----------------------------------------------------------------------------------------------------

test("a new room gives a guest link and a host link with the key only in the fragment", async () => {
  const env = fakeEnv();
  const made = await makeRoom(env);
  assert.match(made.room, /^[A-Za-z0-9_-]{16}$/);
  assert.equal(made.key.length, 32);
  assert.equal(made.guest_url, `${BASE}/g/${made.room}`);
  assert.equal(made.host_url, `${BASE}/h#${made.room}.${made.key}`);
  assert.ok(!made.guest_url.includes(made.key));
  assert.equal(made.stun, STUN);
  const object = env.rooms.get(made.room);
  assert.equal(object.ctx.alarmAt > Date.now() + ROOM_LIFE_MS - 5000, true);
});

test("new rooms are rate limited and need POST", async () => {
  const env = fakeEnv(false);
  assert.equal((await worker.fetch(new Request(`${BASE}/v1/rooms`, { method: "POST" }), env)).status, 429);
  assert.equal((await worker.fetch(new Request(`${BASE}/v1/rooms`), fakeEnv())).status, 405);
});

test("host proves the key, then guest and host both hear ready and pass offer, answer and ice", async () => {
  const env = fakeEnv();
  const { room, key } = await makeRoom(env);
  const host = await join(env, room, "host");
  const object = host.object;
  assert.equal(host.server.sent.length, 0); // nothing until the key
  await say(object, host.server, { type: "key", key });
  assert.equal(host.server.last().type, "hello");

  const guest = await join(env, room, "guest");
  assert.equal(guest.server.sent[0].type, "hello");
  assert.equal(guest.server.last().type, "ready");
  assert.equal(host.server.last().type, "ready");

  await say(object, guest.server, { type: "name", name: "Moss <b>" });
  assert.deepEqual(host.server.last(), { type: "name", name: "Moss b" });

  await say(object, guest.server, { type: "offer", sdp: { type: "offer", sdp: "v=0" } });
  assert.equal(host.server.last().type, "offer");
  await say(object, host.server, { type: "answer", sdp: { type: "answer", sdp: "v=0" } });
  assert.equal(guest.server.last().type, "answer");
  await say(object, guest.server, { type: "ice", candidate: { candidate: "c" } });
  assert.equal(host.server.last().type, "ice");
  await say(object, guest.server, { type: "secret", x: 1 }); // anything else is dropped
  assert.equal(host.server.last().type, "ice");
});

test("a wrong host key is shut out and hears nothing", async () => {
  const env = fakeEnv();
  const { room } = await makeRoom(env);
  const host = await join(env, room, "host");
  await say(host.object, host.server, { type: "key", key: "x".repeat(32) });
  assert.equal(host.server.closed.code, 4403);
  const guest = await join(env, room, "guest");
  assert.equal(guest.server.last().type, "hello"); // no ready: no real host here
  await say(host.object, guest.server, { type: "offer", sdp: {} });
  assert.equal(host.server.sent.length, 1);
});

test("an unproven host can't relay", async () => {
  const env = fakeEnv();
  const { room } = await makeRoom(env);
  const host = await join(env, room, "host");
  const guest = await join(env, room, "guest");
  await say(host.object, host.server, { type: "answer", sdp: {} });
  assert.equal(guest.server.sent.filter((m) => m.type === "answer").length, 0);
  assert.equal(host.server.closed.code, 4403);
});

test("only one guest at a time", async () => {
  const env = fakeEnv();
  const { room } = await makeRoom(env);
  await join(env, room, "guest");
  const second = await join(env, room, "guest");
  const client = second.reply.webSocket;
  assert.equal(client, second.reply.webSocket);
  assert.equal(env.rooms.get(room).ctx.getWebSockets("guest").length, 1);
});

test("a guest leaving tells the host and marks the room left", async () => {
  const env = fakeEnv();
  const { room, key } = await makeRoom(env);
  const host = await join(env, room, "host");
  await say(host.object, host.server, { type: "key", key });
  const guest = await join(env, room, "guest");
  guest.server.close(1001, "gone");
  await host.object.webSocketClose(guest.server);
  assert.deepEqual(host.server.last(), { type: "left", who: "guest" });
  assert.equal(host.object.ctx.store.get("state"), "left");
});

test("state needs the key, and the host's call state shows there", async () => {
  const env = fakeEnv();
  const { room, key } = await makeRoom(env);
  const host = await join(env, room, "host");
  await say(host.object, host.server, { type: "key", key });
  await say(host.object, host.server, { type: "state", state: "failed" });
  await say(host.object, host.server, { type: "state", state: "nonsense" });
  const wrong = await worker.fetch(new Request(`${BASE}/v1/rooms/${room}`, { headers: { "x-host-key": "nope" } }), env);
  assert.equal(wrong.status, 403);
  const right = await worker.fetch(new Request(`${BASE}/v1/rooms/${room}`, { headers: { "x-host-key": key } }), env);
  const state = await right.json();
  assert.equal(state.state, "failed");
  assert.equal(state.here, false);
  assert.ok(state.ends_in_s > ROOM_LIFE_MS / 1000 - 10);
});

test("ending a room closes everyone and forgets it; the link then says it ended", async () => {
  const env = fakeEnv();
  const { room, key } = await makeRoom(env);
  const guest = await join(env, room, "guest");
  const ended = await worker.fetch(new Request(`${BASE}/v1/rooms/${room}`,
    { method: "DELETE", headers: { "x-host-key": key } }), env);
  assert.equal(ended.status, 200);
  assert.equal(guest.server.last().type, "ended");
  assert.equal(guest.server.closed.code, 4410);
  assert.equal(guest.object.ctx.store.size, 0);
  assert.equal(guest.object.ctx.alarmAt, null);
  const again = await join(env, room, "guest");
  assert.equal(again.reply.webSocket.closed, null); // the client end
  assert.equal(guest.object.ctx.getWebSockets("guest").length, 0); // refused: nothing accepted
});

test("the room runs out after its life", async () => {
  const env = fakeEnv();
  const { room } = await makeRoom(env);
  const guest = await join(env, room, "guest");
  await guest.object.alarm();
  assert.match(guest.server.last().why, /ran out of time/);
  assert.equal(guest.object.ctx.store.size, 0);
});

test("oversized or broken messages are ignored", async () => {
  const env = fakeEnv();
  const { room, key } = await makeRoom(env);
  const host = await join(env, room, "host");
  await say(host.object, host.server, { type: "key", key });
  const guest = await join(env, room, "guest");
  const before = host.server.sent.length;
  await say(host.object, guest.server, JSON.stringify({ type: "offer", sdp: "x".repeat(MAX_MESSAGE) }));
  await say(host.object, guest.server, "{not json");
  assert.equal(host.server.sent.length, before);
});

test("bad room names and plain requests are refused", async () => {
  const env = fakeEnv();
  assert.equal((await worker.fetch(new Request(`${BASE}/v1/room/short?role=guest`), env)).status, 426);
  const bad = await worker.fetch(new Request(`${BASE}/v1/room/short?role=guest`, { headers: { upgrade: "websocket" } }), env);
  assert.equal(bad.status, 101);
  assert.equal((await worker.fetch(new Request(`${BASE}/v1/rooms/short`), env)).status, 404);
  assert.equal((await worker.fetch(new Request(`${BASE}/nope`), env)).status, 404);
});

test("pages: guest page shows the plain failure words and tips, host page shows no words on stream", async () => {
  const env = fakeEnv();
  const guest = await worker.fetch(new Request(`${BASE}/g/abcdefghijklmnop`), env);
  assert.equal(guest.status, 200);
  assert.match(guest.headers.get("content-security-policy"), /connect-src 'self'/);
  const html = await guest.text();
  assert.ok(html.includes(FAILED.replace(/"/g, "")) || html.includes(JSON.stringify(FAILED)));
  assert.ok(html.includes("hotspot"));
  assert.ok(GUEST_PAGE.includes(STUN));
  assert.ok(!/turn:/i.test(GUEST_PAGE + HOST_PAGE)); // free: no TURN relay
  assert.ok(!HOST_PAGE.includes(FAILED));
  assert.equal((await worker.fetch(new Request(`${BASE}/h`), env)).status, 200);
});

test("sameKey", () => {
  assert.equal(sameKey("abc", "abc"), true);
  assert.equal(sameKey("abc", "abd"), false);
  assert.equal(sameKey("", ""), false);
  assert.equal(sameKey("abc", undefined), false);
});

test("co-stream: the guest says what it shares, the state carries it, and leaving clears it", async () => {
  const env = fakeEnv();
  const { room, key } = await makeRoom(env);
  const host = await join(env, room, "host");
  await say(host.object, host.server, { type: "key", key });
  const guest = await join(env, room, "guest");
  await say(host.object, guest.server, { type: "shares", camera: true, mic: true, screen: true });
  await say(host.object, host.server, { type: "shares", camera: false, mic: false, screen: false }); // host can't
  const ask = () => worker.fetch(new Request(`${BASE}/v1/rooms/${room}`, { headers: { "x-host-key": key } }), env);
  let state = await (await ask()).json();
  assert.deepEqual([state.camera, state.mic, state.screen], [true, true, true]);
  await say(host.object, guest.server, { type: "offer", sdp: { type: "offer", sdp: "v=0" }, camera: "c1", screen: "s1" });
  assert.equal(host.server.last().screen, "s1"); // the host page learns which stream is the screen
  guest.server.close(1001, "gone");
  await host.object.webSocketClose(guest.server);
  state = await (await ask()).json();
  assert.deepEqual([state.camera, state.mic, state.screen], [false, false, false]);
});

test("co-stream pages: screen share offered on computers only, capped at 720p30; host splits on .2", () => {
  assert.ok(GUEST_PAGE.includes("getDisplayMedia") && GUEST_PAGE.includes("Also share my screen"));
  assert.match(GUEST_PAGE, /Android\|iPhone/);
  assert.match(GUEST_PAGE, /frameRate: \{ max: 30 \}/);
  assert.ok(HOST_PAGE.includes('parts === "2"') && HOST_PAGE.includes('id="screen"'));
  assert.ok(!/turn:/i.test(GUEST_PAGE + HOST_PAGE));
});

// Asked to join and turning off when idle (user 2026-12-14) ------------------------------------------------

const { IDLE_MS, GONE_MS, IDLE_WHY, REFUSED_WHY } = shared();

async function makeAsking(env) {
  const reply = await worker.fetch(new Request(`${BASE}/v1/rooms?ask=1`, { method: "POST" }), env);
  assert.equal(reply.status, 200);
  const made = await reply.json();
  assert.equal(made.ask, true);
  assert.equal(made.idle_s, IDLE_MS / 1000);
  return made;
}

function hostCall(env, room, key, path, method = "POST") {
  return worker.fetch(new Request(`${BASE}/v1/rooms/${room}${path ? `/${path}` : ""}`,
    { method, headers: { "x-host-key": key } }), env);
}

async function hostOn(env, room, key) {
  const host = await join(env, room, "host");
  await say(host.object, host.server, { type: "key", key });
  return host;
}

test("asking room: a guest only knocks; the streamer sees who and lets them in, then the call starts", async () => {
  const env = fakeEnv();
  const { room, key } = await makeAsking(env);
  const host = await hostOn(env, room, key);
  const guest = await join(env, room, "guest");
  assert.deepEqual(guest.server.sent[0], { type: "hello", stun: STUN, ask: true });
  assert.ok(!host.server.sent.some((m) => m.type === "ready")); // no call before the streamer says so
  await say(host.object, guest.server, { type: "name", name: "Moss" });
  assert.equal(guest.server.last().type, "asking");
  await say(host.object, guest.server, { type: "offer", sdp: {} }); // a knocking guest can't call yet
  assert.ok(!host.server.sent.some((m) => m.type === "offer"));
  let state = await (await hostCall(env, room, key, "", "GET")).json();
  assert.equal(state.state, "asking");
  assert.equal(state.guest, "Moss");
  assert.equal(state.asking, true);
  assert.equal(state.idle_ends_in_s, 0); // someone is here: no idle clock

  assert.equal((await hostCall(env, room, "x".repeat(32), "admit")).status, 403);
  assert.equal((await hostCall(env, room, key, "admit")).status, 200);
  const admitted = guest.server.sent.find((m) => m.type === "admitted");
  assert.ok(admitted && admitted.pass.length >= 20);
  assert.equal(guest.server.last().type, "ready");
  assert.equal(host.server.last().type, "ready");
  await say(host.object, guest.server, { type: "offer", sdp: { type: "offer", sdp: "v=0" } });
  assert.equal(host.server.last().type, "offer");
  state = await (await hostCall(env, room, key, "", "GET")).json();
  assert.equal(state.asking, false);
  assert.equal((await hostCall(env, room, key, "admit")).status, 409); // nobody left asking
});

test("asking room: the guest let in comes back with the pass; someone else knocks again", async () => {
  const env = fakeEnv();
  const { room, key } = await makeAsking(env);
  const host = await hostOn(env, room, key);
  const first = await join(env, room, "guest");
  await hostCall(env, room, key, "admit");
  const { pass } = first.server.sent.find((m) => m.type === "admitted");
  first.server.close(1001, "reload");
  await host.object.webSocketClose(first.server);

  const back = await join(env, room, "guest");
  await say(host.object, back.server, { type: "name", name: "Moss", pass });
  assert.equal(back.server.sent.find((m) => m.type === "admitted").pass, pass);
  assert.equal(back.server.last().type, "ready");
  back.server.close(1001, "gone");
  await host.object.webSocketClose(back.server);

  const other = await join(env, room, "guest");
  await say(host.object, other.server, { type: "name", name: "Stranger", pass: "x".repeat(pass.length) });
  assert.equal(other.server.last().type, "asking");
});

test("asking room: turning a guest away tells them and keeps the link for someone else", async () => {
  const env = fakeEnv();
  const { room, key } = await makeAsking(env);
  const host = await hostOn(env, room, key);
  const guest = await join(env, room, "guest");
  await say(host.object, guest.server, { type: "name", name: "Stranger" });
  const reply = await (await hostCall(env, room, key, "refuse")).json();
  assert.equal(reply.refused, 1);
  assert.deepEqual(guest.server.last(), { type: "error", why: REFUSED_WHY });
  assert.equal(guest.server.closed.code, 4403);
  await host.object.webSocketClose(guest.server);
  assert.ok(!host.server.sent.some((m) => m.type === "left")); // there was no call to leave
  const state = await (await hostCall(env, room, key, "", "GET")).json();
  assert.equal(state.state, "waiting");
  assert.equal(state.guest, "");
  assert.ok(state.idle_ends_in_s > 0); // nobody on it again: the idle clock runs
  assert.equal((await join(env, room, "guest")).object.ctx.getWebSockets("guest").length, 1);
});

test("asking room turns off after IDLE_MS with nobody on it, and tells SprigCast and a late guest why", async () => {
  const env = fakeEnv();
  const { room, key } = await makeAsking(env);
  const object = env.rooms.get(room);
  const made = object.ctx.store.get("made");
  assert.equal(object.ctx.alarmAt, made + IDLE_MS);
  const host = await hostOn(env, room, key);
  const realNow = Date.now;
  try {
    Date.now = () => made + IDLE_MS + 1;
    await object.alarm();
    assert.equal(host.server.last().type, "ended");
    assert.equal(host.server.last().why, IDLE_WHY);
    assert.equal(object.ctx.store.get("key"), undefined);
    assert.equal(object.ctx.alarmAt, made + IDLE_MS + 1 + GONE_MS);
    const gone = await hostCall(env, room, key, "", "GET");
    assert.equal(gone.status, 404);
    assert.deepEqual(await gone.json(), { error: "ended", why: "idle" });
    const late = await join(env, room, "guest");
    assert.equal(late.reply.webSocket.closed, null);
    assert.equal(object.ctx.getWebSockets("guest").length, 0);
    await object.alarm(); // the note on why is forgotten after GONE_MS
    assert.equal(object.ctx.store.size, 0);
  } finally {
    Date.now = realNow;
  }
});

test("asking room never turns off with a guest on it; the clock starts again when they leave", async () => {
  const env = fakeEnv();
  const { room, key } = await makeAsking(env);
  const object = env.rooms.get(room);
  const made = object.ctx.store.get("made");
  const host = await hostOn(env, room, key);
  const guest = await join(env, room, "guest");
  await hostCall(env, room, key, "admit");
  assert.equal(object.ctx.store.get("idle_at"), 0);
  assert.equal(object.ctx.alarmAt, made + ROOM_LIFE_MS); // only the 12-hour end is left
  const realNow = Date.now;
  try {
    Date.now = () => made + IDLE_MS * 5;
    await object.alarm(); // (an alarm that was already on its way)
    assert.equal(object.ctx.store.get("key"), key);
    assert.ok(!host.server.sent.some((m) => m.type === "ended"));
    guest.server.close(1001, "gone");
    await object.webSocketClose(guest.server);
    assert.equal(object.ctx.store.get("idle_at"), made + IDLE_MS * 6);
    assert.equal(object.ctx.alarmAt, made + IDLE_MS * 6);
    Date.now = () => made + IDLE_MS * 6 + 1;
    await object.alarm();
    assert.equal(object.ctx.store.get("gone"), "idle");
  } finally {
    Date.now = realNow;
  }
});

test("older rooms (no ask) let the guest straight in and don't turn off when idle", async () => {
  const env = fakeEnv();
  const { room, key } = await makeRoom(env);
  const object = env.rooms.get(room);
  assert.equal(object.ctx.store.get("ask"), false);
  const host = await hostOn(env, room, key);
  const guest = await join(env, room, "guest");
  assert.equal(guest.server.last().type, "ready");
  assert.equal(host.server.last().type, "ready");
  const state = await (await hostCall(env, room, key, "", "GET")).json();
  assert.equal(state.idle_ends_in_s, undefined);
  assert.equal((await hostCall(env, room, key, "nonsense")).status, 404);
});

test("guest page: asks to be let in, keeps the pass for this link, and can ask again when turned away", () => {
  assert.ok(GUEST_PAGE.includes("Asking the streamer to let you in"));
  assert.ok(GUEST_PAGE.includes("sessionStorage") && GUEST_PAGE.includes("pass: pass()"));
  assert.ok(GUEST_PAGE.includes(JSON.stringify(REFUSED_WHY)) && GUEST_PAGE.includes('again("Ask again")'));
});

test("logs: state says whether SprigCast's page is on the link, the guest's device and how the call went", async () => {
  const env = fakeEnv();
  const { room, key } = await makeAsking(env);
  let state = await (await hostCall(env, room, key, "", "GET")).json();
  assert.equal(state.host, false); // the guest leaf's page hasn't reached the link yet
  const host = await hostOn(env, room, key);
  state = await (await hostCall(env, room, key, "", "GET")).json();
  assert.equal(state.host, true);
  const guest = await join(env, room, "guest");
  await say(host.object, guest.server, { type: "name", name: "Moss", device: "Android, Chrome <script>" + "x".repeat(60) });
  state = await (await hostCall(env, room, key, "", "GET")).json();
  assert.ok(state.device.startsWith("Android, Chrome script"));
  assert.ok(state.device.length <= 40 && !state.device.includes("<"));
  await say(host.object, guest.server, { type: "detail", detail: "a guest can't set it" });
  assert.equal((await (await hostCall(env, room, key, "", "GET")).json()).detail, "");
  await hostCall(env, room, key, "admit");
  await say(host.object, host.server, { type: "detail", detail: "connected: host/srflx udp, 40 ms; pc host 2 srflx 1; guest host 1 srflx 1" });
  state = await (await hostCall(env, room, key, "", "GET")).json();
  assert.equal(state.detail, "connected: host/srflx udp, 40 ms; pc host 2 srflx 1; guest host 1 srflx 1");
  await say(host.object, host.server, { type: "detail", detail: "<b>hi</b>\u0000" });
  assert.equal((await (await hostCall(env, room, key, "", "GET")).json()).detail, "bhi/b");
  await host.object.ready(); // a new call starts: the last call's detail goes
  assert.equal((await (await hostCall(env, room, key, "", "GET")).json()).detail, "");
});

test("logs: both pages count the ways each side offered, by kind only, and the host reports how it went", () => {
  assert.ok(HOST_PAGE.includes("howItWent(mine, s)"));
  assert.ok(HOST_PAGE.includes('type: "detail"'));
  assert.ok(GUEST_PAGE.includes("device: device()"));
  for (const page of [GUEST_PAGE, HOST_PAGE]) assert.ok(page.includes("count(peer.theirs, data.candidate)"));
});

// Phone rooms (user 2026-12-20: the paired phone's camera from anywhere) -------------------------------------

const PHONE_ID = "AbCdEfGhIjKlMnOp";
const PHONE_KEY = "k".repeat(43);
const PHONE_PASS = "p".repeat(43);

async function makePhoneRoom(env, body = {}) {
  const passHash = await sha256hex(PHONE_PASS);
  return worker.fetch(new Request(`${BASE}/v1/phone-rooms`, {
    method: "POST", body: JSON.stringify({ id: PHONE_ID, hostKey: PHONE_KEY, passHash, ...body }),
  }), env);
}

async function watch(env) {
  const w = await join(env, PHONE_ID, "watch");
  await say(w.object, w.server, { type: "key", key: PHONE_KEY });
  return w;
}

test("phone room: made once from SprigCast's ids, renewed with the same key, refused with another", async () => {
  const env = fakeEnv();
  const made = await makePhoneRoom(env);
  assert.equal(made.status, 200);
  const body = await made.json();
  assert.equal(body.room, PHONE_ID);
  assert.equal(body.renewed, false);
  assert.equal(body.life_s, PHONE_LIFE_MS / 1000);
  const object = env.rooms.get(PHONE_ID);
  assert.ok(object.ctx.alarmAt > Date.now() + PHONE_LIFE_MS - 5000);
  assert.equal(object.ctx.store.get("pass_hash"), await sha256hex(PHONE_PASS));
  assert.ok(![...object.ctx.store.values()].includes(PHONE_PASS)); // only the hash is kept
  const again = await makePhoneRoom(env, { passHash: await sha256hex("new pass") });
  assert.equal((await again.json()).renewed, true);
  assert.equal(object.ctx.store.get("pass_hash"), await sha256hex("new pass"));
  assert.equal((await makePhoneRoom(env, { hostKey: "x".repeat(43) })).status, 409);
});

test("phone room: bad ids, big bodies, GET and too many tries are refused", async () => {
  assert.equal((await makePhoneRoom(fakeEnv(), { id: "short" })).status, 400);
  assert.equal((await makePhoneRoom(fakeEnv(), { hostKey: "short" })).status, 400);
  assert.equal((await makePhoneRoom(fakeEnv(), { passHash: "nothex" })).status, 400);
  assert.equal((await makePhoneRoom(fakeEnv(false))).status, 429);
  assert.equal((await worker.fetch(new Request(`${BASE}/v1/phone-rooms`), fakeEnv())).status, 405);
  const big = await worker.fetch(new Request(`${BASE}/v1/phone-rooms`, {
    method: "POST", headers: { "content-length": "5000" }, body: "x".repeat(5000) }), fakeEnv());
  assert.equal(big.status, 413);
});

test("phone room: the phone with its pass is in at once, the watch hears knock, then the call runs", async () => {
  const env = fakeEnv();
  await makePhoneRoom(env);
  const w = await watch(env);
  const object = w.object;
  assert.equal(w.server.last().type, "hello");
  const phone = await join(env, PHONE_ID, "guest");
  assert.deepEqual(phone.server.sent[0], { type: "hello", stun: STUN, ask: false, phone: true });
  await say(object, phone.server, { type: "offer", sdp: {} }); // not in until the pass
  await say(object, phone.server, { type: "name", name: "Pixel", pass: PHONE_PASS, device: "Android, app" });
  assert.equal(phone.server.last().type, "admitted");
  assert.equal(phone.server.last().pass, undefined);
  assert.deepEqual(w.server.last(), { type: "knock", name: "Pixel" });
  const host = await join(env, PHONE_ID, "host");
  await say(object, host.server, { type: "key", key: PHONE_KEY });
  assert.equal(host.server.last().type, "ready");
  assert.equal(phone.server.last().type, "ready");
  await say(object, phone.server, { type: "offer", sdp: { type: "offer", sdp: "v=0" } });
  assert.equal(host.server.last().type, "offer");
  assert.equal(w.server.sent.filter((m) => m.type === "offer").length, 0); // the watch hears no call messages
  const state = await (await worker.fetch(new Request(`${BASE}/v1/rooms/${PHONE_ID}`,
    { headers: { "x-host-key": PHONE_KEY } }), env)).json();
  assert.equal(state.kind, "phone");
  assert.equal(state.watch, true);
  assert.ok(state.ends_in_s > PHONE_LIFE_MS / 1000 - 60);
});

test("phone room: a phone that comes first is knocked for once SprigCast's watch arrives", async () => {
  const env = fakeEnv();
  await makePhoneRoom(env);
  const phone = await join(env, PHONE_ID, "guest");
  await say(phone.object, phone.server, { type: "name", name: "Pixel", pass: PHONE_PASS });
  const w = await watch(env);
  assert.deepEqual(w.server.last(), { type: "knock", name: "Pixel" });
});

test("phone room: a wrong pass is shut out and SprigCast hears nothing", async () => {
  const env = fakeEnv();
  await makePhoneRoom(env);
  const w = await watch(env);
  const phone = await join(env, PHONE_ID, "guest");
  await say(w.object, phone.server, { type: "name", name: "Someone", pass: "guess" });
  assert.equal(phone.server.last().why, PHONE_GONE_WHY);
  assert.equal(phone.server.closed.code, 4403);
  assert.equal(w.server.last().type, "hello");
});

test("phone room: a wrong watch key is shut out; a new watch replaces the old one", async () => {
  const env = fakeEnv();
  await makePhoneRoom(env);
  const bad = await join(env, PHONE_ID, "watch");
  await say(bad.object, bad.server, { type: "key", key: "nope" });
  assert.equal(bad.server.closed.code, 4403);
  const first = await watch(env);
  const second = await watch(env);
  assert.equal(first.server.closed.code, 4409);
  assert.equal(second.server.closed, null);
  await say(second.object, second.server, { type: "offer", sdp: {} }); // a watch can't relay anything
  assert.equal(second.server.last().type, "hello");
});

test("phone room: no idle-off; it runs out PHONE_LIFE_MS after SprigCast was last on it", async () => {
  const env = fakeEnv();
  await makePhoneRoom(env);
  const object = env.rooms.get(PHONE_ID);
  await object.alarm(); // not due yet: just set again
  assert.ok(object.ctx.store.get("key"));
  assert.equal(object.ctx.alarmAt, object.ctx.store.get("until"));
  // a watch connect renews (at most once an hour)
  object.ctx.store.set("until", Date.now() + PHONE_LIFE_MS - RENEW_MS - 1000);
  const w = await watch(env);
  // still watched when it runs out (the watch never reconnected): it lasts on instead of ending
  object.ctx.store.set("until", Date.now() - 1);
  await object.alarm();
  assert.ok(object.ctx.store.get("until") > Date.now() + PHONE_LIFE_MS - 5000);
  assert.equal(object.ctx.alarmAt, object.ctx.store.get("until"));
  w.server.close(1000, "switch off");
  assert.ok(object.ctx.store.get("until") > Date.now() + PHONE_LIFE_MS - 5000);
  object.ctx.store.set("until", Date.now() - 1);
  const phone = await join(env, PHONE_ID, "guest");
  await object.alarm();
  assert.match(phone.server.last().why, /ran out of time/);
  assert.equal(object.ctx.store.size, 0);
  const late = await worker.fetch(new Request(`${BASE}/v1/room/${PHONE_ID}?role=watch`,
    { headers: { upgrade: "websocket" } }), env);
  assert.equal(late.status, 101); // refused with the reason
  assert.equal(object.ctx.sockets.filter((x) => x.tags.includes("watch") && !x.closed).length, 0);
});

test("phone room: the phone comes back on a new network while its old socket lingers", async () => {
  const env = fakeEnv();
  await makePhoneRoom(env);
  const w = await watch(env);
  const object = w.object;
  const old = await join(env, PHONE_ID, "guest");
  await say(object, old.server, { type: "name", name: "Pixel", pass: PHONE_PASS });
  const host = await join(env, PHONE_ID, "host");
  await say(object, host.server, { type: "key", key: PHONE_KEY });
  assert.equal(old.server.last().type, "ready");
  // Wi-Fi to mobile data: the old socket is still open here, and the phone joins again (it used to get 4409)
  const again = await join(env, PHONE_ID, "guest");
  assert.equal(again.server.closed, null);
  await say(object, again.server, { type: "name", name: "Pixel", pass: PHONE_PASS });
  assert.equal(again.server.last().type, "ready");
  assert.equal(old.server.closed.code, 4409);
  // the old socket's late close says nothing: the call goes on on the new one
  const before = host.server.sent.length;
  await object.webSocketClose(old.server);
  assert.equal(host.server.sent.length, before);
  assert.notEqual(object.ctx.store.get("state"), "left");
  // a socket that never proves the pass isn't the phone: state says nobody until one does
  const stranger = await join(env, PHONE_ID, "guest");
  assert.equal(stranger.server.closed, null);
  const state = await (await worker.fetch(new Request(`${BASE}/v1/rooms/${PHONE_ID}`,
    { headers: { "x-host-key": PHONE_KEY } }), env)).json();
  assert.equal(state.here, true); // the phone on its new socket
});

test("watch only works on phone rooms, and is rate limited like guests", async () => {
  const env = fakeEnv();
  const { room } = await makeRoom(env);
  await join(env, room, "watch");
  assert.equal(env.rooms.get(room).ctx.sockets.length, 0); // refused, never accepted
  const limited = await worker.fetch(new Request(`${BASE}/v1/room/${PHONE_ID}?role=watch`,
    { headers: { upgrade: "websocket" } }), fakeEnv(false));
  assert.equal(limited.status, 101);
});
