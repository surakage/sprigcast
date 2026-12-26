import assert from "node:assert/strict";
import { test } from "node:test";

// The companion app's viewer side (user 2026-12-26, the shop and catching from the phone): viewer passes, the room,
// finding a streamer who shares.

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

const { default: worker, Channel, Pairing, Directory, signJwt, ROOM_MESSAGES } = await import("../worker.js");
const { makeViewerPass } = await import("../../../signin-helper/pass.js");
const { DatabaseSync } = await import("node:sqlite");
const SECRET = btoa("a test extension secret, 32 bytes");

class Storage {
  constructor() {
    this.map = new Map();
    const db = new DatabaseSync(":memory:");
    this.sql = { exec: (q, ...binds) => {
      const stmt = db.prepare(q);
      if (/^\s*SELECT/i.test(q)) return { toArray: () => stmt.all(...binds) };
      stmt.run(...binds);
      return { toArray: () => [] };
    } };
  }
  async get(k) { return this.map.get(k); }
  async put(k, v) {
    if (typeof k === "object") for (const [key, value] of Object.entries(k)) this.map.set(key, structuredClone(value));
    else this.map.set(k, structuredClone(v));
  }
  async delete(k) { for (const key of Array.isArray(k) ? k : [k]) this.map.delete(key); }
  async deleteAll() { this.map.clear(); }
  async list({ prefix = "" } = {}) {
    return new Map([...this.map].filter(([k]) => k.startsWith(prefix)));
  }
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
  const env = { EXT_SECRET: SECRET, VIEWER_PASS_SECRET: "viewer secret" };
  env.CHANNELS = namespace(Channel, env);
  env.PAIRING = namespace(Pairing, env);
  env.DIRECTORY = namespace(Directory, env);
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
  const answer = await call(env, "/v1/link?channel=42", { token: `42.${key}`, headers: { upgrade: "websocket" } });
  if (answer.status !== 101) return answer;
  return room.state.sockets[room.state.sockets.length - 1];
}


const UC = "UC" + "b".repeat(22);
const pass = (sub, name = "Lilo", life = 600) =>
  makeViewerPass("viewer secret", sub, name, Math.floor(Date.now() / 1000) + life);
const post = (room, socket, path, body) => room.webSocketMessage(socket, JSON.stringify({ type: "post", path, body }));

async function sharing(on = true) {
  const made = await paired();
  made.pc = await link(made.env, made.room, made.key);
  await post(made.room, made.pc, "/v1/share", { on, keys: 2, name: "Suraruisuh",
                                                places: { twitch: "suraruisuh", kick: "sura_kick" } });
  return made;
}

async function phone(env, room, token) {
  const answer = await call(env, "/v1/room?channel=42", { token, headers: { upgrade: "websocket" } });
  if (answer.status !== 101) return answer;
  return room.state.sockets[room.state.sockets.length - 1];
}

const say = (room, socket, message) => room.webSocketMessage(socket, JSON.stringify(message));

test("a Twitch viewer's pass is the same viewer as the extension's JWT", async () => {
  const { env, room, pc } = await sharing();
  await post(room, pc, "/v1/points", { viewers: { 7: [1, 10, 25] } });
  const fromPhone = await (await call(env, "/v1/state?channel=42", { token: await pass("twitch:7") })).json();
  const fromExtension = await (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id: "7" }) })).json();
  assert.deepEqual(fromPhone.points, { rank: 1, score: 10, points: 25 });
  assert.deepEqual(fromPhone.points, fromExtension.points);
});

test("phones only reach a streamer who shares, and a bad or old pass gets nothing", async () => {
  const off = await sharing(false);
  assert.equal((await call(off.env, "/v1/state?channel=42", { token: await pass("twitch:7") })).status, 404);
  assert.equal((await phone(off.env, off.room, await pass("twitch:7"))).status, 404);
  const { env } = await sharing();
  assert.equal((await call(env, "/v1/state?channel=42", { token: await pass("twitch:7", "x", -5) })).status, 401);
  const forged = (await pass("twitch:7")).slice(0, -3) + "abc";
  assert.equal((await call(env, "/v1/state?channel=42", { token: forged })).status, 401);
  assert.equal((await call(env, "/v1/state", { token: await pass("twitch:7") })).status, 401);  // which channel?
});

test("a phone's act is marked as the phone's, carries the name, and never Bits", async () => {
  const { env, room } = await sharing();
  const token = await pass(`youtube:${UC}`, "Lilo");
  const ok = await call(env, "/v1/act?channel=42", { method: "POST", token, body: { kind: "catch", jar: "honey" } });
  assert.equal(ok.status, 200);
  const [act] = await room.state.storage.get("acts");
  assert.equal(act.user, `youtube:${UC}`);
  assert.equal(act.from, "phone");
  assert.equal(act.name, "Lilo");
  const bits = await call(env, "/v1/act?channel=42", { method: "POST", token, body: { kind: "catch", receipt: "x.y.z" } });
  assert.equal(bits.status, 403);
  assert.equal((await bits.json()).error, "Bits are only in the Twitch extension");
});

test("the room opens only with a pass, says hello and the viewer's state, and plays taps once", async () => {
  const { env, room } = await sharing();
  assert.equal((await call(env, "/v1/room?channel=42", { token: await pass("twitch:7") })).status, 426);
  assert.equal((await phone(env, room, "")).status, 401);
  assert.equal((await phone(env, room, await jwt({ role: "viewer", user_id: "7" }))).status, 401);  // the app only
  const socket = await phone(env, room, await pass("kick:678", "kicker"));
  assert.deepEqual(socket.sent[0], { type: "hello", viewer: "kick:678" });
  assert.equal(socket.sent[1].type, "state");
  await say(room, socket, { type: "act", id: "tap-000001", act: { kind: "catch", buy: "honey", n: 2 } });
  assert.deepEqual(socket.last(), { type: "done", id: "tap-000001", ok: true });
  await new Promise((done) => setTimeout(done, 1100));  // (one act every 2 s, and taps a second)
  await say(room, socket, { type: "act", id: "tap-000001", act: { kind: "catch", buy: "honey", n: 2 } });
  assert.deepEqual(socket.last(), { type: "done", id: "tap-000001", ok: true });  // answered, not played again
  const acts = await room.state.storage.get("acts");
  assert.equal(acts.length, 1);
  assert.equal(acts[0].name, "kicker");
  await say(room, socket, { type: "act", act: { kind: "catch" } });
  assert.equal(socket.last().error, "that tap had no id");
  await new Promise((done) => setTimeout(done, 1100));
  await say(room, socket, { type: "act", id: "tap-000002", act: { kind: "catch", receipt: "a.b.c" } });
  assert.equal(socket.last().error, "Bits are only in the Twitch extension");
});

test("a phone knows whose stream it is and whether it's live, and hears when that changes", async () => {
  const { env, key, room, pc } = await sharing();
  const socket = await phone(env, room, await pass("twitch:7"));
  assert.equal(socket.sent[1].live, true);
  assert.deepEqual(socket.sent[1].streamer, { name: "Suraruisuh", places: { twitch: "suraruisuh", kick: "sura_kick" } });
  pc.closed = { code: 1000 };  // SprigCast went off air
  await room.webSocketClose(pc);
  assert.deepEqual(socket.last(), { type: "live", live: false });
  const called = await (await call(env, "/v1/state?channel=42", { token: await pass("twitch:7") })).json();
  assert.equal(called.live, false);
  await link(env, room, key);
  assert.deepEqual(socket.last(), { type: "live", live: true });
});

test("too many taps a second are turned away and a big message closes the room", async () => {
  const { env, room } = await sharing();
  const socket = await phone(env, room, await pass("twitch:9"));
  for (let i = 0; i <= ROOM_MESSAGES; i++) await say(room, socket, { type: "state" });
  assert.match(socket.last().error, /a lot of taps/);
  await room.webSocketMessage(socket, "z".repeat(41 * 1024));
  assert.equal(socket.closed.code, 1009);
});

test("snapshots, answers and changed rows are pushed to the right phones", async () => {
  const { env, room, pc } = await sharing();
  const mine = await phone(env, room, await pass("twitch:7"));
  const other = await phone(env, room, await pass("twitch:8"));
  await post(room, pc, "/v1/snapshot", JSON.stringify({ on: ["critter_catch"], out: { num: 4 } }));
  assert.deepEqual(mine.last(), { type: "snapshot", snapshot: { on: ["critter_catch"], out: { num: 4 } } });
  assert.equal(other.last().type, "snapshot");
  await post(room, pc, "/v1/told", { told: { 7: "Caught a Mosslow!" } });
  assert.equal(mine.last().type, "told");
  assert.equal(mine.last().text, "Caught a Mosslow!");
  assert.equal(other.last().type, "snapshot");  // someone else's answer never shows
  await post(room, pc, "/v1/points", { viewers: { 7: [2, 5, 5] } });
  assert.equal(mine.last().type, "state");
  assert.deepEqual(mine.last().points, { rank: 2, score: 5, points: 5 });
  assert.equal(other.last().type, "snapshot");
});

test("turning sharing off or unpairing closes the phones and takes the streamer off the list", async () => {
  const { env, key, room, pc } = await sharing();
  const token = await pass("twitch:7");
  const find = async (name) => (await (await call(env, `/v1/find?name=${name}`, { token })).json()).streamers;
  assert.deepEqual(await find("sura"), [{ channel: "42", name: "Suraruisuh",
                                          places: { twitch: "suraruisuh", kick: "sura_kick" } }]);
  assert.equal((await find("_ki")).length, 0);  // (LIKE's own marks are taken out)
  assert.equal((await find("kick")).length, 1);  // a place's name finds them too
  assert.deepEqual(await find("su"), []);  // at least 3 letters
  assert.equal((await call(env, "/v1/find?name=sura")).status, 401);
  const socket = await phone(env, room, token);
  await post(room, pc, "/v1/share", { on: false });
  assert.equal(socket.closed.code, 4404);
  assert.deepEqual(await find("sura"), []);
  await post(room, pc, "/v1/share", { on: true, name: "Suraruisuh" });
  const again = await phone(env, room, token);
  await call(env, "/v1/unpair", { method: "POST", token: `42.${key}` });
  assert.equal(again.closed.code, 4404);
  assert.deepEqual(await find("sura"), []);
});

test("SprigCast's rows can name YouTube and Kick viewers by place", async () => {
  const { env, room, pc } = await sharing();
  await post(room, pc, "/v1/points", { viewers: { [`youtube:${UC}`]: [3, 1, 1], "kick:5": [4, 1, 1], "kick:x": [1, 1, 1] } });
  const points = await room.state.storage.get("points");
  assert.ok(points[`youtube:${UC}`] && points["kick:5"]);
  assert.equal(points["kick:x"], undefined);
  await post(room, pc, "/v1/told", { told: { "kick:5": "Your basket missed" } });
  const told = await (await call(env, "/v1/told?channel=42", { token: await pass("kick:5") })).json();
  assert.equal(told.told.text, "Your basket missed");
});

test("a refused tap keeps its id, and one viewer's ids never stand for another's", async () => {
  const { env, room } = await sharing();
  const mine = await phone(env, room, await pass("twitch:7"));
  const other = await phone(env, room, await pass("twitch:8"));
  await say(room, mine, { type: "act", id: "tap-aaaaaa", act: { kind: "catch" } });
  await say(room, mine, { type: "act", id: "tap-bbbbbb", act: { kind: "catch" } });
  assert.match(mine.last().error, /one moment/);  // one act every 2 s
  await new Promise((done) => setTimeout(done, 2100));
  await say(room, mine, { type: "act", id: "tap-bbbbbb", act: { kind: "catch" } });
  assert.deepEqual(mine.last(), { type: "done", id: "tap-bbbbbb", ok: true });  // the refused one could go again
  await say(room, other, { type: "act", id: "tap-aaaaaa", act: { kind: "catch" } });
  assert.deepEqual(other.last(), { type: "done", id: "tap-aaaaaa", ok: true });
  assert.equal((await room.state.storage.get("acts")).length, 3);
});

test("one viewer keeps at most three phones in a room", async () => {
  const { env, room } = await sharing();
  const token = await pass("twitch:7");
  const phones = [];
  for (let i = 0; i < 4; i++) phones.push(await phone(env, room, token));
  assert.equal(phones[0].closed.code, 4409);
  assert.ok(phones.slice(1).every((s) => s.closed === null));
});

test("an older SprigCast only gets Twitch viewers' acts, and a new pairing starts with sharing off", async () => {
  const { env, key, room, pc } = await sharing();
  await post(room, pc, "/v1/share", { on: true, name: "Suraruisuh" });  // no "keys": an older SprigCast
  const kick = await call(env, "/v1/act?channel=42", { method: "POST", token: await pass("kick:5"), body: { kind: "catch" } });
  assert.equal(kick.status, 409);
  assert.match((await kick.json()).error, /needs an update/);
  const twitch = await call(env, "/v1/act?channel=42", { method: "POST", token: await pass("twitch:7"), body: { kind: "catch" } });
  assert.equal(twitch.status, 200);
  await call(env, "/v1/unpair", { method: "POST", token: `42.${key}` });
  await room.handle("set-key", { key: "new" }, Date.now());
  assert.equal(await room.data.sharing(), false);
});

test("a phone's starter pick carries its name, and sharing off drops only YouTube and Kick viewers", async () => {
  const { env, room, pc } = await sharing();
  await post(room, pc, "/v1/snapshot", JSON.stringify({ starters: [1, 4, 7] }));
  const picked = await call(env, "/v1/pick?channel=42", { method: "POST", token: await pass("kick:5", "kicker"),
                                                          body: { num: 4, starter: true } });
  assert.equal(picked.status, 200);
  const [pick] = await room.state.storage.get("picks");
  assert.deepEqual([pick.user, pick.name, pick.from], ["kick:5", "kicker", "phone"]);
  await post(room, pc, "/v1/points", { viewers: { 7: [1, 1, 1], "kick:5": [2, 1, 1] },
                                       partners: {} });
  await room.state.storage.put({ "acorn:kick:5": { p: [] }, "acorn:7": { p: [] }, "partner:youtube:x": { num: 1 } });
  await call(env, "/v1/act?channel=42", { method: "POST", token: await pass("kick:5"), body: { kind: "catch" } });
  await post(room, pc, "/v1/share", { on: false });
  const points = await room.state.storage.get("points");
  assert.ok(points["7"] && !points["kick:5"]);
  assert.equal(await room.state.storage.get("acorn:kick:5"), undefined);
  assert.equal(await room.state.storage.get("partner:youtube:x"), undefined);
  assert.ok(await room.state.storage.get("acorn:7"));
  assert.deepEqual(await room.state.storage.get("picks"), []);
  assert.deepEqual(await room.state.storage.get("acts"), []);
});

test("Delete My Data drops the viewer's rows here, keeps new ones out until they play again, and tells SprigCast", async () => {
  const { env, room, pc } = await sharing();
  const token = await pass("kick:5", "kicker");
  await post(room, pc, "/v1/points", { viewers: { 7: [1, 1, 1], "kick:5": [2, 1, 1] } });
  await post(room, pc, "/v1/journals", { keepers: { "kick:5": { name: "kicker", v: "AQ", g: "" } } });
  await room.state.storage.put({ "partner:kick:5": { num: 4 }, "partner:7": { num: 1 } });
  const socket = await phone(env, room, token);
  assert.equal((await call(env, "/v1/me?channel=42", { method: "DELETE" })).status, 401);
  const done = await call(env, "/v1/me?channel=42", { method: "DELETE", token });
  assert.equal(done.status, 200);
  assert.equal(socket.closed.code, 4410);
  assert.equal((await room.state.storage.get("points"))["kick:5"], undefined);
  assert.ok((await room.state.storage.get("points"))["7"]);
  assert.equal((await room.state.storage.get("keepers"))["kick:5"], undefined);
  assert.equal(await room.state.storage.get("partner:kick:5"), undefined);
  assert.ok(await room.state.storage.get("partner:7"));
  for (let i = 0; i < 310; i++) await room.state.storage.put("acts", [...(await room.state.storage.get("acts")) || [], { user: "9", kind: "catch" }].slice(-300));
  const { acts } = await (await call(env, "/v1/picks", { token: `42.${(await room.state.storage.get("key"))}` })).json();
  assert.deepEqual([acts[0].user, acts[0].kind, acts[0].from], ["kick:5", "forget", "phone"]);  // never pushed out by a busy stream
  assert.deepEqual(await room.state.storage.get("forgets"), []);
  await post(room, pc, "/v1/points", { viewers: { "kick:5": [2, 1, 1] } });  // SprigCast sent them before it heard
  assert.equal((await room.state.storage.get("points"))["kick:5"], undefined);
  await call(env, "/v1/act?channel=42", { method: "POST", token, body: { kind: "catch" } });  // they play again
  await post(room, pc, "/v1/points", { viewers: { "kick:5": [2, 1, 1] } });
  assert.ok((await room.state.storage.get("points"))["kick:5"]);
});
