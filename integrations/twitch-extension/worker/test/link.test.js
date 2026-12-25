import assert from "node:assert/strict";
import { test } from "node:test";

// The link (user 2026-12-25 "lets fix it"): SprigCast keeps one sleeping socket instead of a call every few seconds.

class FakeSocket {
  constructor() { this.sent = []; this.closed = null; this.tags = []; this.attachment = null; }
  accept() {}
  send(text) { if (this.closed) throw new Error("closed"); this.sent.push(text === "pong" ? text : JSON.parse(text)); }
  close(code, why) { this.closed = { code, why }; }
  serializeAttachment(v) { this.attachment = structuredClone(v); }
  deserializeAttachment() { return this.attachment; }
  last() { return this.sent[this.sent.length - 1]; }
}
globalThis.WebSocketPair = class { constructor() { this[0] = new FakeSocket(); this[1] = new FakeSocket(); } };
const RealResponse = globalThis.Response;
globalThis.Response = class extends RealResponse {
  constructor(body, init = {}) {
    super(body, init.status === 101 ? { ...init, status: 200 } : init);
    if (init.status === 101) { Object.defineProperty(this, "status", { value: 101 }); this.webSocket = init.webSocket; }
  }
};

const { default: worker, Channel, Pairing, signJwt, appBody, MAX_SNAPSHOT } = await import("../worker.js");
const SECRET = btoa("a test extension secret, 32 bytes");

class Storage {
  constructor() { this.map = new Map(); }
  async get(k) { return this.map.get(k); }
  async put(k, v) {
    if (typeof k === "object") for (const [key, value] of Object.entries(k)) this.map.set(key, structuredClone(value));
    else this.map.set(k, structuredClone(v));
  }
  async delete(k) { for (const key of Array.isArray(k) ? k : [k]) this.map.delete(key); }
  async deleteAll() { this.map.clear(); }
  async setAlarm(when) { this.alarm = when; }
  async getAlarm() { return this.alarm ?? null; }
}

function state() {
  const sockets = [];
  return {
    sockets, storage: new Storage(),
    acceptWebSocket(socket, tags = []) { socket.tags = tags; sockets.push(socket); },
    getWebSockets: (tag) => sockets.filter((s) => !s.closed && (!tag || s.tags.includes(tag))),
    setWebSocketAutoResponse() {},
  };
}

function namespace(Kind, env) {
  const made = new Map();
  return {
    idFromName: (name) => name,
    get: (id) => {
      if (!made.has(id)) made.set(id, new Kind(state(), env));
      const obj = made.get(id);
      return { fetch: (url, init) => obj.fetch(new Request(url, init)), obj };
    },
  };
}

function makeEnv() {
  const env = { EXT_SECRET: SECRET };
  env.CHANNELS = namespace(Channel, env);
  env.PAIRING = namespace(Pairing, env);
  return env;
}

const jwt = (claims) => signJwt({ exp: Math.floor(Date.now() / 1000) + 60, channel_id: "42", ...claims }, SECRET);
const call = (env, path, { method = "GET", token = "", body, headers = {} } = {}) =>
  worker.fetch(new Request(`https://extension.example${path}`, {
    method, body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body),
    headers: { ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
  }), env);

async function paired() {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  return { env, key, room: env.CHANNELS.get("42").obj };
}

async function link(env, room, key) {
  const answer = await call(env, "/v1/link?channel=42", { headers: { upgrade: "websocket" } });
  assert.equal(answer.status, 101);
  const socket = room.state.sockets[room.state.sockets.length - 1];
  if (key !== undefined) await room.webSocketMessage(socket, JSON.stringify({ type: "key", key }));
  return socket;
}

const post = (room, socket, path, body) =>
  room.webSocketMessage(socket, JSON.stringify({ type: "post", path, body }));

test("the link proves its key first, then posts do what the calls do", async () => {
  const { env, key, room } = await paired();
  const socket = await link(env, room, key);
  assert.equal(socket.last().type, "hello");
  await post(room, socket, "/v1/snapshot", JSON.stringify({ on: ["critter_catch"] }));
  assert.equal(await room.state.storage.get("snapshot"), JSON.stringify({ on: ["critter_catch"] }));
  await post(room, socket, "/v1/commands", { commands: [["hi", "says hi", "", 0]] });
  const viewer = await jwt({ role: "viewer", user_id: "7" });
  const seen = await (await call(env, "/v1/state", { token: viewer })).json();
  assert.equal(seen.snapshot.on[0], "critter_catch");
  await post(room, socket, "/v1/told", { told: { 7: "Your acorn flew!" } });
  assert.equal((await (await call(env, "/v1/told", { token: viewer })).json()).told.text, "Your acorn flew!");
});

test("a wrong key, a big message and an unknown path are refused", async () => {
  const { env, room } = await paired();
  const bad = await link(env, room, "nope");
  assert.equal(bad.closed.code, 4401);
  const { key } = await paired().then(async (p) => p);  // another channel's key never fits this one
  const other = await link(env, room, key);
  assert.equal(other.closed.code, 4401);
  const fresh = await paired();
  const socket = await link(fresh.env, fresh.room, fresh.key);
  await post(fresh.room, socket, "/v1/snapshot", "x".repeat(MAX_SNAPSHOT + 1));
  assert.equal(socket.last().status, 413);
  await post(fresh.room, socket, "/v1/pair/finish", {});
  assert.equal(socket.last().status, 404);
  await fresh.room.webSocketMessage(socket, "y".repeat(300 * 1024));
  assert.equal(socket.closed.code, 1009);
  assert.equal((await call(fresh.env, "/v1/link?channel=42")).status, 426);
  assert.equal((await call(fresh.env, "/v1/link?channel=abc", { headers: { upgrade: "websocket" } })).status, 400);
});

test("an unproven link can't post, and a new link replaces the old", async () => {
  const { env, key, room } = await paired();
  const quiet = await link(env, room);
  await post(room, quiet, "/v1/snapshot", "{}");
  assert.equal(await room.state.storage.get("snapshot"), undefined);
  const first = await link(env, room, key);
  const second = await link(env, room, key);
  assert.equal(first.closed.code, 4409);
  assert.equal(second.closed, null);
});

test("a viewer's act says waiting once until SprigCast takes it; waiting acts are said on connect", async () => {
  const { env, key, room } = await paired();
  const viewer = await jwt({ role: "viewer", user_id: "7" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: viewer,
                                              body: { kind: "throw", id: "acorn", x: 1, y: 1 } })).status, 200);
  const socket = await link(env, room, key);
  assert.deepEqual(socket.sent.map((m) => m.type), ["hello", "waiting"]);
  const other = await jwt({ role: "viewer", user_id: "8" });
  await call(env, "/v1/act", { method: "POST", token: other, body: { kind: "throw", id: "acorn", x: 2, y: 2 } });
  assert.equal(socket.sent.filter((m) => m.type === "waiting").length, 1);  // not said twice
  const { acts } = await (await call(env, "/v1/picks", { token: `42.${key}` })).json();
  assert.equal(acts.length, 2);
  const third = await jwt({ role: "viewer", user_id: "9" });
  await call(env, "/v1/act", { method: "POST", token: third, body: { kind: "throw", id: "acorn", x: 3, y: 3 } });
  assert.equal(socket.sent.filter((m) => m.type === "waiting").length, 2);
});

test("unpairing closes the link", async () => {
  const { env, key, room } = await paired();
  const socket = await link(env, room, key);
  await call(env, "/v1/unpair", { method: "POST", token: `42.${key}` });
  assert.equal(socket.closed.code, 4401);
});

test("appBody: the same checks for a call and the link", () => {
  assert.equal(appBody("/v1/points", "{", "42").status, 400);
  assert.deepEqual(appBody("/v1/schedule", "{\"next\":1}", "42"), { op: "schedule", body: { schedule: { next: 1 } } });
  assert.equal(appBody("/v1/picks", "", "42").status, 404);
});
