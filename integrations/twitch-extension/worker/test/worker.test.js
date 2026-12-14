import assert from "node:assert/strict";
import { test } from "node:test";

import worker, { Channel, ChannelData, Pairing, code, signJwt, verifyJwt } from "../worker.js";

const SECRET = btoa("a test extension secret, 32 bytes");

class Storage {
  constructor() { this.map = new Map(); }
  async get(k) { return this.map.get(k); }
  async put(k, v) { this.map.set(k, structuredClone(v)); }
  async delete(k) { this.map.delete(k); }
  async deleteAll() { this.map.clear(); }
  async setAlarm(when) { this.alarm = when; }
}

function namespace(Kind, env) {
  const made = new Map();
  return {
    idFromName: (name) => name,
    get: (id) => {
      if (!made.has(id)) made.set(id, new Kind({ storage: new Storage() }, env));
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
const call = (env, path, { method = "GET", token = "", body } = {}) =>
  worker.fetch(new Request(`https://extension.example${path}`, {
    method, body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body),
    headers: token ? { authorization: `Bearer ${token}` } : {},
  }), env);

test("JWTs Twitch signs are checked, and a wrong or late one is turned away", async () => {
  const token = await jwt({ role: "viewer", user_id: "7" });
  assert.equal((await verifyJwt(token, SECRET)).user_id, "7");
  assert.equal(await verifyJwt(token, btoa("another secret entirely!")), null);
  assert.equal(await verifyJwt(token, SECRET, Date.now() + 120_000), null);
  assert.match(code(), /^[2-9A-HJ-NP-Z]{6}$/);
});

test("pairing: the broadcaster's code gives SprigCast a key, once", async () => {
  const env = makeEnv();
  assert.equal((await call(env, "/v1/pair/start", { method: "POST", token: await jwt({ role: "viewer" }) })).status, 403);
  const start = await call(env, "/v1/pair/start", { method: "POST", token: await jwt({ role: "broadcaster" }) });
  const { code: made } = await start.json();
  const finish = await call(env, "/v1/pair/finish", { method: "POST", body: { code: made.toLowerCase() } });
  const { channel, key } = await finish.json();
  assert.equal(channel, "42");
  assert.ok(key.length > 20);
  assert.equal((await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).status, 404);
  assert.equal((await call(env, "/v1/picks", { token: `42.wrong` })).status, 401);
  assert.equal((await call(env, "/v1/picks", { token: `42.${key}` })).status, 200);
});

test("viewers see the snapshot and their journal, and pick only critters they caught", async () => {
  const env = makeEnv();
  const { code: made } = await (await call(env, "/v1/pair/start",
    { method: "POST", token: await jwt({ role: "broadcaster" }) })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const sprig = `42.${key}`;
  assert.equal((await call(env, "/v1/snapshot", { method: "POST", token: sprig, body: "x".repeat(5000) })).status, 413);
  await call(env, "/v1/snapshot", { method: "POST", token: sprig, body: { boards: { rollcall: [["Fern", 3]] } } });
  await call(env, "/v1/journals", { method: "POST", token: sprig,
                                     body: { keepers: { 7: { name: "Fern", v: (1n << 1n).toString(16), g: "" } } } });
  const anon = await (await call(env, "/v1/state", { token: await jwt({ role: "viewer" }) })).json();
  assert.deepEqual(anon, { snapshot: { boards: { rollcall: [["Fern", 3]] } } });
  const fern = await jwt({ role: "viewer", user_id: "7" });
  const mine = await (await call(env, "/v1/state", { token: fern })).json();
  assert.equal(mine.journal.name, "Fern");
  assert.equal((await call(env, "/v1/pick", { method: "POST", token: fern, body: { num: 2 } })).status, 409);
  assert.equal((await call(env, "/v1/pick", { method: "POST", token: fern, body: { num: 1, glimmer: true } })).status, 409);
  assert.equal((await call(env, "/v1/pick", { method: "POST", token: await jwt({ role: "viewer" }), body: { num: 1 } })).status, 403);
  assert.equal((await call(env, "/v1/pick", { method: "POST", token: fern, body: { num: 1 } })).status, 200);
  const { picks } = await (await call(env, "/v1/picks", { token: sprig })).json();
  assert.deepEqual(picks, [{ user: "7", name: "Fern", num: 1, glimmer: false }]);
  assert.deepEqual((await (await call(env, "/v1/picks", { token: sprig })).json()).picks, []);
  assert.deepEqual((await (await call(env, "/v1/state", { token: fern })).json()).walker, { num: 1, glimmer: false });
});

test("a channel quiet for 30 days is forgotten", async () => {
  const storage = new Storage();
  const channel = new Channel({ storage }, {});
  await new ChannelData(storage).touch(Date.now() - 31 * 24 * 3600 * 1000);
  await storage.put("snapshot", "{}");
  await channel.alarm();
  assert.equal(storage.map.size, 0);
});

test("the Chat Bot's commands reach every viewer, and each viewer sees only their own points", async () => {
  const env = makeEnv();
  const { code: made } = await (await call(env, "/v1/pair/start",
    { method: "POST", token: await jwt({ role: "broadcaster" }) })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const sprig = `42.${key}`;
  assert.equal((await call(env, "/v1/commands", { method: "POST", body: { commands: [] } })).status, 401);
  assert.equal((await call(env, "/v1/commands", { method: "POST", token: sprig, body: "x".repeat(5000) })).status, 413);
  assert.equal((await call(env, "/v1/points", { method: "POST", token: sprig, body: "not json" })).status, 400);
  await call(env, "/v1/commands", { method: "POST", token: sprig, body: { commands: [
    ["discord", "Join us on Discord", "", 0], ["hug", "you give someone a hug", "vips", 50],
    ["Bad Name", "dropped", "", 0], ["mods", "who", "moderators", -3], "not a row"] } });
  const anon = await (await call(env, "/v1/state", { token: await jwt({ role: "viewer" }) })).json();
  assert.deepEqual(anon.commands, [["discord", "Join us on Discord", "", 0],
                                   ["hug", "you give someone a hug", "vips", 50]]);
  assert.equal(anon.points, undefined);
  const viewers = { 7: [3, 120, 400], 8: [0, 0, 25], x: [1, 1, 1], 9: [1, -1, 2] };
  await call(env, "/v1/points", { method: "POST", token: sprig, body: { viewers } });
  const fern = await (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id: "7" }) })).json();
  assert.deepEqual(fern.points, { rank: 3, score: 120, points: 400 });
  const nine = await (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id: "9" }) })).json();
  assert.equal(nine.points, null);  // a bad row is never kept
  await call(env, "/v1/points", { method: "POST", token: sprig, body: { viewers: { 7: [0, 0, 0] } } });
  const gone = await (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id: "7" }) })).json();
  assert.equal(gone.points, null);
  const big = { viewers: Object.fromEntries(Array.from({ length: 3000 }, (_, i) => [`${1e9 + i}`, [i, i, i]])) };
  assert.equal((await call(env, "/v1/points", { method: "POST", token: sprig, body: big })).status, 413);
});
