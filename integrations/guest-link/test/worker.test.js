import assert from "node:assert/strict";
import { test } from "node:test";

import worker, { Room, sameKey, shared } from "../worker.js";

const { FAILED, GUEST_PAGE, HOST_PAGE, MAX_MESSAGE, ROOM_LIFE_MS, STUN } = shared();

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
