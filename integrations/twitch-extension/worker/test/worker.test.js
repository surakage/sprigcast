import assert from "node:assert/strict";
import { test } from "node:test";

import worker, { Channel, ChannelData, Pairing, code, signJwt, verifyJwt, without, MAX_PICTURES, DRAWING_KEEP_MS, MOVES_A_FIGHT } from "../worker.js";

const SECRET = btoa("a test extension secret, 32 bytes");

class Storage {
  constructor() { this.map = new Map(); }
  async get(k) { return this.map.get(k); }
  async put(k, v) {  // as Durable Object storage: one key, or an object of up to 128 keys
    if (typeof k === "object") for (const [key, value] of Object.entries(k)) this.map.set(key, structuredClone(value));
    else this.map.set(k, structuredClone(v));
  }
  async delete(k) { for (const key of Array.isArray(k) ? k : [k]) this.map.delete(key); }
  async deleteAll() { this.map.clear(); }
  async setAlarm(when) { this.alarm = when; }
  async getAlarm() { return this.alarm ?? null; }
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
                                     body: { keepers: { 7: { name: "Fern", v: (1n << 1n).toString(16), g: "", title: "Sprout Keeper" } } } });
  const anon = await (await call(env, "/v1/state", { token: await jwt({ role: "viewer" }) })).json();
  assert.deepEqual(anon, { snapshot: { boards: { rollcall: [["Fern", 3]] } } });
  const fern = await jwt({ role: "viewer", user_id: "7" });
  const mine = await (await call(env, "/v1/state", { token: fern })).json();
  assert.equal(mine.journal.name, "Fern");
  assert.equal(mine.journal.title, "Sprout Keeper");  // (Critter Catch milestones)
  assert.equal(mine.journal.lv, undefined);
  assert.equal(mine.away, undefined);  // SprigCast just posted: it's there
  // the level each critter was caught at: kept beside the journal, only well-formed, gone when it's sent without
  const journals = (lv) => call(env, "/v1/journals", { method: "POST", token: sprig,
    body: { keepers: { 7: { name: "Fern", v: (1n << 1n).toString(16), g: "", title: "Sprout Keeper", lv } } } });
  await journals("1f");
  assert.equal((await (await call(env, "/v1/state", { token: fern })).json()).journal.lv, "1f");
  await journals("<b>");
  assert.equal((await (await call(env, "/v1/state", { token: fern })).json()).journal.lv, undefined);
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

test("the setup page hears when SprigCast connects, connects again and disconnects", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const status = async () => (await call(env, "/v1/pair/status", { token: owner })).json();
  const pair = async () => {
    const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
    return (await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json()).key;
  };
  assert.equal((await call(env, "/v1/pair/status", { token: await jwt({ role: "viewer" }) })).status, 403);
  assert.equal((await call(env, "/v1/pair/status")).status, 403);
  assert.deepEqual(await status(), { paired: false, pairedAt: 0, seen: 0, hide: [] });
  const first = await pair();
  const one = await status();
  assert.ok(one.paired && one.pairedAt > 0 && one.seen >= one.pairedAt);
  assert.equal("key" in one, false);  // the page never sees the key
  await new Promise((done) => setTimeout(done, 5));
  const second = await pair();
  assert.ok((await status()).pairedAt > one.pairedAt);
  // the computer it was on before can't disconnect the new one
  assert.equal((await call(env, "/v1/unpair", { method: "POST", token: `42.${first}` })).status, 401);
  assert.equal((await status()).paired, true);
  assert.equal((await call(env, "/v1/unpair", { method: "POST", token: `42.${second}` })).status, 200);
  assert.equal((await status()).paired, false);
  assert.equal((await call(env, "/v1/picks", { token: `42.${second}` })).status, 401);
});

test("a SprigCast paired before the helper kept when still counts as connected", async () => {
  const data = new ChannelData(new Storage());
  await data.storage.put("key", "an older key");
  await data.touch(5);
  assert.deepEqual(await data.pairing(), { paired: true, pairedAt: 0, seen: 5, hide: [], setup: {} });
});

test("what the streamer hides never reaches a viewer, live or when the extension opens", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const fern = await jwt({ role: "viewer", user_id: "7" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const sprig = `42.${key}`;
  const full = { on: ["break_guard", "chat_points", "fan_crown", "punishments"], punish: { menu: [] },
                 stream: { end_at: 5 }, boards: { fan_crown: { rows: [["Fern", 3]] }, chat_points: { rows: [["Fern", 9]] } } };
  await call(env, "/v1/snapshot", { method: "POST", token: sprig, body: full });
  await call(env, "/v1/commands", { method: "POST", token: sprig, body: { commands: [["hug", "a hug", "", 0]] } });
  await call(env, "/v1/points", { method: "POST", token: sprig, body: { viewers: { 7: [1, 9, 9] } } });
  const seen = async () => (await call(env, "/v1/state", { token: fern })).json();
  assert.deepEqual((await seen()).snapshot, full);
  const set = (token, body) => call(env, "/v1/settings", { method: "POST", token, body });
  assert.equal((await set(fern, { hide: ["commands"] })).status, 403);
  assert.equal((await set(owner, "nonsense")).status, 400);
  assert.equal((await set(owner, "null")).status, 400);
  const hide = ["punishments", "break_guard", "commands", "chat_points", "made up"];
  assert.deepEqual((await (await set(owner, { hide })).json()).hide, ["break_guard", "punishments", "commands", "chat_points"]);
  const less = await seen();
  assert.deepEqual(less.snapshot, { on: ["fan_crown"], boards: { fan_crown: { rows: [["Fern", 3]] } } });
  assert.equal(less.commands, undefined);
  assert.equal(less.points, null);
  assert.equal(without(JSON.stringify(full), ["fan_crown"]).includes("Fan"), false);
  // SprigCast's next update stays without them, and they come back when switched on again
  await call(env, "/v1/snapshot", { method: "POST", token: sprig, body: full });
  assert.deepEqual((await seen()).snapshot.on, ["fan_crown"]);
  await set(owner, { hide: [] });
  const back = await seen();
  assert.deepEqual(back.snapshot, full);
  assert.equal(back.commands.length, 1);
  assert.equal(back.points.rank, 1);
});

test("each viewer sees only their own level", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const send = (levels) => call(env, "/v1/points", { method: "POST", token: `42.${key}`, body: { viewers: {}, levels } });
  const seen = async (user_id) => (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id }) })).json();
  await send({ 7: [2, 2, 10, 200, 260], 8: [1, 2, 3], x: [1, 1, 1, 1, 1] });
  assert.deepEqual((await seen("7")).level, { rank: 2, level: 2, into: 10, next: 200, xp: 260 });
  assert.equal((await seen("8")).level, undefined);
  assert.equal((await seen(undefined)).level, undefined);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["levels"] } });
  assert.equal((await seen("7")).level, undefined);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: [] } });
  await send({ 7: [0, 0, 0, 0, 0] });
  assert.equal((await seen("7")).level, undefined);
});

test("Canopy Quiz: each viewer sees only their own place, and Final Bloom answers are checked and private", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const app = `42.${key}`;
  const send = (quiz) => call(env, "/v1/points", { method: "POST", token: app, body: { viewers: {}, quiz } });
  const seen = async (user_id) => (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id }) })).json();
  await send({ 7: [3, -150, 12, 900], 8: [1, 2], 9: [1, 1.5, 0, 0] });
  assert.deepEqual((await seen("7")).quiz, { rank: 3, score: -150, monthRank: 12, month: 900 });
  assert.equal((await seen("8")).quiz, undefined);
  assert.equal((await seen("9")).quiz, undefined);
  const act = async (user_id, body) => call(env, "/v1/act", { method: "POST", body,
                                                               token: await jwt({ role: "viewer", user_id }) });
  assert.equal((await act("7", { kind: "answer", text: "Mars" })).status, 409);  // no round named
  assert.equal((await act("7", { kind: "answer", round: "ab12f", text: "  wh\u0000at is Mars".padEnd(90, "s") })).status, 200);
  assert.equal((await act("8", { kind: "answer", round: "ab12f", wager: 300 })).status, 200);
  assert.equal((await act("9", { kind: "answer", round: "ab12f", wager: -5 })).status, 409);  // not a wager, no text
  const { acts } = await (await call(env, "/v1/picks", { token: app })).json();
  assert.deepEqual(acts.map(({ at, ...row }) => row), [
    { user: "7", kind: "answer", round: "ab12f", text: "wh at is Mars".padEnd(60, "s") },
    { user: "8", kind: "answer", round: "ab12f", wager: 300 }]);
  await call(env, "/v1/snapshot", { method: "POST", token: app, body: { on: ["canopy_quiz"], quiz: { id: "ab12" } } });
  assert.equal(JSON.stringify(await seen("9")).includes("Mars"), false);  // nobody else ever sees an answer
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["canopy_quiz"] } });
  assert.equal((await seen("7")).quiz, undefined);
  assert.equal((await seen("7")).snapshot.quiz, undefined);
  assert.equal((await act("9", { kind: "answer", round: "ab12f", text: "Mars" })).status, 409);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: [] } });
  await send({ 7: [0, 0, 0, 0] });
  assert.equal((await seen("7")).quiz, undefined);
});

test("the setup page hears what's on in SprigCast, and viewers don't", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const parts = { fan_crown: [false, "Not installed."], levels: [true, ""], made_up: [true, ""], roll_call: "nonsense",
                  word_bloom: ["yes", "x".repeat(500)] };
  assert.equal((await call(env, "/v1/setup", { method: "POST", body: { parts } })).status, 401);
  assert.equal((await call(env, "/v1/setup", { method: "POST", token: `42.${key}`, body: { parts } })).status, 200);
  const { setup } = await (await call(env, "/v1/pair/status", { token: owner })).json();
  assert.deepEqual(setup, { fan_crown: [false, "Not installed."], levels: [true, ""], word_bloom: [false, "x".repeat(160)] });
  const seen = await (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id: "7" }) })).text();
  assert.equal(seen.includes("installed"), false);
  assert.equal((await call(env, "/v1/setup", { method: "POST", token: `42.${key}`, body: {} })).status, 200);
});

test("viewers' acts reach SprigCast once, checked and spaced, and each viewer hears only their own answer", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const app = `42.${key}`;
  const viewer = await jwt({ role: "viewer", user_id: "7" });
  const act = (token, body) => call(env, "/v1/act", { method: "POST", token, body });
  assert.equal((await act(await jwt({ role: "viewer" }), { kind: "catch" })).status, 403);  // not shared
  assert.equal((await act(viewer, { kind: "hack" })).status, 409);
  assert.equal((await act(viewer, { kind: "throw", id: "acorn", x: 4, y: -1 })).status, 200);
  assert.equal((await act(viewer, { kind: "catch" })).status, 409);  // too soon after the last
  const { picks, acts } = await (await call(env, "/v1/picks", { token: app })).json();
  assert.deepEqual(picks, []);
  assert.equal(acts.length, 1);
  assert.deepEqual([acts[0].user, acts[0].kind, acts[0].id, acts[0].x, acts[0].y], ["7", "throw", "acorn", 1, 0]);
  assert.deepEqual((await (await call(env, "/v1/picks", { token: app })).json()).acts, []);
  await call(env, "/v1/told", { method: "POST", token: app, body: { told: { 7: "Your acorn flew!", 8: "Nope" } } });
  assert.equal((await (await call(env, "/v1/told", { token: viewer })).json()).told.text, "Your acorn flew!");
  const other = await jwt({ role: "viewer", user_id: "9" });
  assert.equal((await (await call(env, "/v1/told", { token: other })).json()).told, null);
  assert.equal((await call(env, "/v1/told", { method: "POST", body: { told: {} } })).status, 401);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["word_bloom"] } });
  assert.equal((await act(other, { kind: "guess", word: "Bloom!" })).status, 409);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: [] } });
  assert.equal((await act(other, { kind: "meme", id: "moplet" })).status, 409);  // no caption
});

test("the lists and Next Stream's times reach viewers, live or not, unless hidden", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const app = `42.${key}`;
  const extras = { requests: [["r1", "Sing a song", 500]], throws: [["acorn", "Acorn", 50]], quotes: [[1, "hi"]],
                   other: "never kept" };
  assert.equal((await call(env, "/v1/extras", { method: "POST", token: app, body: extras })).status, 200);
  assert.equal((await call(env, "/v1/schedule", { method: "POST", token: app,
                                                   body: { next: 1900000000, slots: [1900000000, "x"], label: "On next" } })).status, 200);
  const seen = async () => (await call(env, "/v1/state", { token: await jwt({ role: "viewer" }) })).json();
  let state = await seen();
  assert.deepEqual(state.requests, extras.requests);
  assert.deepEqual(state.throws, extras.throws);
  assert.equal(state.other, undefined);
  assert.deepEqual(state.schedule, { next: 1900000000, slots: [1900000000], label: "On next" });
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["requests", "next_stream"] } });
  state = await seen();
  assert.equal(state.requests, undefined);
  assert.equal(state.schedule, undefined);
  assert.deepEqual(state.quotes, [[1, "hi"]]);
  assert.equal((await call(env, "/v1/extras", { method: "POST", token: app, body: { quotes: "x".repeat(20000) } })).status, 413);
});

test("a Bits purchase plays once, only with Twitch's receipt for that viewer and that kind of act", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const viewer = await jwt({ role: "viewer", user_id: "7" });
  const act = (body) => call(env, "/v1/act", { method: "POST", token: viewer, body });
  const receipt = (sku, amount, tx = "tx-1", userId = "7") => signJwt({ topic: "bits_transaction_receipt",
    exp: Math.floor(Date.now() / 1000) + 60, data: { transactionId: tx, userId,
      product: { sku, cost: { amount, type: "bits" } } } }, SECRET);
  assert.equal((await act({ kind: "throw", id: "mud", x: 0.5, y: 0.5, bits: 500 })).status, 200);  // made-up Bits: none
  assert.equal((await act({ kind: "throw", id: "mud", receipt: "nonsense" })).status, 403);
  assert.equal((await act({ kind: "throw", id: "mud", receipt: await receipt("throw-50", 50, "tx-1", "8") })).status, 403);
  assert.equal((await act({ kind: "catch", receipt: await receipt("throw-50", 50) })).status, 409);  // another kind
  assert.equal((await act({ kind: "throw", id: "mud", x: 0.2, y: 0.3, receipt: await receipt("throw-50", 50) })).status, 200);
  assert.equal((await act({ kind: "throw", id: "mud", receipt: await receipt("throw-50", 50) })).status, 409);  // used
  const { acts } = await (await call(env, "/v1/picks", { token: `42.${key}` })).json();
  assert.deepEqual(acts.map((a) => a.bits), [undefined, 50]);
  // Snap the Streamer: snap-<n> pays for a webcam meme only
  assert.equal((await act({ kind: "meme", id: "c:moplet", top: "a", receipt: await receipt("snap-100", 100, "tx-2") })).status, 409);
  assert.equal((await act({ kind: "meme", id: "cam", top: "a", receipt: await receipt("throw-100", 100, "tx-3") })).status, 409);
  assert.equal((await act({ kind: "meme", id: "cam", top: "a", receipt: await receipt("snap-100", 100, "tx-4") })).status, 200);
  const other = await jwt({ role: "viewer", user_id: "9" });  // (a free act waits a moment after one's last)
  assert.equal((await call(env, "/v1/act", { method: "POST", token: other,
    body: { kind: "meme", id: "cam", top: "a", saved: true } })).status, 200);
  const snaps = (await (await call(env, "/v1/picks", { token: `42.${key}` })).json()).acts;
  assert.deepEqual(snaps.map((a) => [a.id, a.bits, a.saved]), [["cam", 100, undefined], ["cam", undefined, true]]);
});

test("a game's boost goes through for Bits or as one SprigCast saved, for a game that has boosts", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const viewer = await jwt({ role: "viewer", user_id: "7" });
  const act = (body) => call(env, "/v1/act", { method: "POST", token: viewer, body });
  const receipt = (sku, amount, tx) => signJwt({ topic: "bits_transaction_receipt",
    exp: Math.floor(Date.now() / 1000) + 60, data: { transactionId: tx, userId: "7",
      product: { sku, cost: { amount, type: "bits" } } } }, SECRET);
  assert.equal((await act({ kind: "boost", part: "word_bloom", id: "hint" })).status, 409);  // for Bits
  assert.equal((await act({ kind: "boost", part: "roulette", id: "spin", receipt: await receipt("boost-50", 50, "b0") })).status, 409);
  assert.equal((await act({ kind: "boost", part: "word_bloom", id: "hint", receipt: await receipt("throw-50", 50, "b1") })).status, 409);
  assert.equal((await act({ kind: "boost", part: "word_bloom", id: "Hint!", receipt: await receipt("boost-50", 50, "b2") })).status, 200);
  const other = await jwt({ role: "viewer", user_id: "8" });  // (a viewer's own acts without Bits are 2 s apart)
  assert.equal((await call(env, "/v1/act", { method: "POST", token: other,
    body: { kind: "boost", part: "pond_cast", id: "cast", saved: true, bits: 999 } })).status, 200);
  const third = await jwt({ role: "viewer", user_id: "9" });  // (user 2026-12-26: "cast on the extension uses points")
  assert.equal((await call(env, "/v1/act", { method: "POST", token: third,
    body: { kind: "boost", part: "pond_cast", id: "cast", points: true } })).status, 200);
  const fourth = await jwt({ role: "viewer", user_id: "10" });  // Pond Cast's bait shop: points only, 1 to 25
  assert.equal((await call(env, "/v1/act", { method: "POST", token: fourth, body: { kind: "bait", id: "worm", n: 26 } })).status, 409);
  assert.equal((await call(env, "/v1/act", { method: "POST", token: fourth, body: { kind: "bait", id: "Glow Bug!", n: 5 } })).status, 200);
  const { acts } = await (await call(env, "/v1/picks", { token: `42.${key}` })).json();
  assert.deepEqual(acts.map((a) => [a.kind, a.part, a.id, a.bits, a.saved, a.points]),
    [["boost", "word_bloom", "hint", 50, undefined, undefined], ["boost", "pond_cast", "cast", undefined, true, undefined],
     ["boost", "pond_cast", "cast", undefined, undefined, true], ["bait", undefined, "glowbug", undefined, undefined, undefined]]);
  assert.equal(acts[3].n, 5);
});

test("each viewer sees only their own fish Dex, unless Pond Cast is hidden", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const pond = { 7: { v: "1f", n: 5, of: 263, best: [3, 41] }, 8: { v: "not hex", n: 1, of: 263, best: [] },
                 9: { v: "1", n: 1, of: 263, best: ["x", 2], more: "dropped" } };
  assert.equal((await call(env, "/v1/points", { method: "POST", token: `42.${key}`, body: { viewers: {}, pond } })).status, 200);
  const state = async (id) => (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id: id }) })).json();
  assert.deepEqual((await state("7")).pond, { v: "1f", n: 5, of: 263, best: [3, 41] });
  assert.equal((await state("8")).pond, undefined);
  assert.deepEqual((await state("9")).pond, { v: "1", n: 1, of: 263, best: [] });
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["pond_cast"] } });
  assert.equal((await state("7")).pond, undefined);
});

test("each viewer sees only their own Pouch, medals and Stamp Card, and a stamp can be bought", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const send = (acorn) => call(env, "/v1/points", { method: "POST", token: `42.${key}`, body: { viewers: {}, acorn } });
  const seen = async (user_id) => (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id }) })).json();
  await send({ 7: { p: [["acorn", 9], ["sp:owl", 1], ["<b>", 2]], m: [["acorn", "gold", 17], ["mud", "shiny", 3]],
                    s: [3, 5, 0, 1], g: 1 }, x: { p: [] } });
  assert.deepEqual((await seen("7")).acorn, { p: [["acorn", 9], ["sp:owl", 1]], m: [["acorn", "gold", 17]], s: [3, 5, 0, 1], g: 1 });
  assert.equal((await seen("8")).acorn, undefined);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["acorn_toss"] } });
  assert.equal((await seen("7")).acorn, undefined);
  await send({ 7: { p: [["acorn", 9], ["snap", 2]], m: [], s: [0, 5, 0, 0], g: 0 } });  // a saved Snap the Streamer
  assert.deepEqual((await seen("7")).acorn, { p: [["snap", 2]] });  // still seen with only Acorn Toss hidden
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["acorn_toss", "critter_memes"] } });
  assert.equal((await seen("7")).acorn, undefined);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: [] } });
  await send({ 7: null });
  assert.equal((await seen("7")).acorn, undefined);
  const viewer = await jwt({ role: "viewer", user_id: "7" });
  const receipt = await signJwt({ topic: "bits_transaction_receipt", exp: Math.floor(Date.now() / 1000) + 60,
    data: { transactionId: "tx-s", userId: "7", product: { sku: "throw-50", cost: { amount: 50, type: "bits" } } } }, SECRET);
  assert.equal((await call(env, "/v1/act", { method: "POST", token: viewer, body: { kind: "stamp", receipt } })).status, 200);
  const later = await jwt({ role: "viewer", user_id: "9" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: later,
    body: { kind: "throw", id: "acorn", n: 10, note: "hi", pouch: true } })).status, 200);
  const { acts } = await (await call(env, "/v1/picks", { token: `42.${key}` })).json();
  assert.deepEqual(acts.map((a) => [a.kind, a.bits, a.n, a.pouch]), [["stamp", 50, undefined, undefined],
                                                                     ["throw", undefined, 10, true]]);
});

test("the streamer's own throwables' small pictures reach viewers, pictures only, unless Acorn Toss is hidden", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const app = `42.${key}`;
  const good = "data:image/webp;base64,UklGRg==";
  const body = { throws: { "my:Tomato": good, "my:Bad": "javascript:alert(1)", "my:Big": `data:image/png;base64,${"A".repeat(13000)}`,
                           acorn: good } };
  assert.equal((await call(env, "/v1/pictures", { method: "POST", token: app, body })).status, 200);
  const seen = async () => (await call(env, "/v1/pictures", { token: await jwt({ role: "viewer" }) })).json();
  assert.deepEqual(await seen(), { throws: { "my:Tomato": good }, memes: {} });
  assert.equal((await call(env, "/v1/pictures", {})).status, 401);
  assert.equal((await call(env, "/v1/pictures", { method: "POST", token: "42.wrong", body })).status, 401);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["acorn_toss"] } });
  assert.deepEqual(await seen(), { throws: {}, memes: {} });
});

test("Critter Memes' own pictures come with Acorn Toss's, inside the same limit, unless Critter Memes is hidden", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const app = `42.${key}`;
  const good = "data:image/webp;base64,UklGRg==";
  const body = { throws: { "my:Tomato": good }, memes: { "my:Cat": good, "my:Bad": "javascript:alert(1)", cam: good } };
  assert.equal((await call(env, "/v1/pictures", { method: "POST", token: app, body })).status, 200);
  const seen = async () => (await call(env, "/v1/pictures", { token: await jwt({ role: "viewer" }) })).json();
  assert.deepEqual(await seen(), { throws: { "my:Tomato": good }, memes: { "my:Cat": good } });
  // both lists count toward one body limit: a body past MAX_PICTURES is turned away whole
  const big = `data:image/webp;base64,${"A".repeat(11000)}`;
  const many = (n) => Object.fromEntries(Array.from({ length: n }, (_, i) => [`my:P${i}`, big]));
  const tooBig = { throws: many(6), memes: many(6) };
  assert.ok(JSON.stringify(tooBig).length > MAX_PICTURES);
  assert.equal((await call(env, "/v1/pictures", { method: "POST", token: app, body: tooBig })).status, 413);
  assert.deepEqual(await seen(), { throws: { "my:Tomato": good }, memes: { "my:Cat": good } });
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["critter_memes"] } });
  assert.deepEqual(await seen(), { throws: { "my:Tomato": good }, memes: {} });
});

test("a meme act keeps its mood, letters only", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const viewer = await jwt({ role: "viewer", user_id: "7" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: viewer,
    body: { kind: "meme", id: "c:moplet", mood: "Shocked!<b>", top: "hi" } })).status, 200);
  const { acts } = await (await call(env, "/v1/picks", { token: `42.${key}` })).json();
  assert.deepEqual(acts.map((a) => [a.kind, a.id, a.mood, a.top]), [["meme", "c:moplet", "shockedb", "hi"]]);
});

test("a viewer picks one starter critter once, sees their own partner, and triggers a punishment for points", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const sprig = `42.${key}`;
  const fern = await jwt({ role: "viewer", user_id: "7" });
  await call(env, "/v1/snapshot", { method: "POST", token: sprig, body: { starters: [1, 4, 7], on: ["chat_walkers", "punishments"],
    punish: { menu: [["Blackout", 500, "effect"]], pts: 1 } } });
  const pick = (body) => call(env, "/v1/pick", { method: "POST", token: fern, body });
  assert.equal((await pick({ num: 2, starter: true })).status, 409);  // not one of the three
  assert.equal((await pick({ num: 4, starter: true, glimmer: true })).status, 409);
  assert.equal((await pick({ num: 4, starter: true })).status, 200);
  assert.deepEqual((await (await call(env, "/v1/picks", { token: sprig })).json()).picks,
    [{ user: "7", name: "", num: 4, glimmer: false, starter: true }]);
  const partner = { key: "cinderpup", num: 4, glimmer: false, level: 3, xp: [20, 90], next: "bellowhound", at: 16 };
  await call(env, "/v1/points", { method: "POST", token: sprig, body: { viewers: {},
    partners: { 7: { ...partner, more: "dropped" }, 8: { key: "<b>", num: 1, level: 1, xp: [0, 1] } } } });
  const state = async (id) => (await call(env, "/v1/state", { token: await jwt({ role: "viewer", user_id: id }) })).json();
  assert.deepEqual((await state("7")).partner, partner);
  assert.equal((await state("8")).partner, undefined);
  assert.equal((await pick({ num: 1, starter: true })).status, 409);  // once only
  // its battle side rides along; anything misshapen is left out, never the whole partner
  const battle = { type: "Ember / Stone", stats: [55, 60, 40, 65], moves: [["Tackle", "Plain", "strike", 40], ["Ember Nip", "Ember", "strike", 45]],
                   learned: [["Tackle", "Plain", "strike", 40], ["Ember Nip", "Ember", "strike", 45], ["Quick Step", "Plain", "swift", 0]],
                   bond: 3, touch: "sparkle" };
  await call(env, "/v1/points", { method: "POST", token: sprig, body: { viewers: {},
    partners: { 7: { ...partner, ...battle, moves: [...battle.moves, ["<i>", "Ember", "strike", 1], "x"] },
                8: { ...partner, type: "<b>", stats: [1, 2], bond: -1, touch: 5 } } } });
  assert.deepEqual((await state("7")).partner, { ...partner, ...battle });
  assert.deepEqual((await state("8")).partner, partner);
  // a fighting viewer's own fight: asked for alone, dropped when SprigCast says it's over, and a move goes on free
  const fight = { fight: "1234-1", you: { name: "fern", level: 12, types: ["Ember"] },
                  foe: { name: "<b>moth", level: 14, types: ["Moss", "Stone"] },
                  moves: [["Tackle", "Plain", "strike", 40], ["Ember Nip", "Ember", "strike", 45]] };
  await call(env, "/v1/points", { method: "POST", token: sprig, body: { viewers: {}, fights: { 7: fight, 8: { fight: "x" } } } });
  const fightOf = async (id) => (await (await call(env, "/v1/fight", { token: await jwt({ role: "viewer", user_id: id }) })).json()).fight;
  assert.deepEqual(await fightOf("7"), { ...fight, foe: { ...fight.foe, name: "b moth" } });
  assert.equal(await fightOf("8"), null);
  const wren = await jwt({ role: "viewer", user_id: "10" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: wren, body: { kind: "move", round: "1234-1", move: "<i>" } })).status, 409);
  await call(env, "/v1/points", { method: "POST", token: sprig, body: { viewers: {}, fights: { 7: null } } });
  assert.equal(await fightOf("7"), null);
  const lark = await jwt({ role: "viewer", user_id: "11" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: lark, body: { kind: "move", round: "1234-1", move: "Ember Nip" } })).status, 200);
  assert.deepEqual((await (await call(env, "/v1/picks", { token: sprig })).json()).acts.map((a) => [a.kind, a.round, a.move]),
    [["move", "1234-1", "Ember Nip"]]);
  // swapping a move is free and needs two different move names
  const dove = await jwt({ role: "viewer", user_id: "12" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: dove, body: { kind: "swap", out: "Tackle", in: "Tackle" } })).status, 409);
  const crow = await jwt({ role: "viewer", user_id: "13" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: crow, body: { kind: "swap", out: "Tackle", in: "Quick Step" } })).status, 200);
  assert.deepEqual((await (await call(env, "/v1/picks", { token: sprig })).json()).acts.map((a) => [a.kind, a.out, a.in]),
    [["swap", "Tackle", "Quick Step"]]);
  // a team is one to three [number, glimmer], each critter once
  const teamA = await jwt({ role: "viewer", user_id: "914" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: teamA, body: { kind: "team", team: [[1, false], [1, false]] } })).status, 409);
  const teamB = await jwt({ role: "viewer", user_id: "915" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: teamB, body: { kind: "team", team: [[1, false], [2, false], [3, true], [4, false]] } })).status, 409);
  const teamC = await jwt({ role: "viewer", user_id: "916" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: teamC, body: { kind: "team", team: [[48, true], [1, false], [1, true]] } })).status, 200);
  assert.deepEqual((await (await call(env, "/v1/picks", { token: sprig })).json()).acts.map((a) => [a.kind, a.team]),
    [["team", [[48, true], [1, false], [1, true]]]]);
  // Send Partner is free: it goes to SprigCast marked, and Bits can't be spent on it
  const moth = await jwt({ role: "viewer", user_id: "9" });
  assert.equal((await call(env, "/v1/act", { method: "POST", token: moth, body: { kind: "catch", partner: true } })).status, 200);
  assert.deepEqual((await (await call(env, "/v1/picks", { token: sprig })).json()).acts.map((a) => [a.kind, a.partner]), [["catch", true]]);
  // the Basket shop: a buy for points carries its kind and count, a bag throw its kind; nothing else gets through
  const finch = await jwt({ role: "viewer", user_id: "14" });
  const shop = (body, token = finch) => call(env, "/v1/act", { method: "POST", token, body: { kind: "catch", ...body } });
  assert.equal((await shop({ buy: "Honey!" })).status, 409);
  assert.equal((await shop({ buy: "honey", n: 26 })).status, 409);
  assert.equal((await shop({ jar: 5 })).status, 409);
  assert.equal((await shop({ use: "Dew berry" })).status, 409);
  assert.equal((await shop({ buy: "honey", n: 2 })).status, 200);
  assert.equal((await shop({ jar: "moon" }, await jwt({ role: "viewer", user_id: "15" }))).status, 200);
  assert.deepEqual((await (await call(env, "/v1/picks", { token: sprig })).json()).acts.map((a) => [a.kind, a.buy, a.n, a.jar]),
    [["catch", "honey", 2, undefined], ["catch", undefined, undefined, "moon"]]);
  // a punishment for points: the row and its cost go to SprigCast; Bits can't pay for a streamer's own line
  assert.equal((await call(env, "/v1/act", { method: "POST", token: fern, body: { kind: "punish", id: "x", cost: 500 } })).status, 409);
  assert.equal((await call(env, "/v1/act", { method: "POST", token: fern, body: { kind: "punish", id: 0, cost: 500 } })).status, 200);
  const { acts } = await (await call(env, "/v1/picks", { token: sprig })).json();
  assert.deepEqual(acts.map((a) => [a.kind, a.id, a.cost]), [["punish", 0, 500]]);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["chat_walkers"] } });
  const hidden = await state("7");
  assert.equal(hidden.partner, undefined);
  assert.equal(hidden.snapshot.starters, undefined);
});

test("a drawing waits apart from the acts, is taken once by SprigCast, and Bits pay only for a Big Card or Spotlight", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const sprig = `42.${key}`;
  const viewer = (id) => jwt({ role: "viewer", user_id: id });
  const act = async (id, body) => call(env, "/v1/act", { method: "POST", token: await viewer(id), body });
  const receipt = (sku, amount, tx, userId) => signJwt({ topic: "bits_transaction_receipt",
    exp: Math.floor(Date.now() / 1000) + 60, data: { transactionId: tx, userId,
      product: { sku, cost: { amount, type: "bits" } } } }, SECRET);
  const picture = `data:image/webp;base64,${"A".repeat(20000)}`;
  assert.equal((await act("1", { kind: "drawing", style: "corner", picture })).status, 200);  // points
  assert.equal((await act("2", { kind: "drawing", style: "card", picture })).status, 409);  // Bits only
  assert.equal((await act("3", { kind: "drawing", style: "corner", picture,
    receipt: await receipt("draw-250", 250, "d1", "3") })).status, 200);  // Bits on a Small Corner: a Big Card
  assert.equal((await act("4", { kind: "drawing", style: "spotlight", picture,
    receipt: await receipt("snap-500", 500, "d2", "4") })).status, 409);  // another kind of product
  assert.equal((await act("5", { kind: "drawing", style: "spotlight", picture,
    receipt: await receipt("draw-500", 500, "d3", "5") })).status, 200);
  assert.equal((await act("6", { kind: "drawing", style: "card", picture, saved: true })).status, 200);  // a saved turn
  assert.equal((await act("7", { kind: "drawing", style: "corner", picture: "javascript:alert(1)" })).status, 409);
  assert.equal((await act("8", { kind: "drawing", style: "corner", picture: `data:image/webp;base64,${"A".repeat(40000)}` })).status, 413);
  assert.equal((await act("9", { kind: "meme", id: "cam", top: "x".repeat(5000) })).status, 413);  // only a drawing is big
  // Bits already used are never lost at the helper: a bad, too big or unstyled paid drawing still makes a row
  // (no picture), so SprigCast saves the turn
  assert.equal((await act("10", { kind: "drawing", style: "card", picture: "javascript:alert(1)",
    receipt: await receipt("draw-250", 250, "d4", "10") })).status, 200);
  assert.equal((await act("11", { kind: "drawing", style: "spotlight", picture: `data:image/webp;base64,${"A".repeat(60000)}`,
    receipt: await receipt("draw-500", 500, "d5", "11") })).status, 200);
  assert.equal((await act("12", { kind: "drawing", style: "huge", picture,
    receipt: await receipt("draw-250", 250, "d6", "12") })).status, 200);
  const { acts: all } = await (await call(env, "/v1/picks", { token: sprig })).json();
  assert.deepEqual(all.map((a) => [a.user, a.style, a.bits, a.saved, a.id ? "kept" : ""]),
    [["1", "corner", undefined, undefined, "kept"], ["3", "card", 250, undefined, "kept"],
     ["5", "spotlight", 500, undefined, "kept"], ["6", "card", undefined, true, "kept"],
     ["10", "card", 250, undefined, ""], ["11", "spotlight", 500, undefined, ""], ["12", "card", 250, undefined, "kept"]]);
  assert.ok(all.every((a) => a.picture === undefined));  // never in the act row
  const acts = all.filter((a) => a.id && a.user !== "3" && a.user !== "12");
  assert.ok(acts.every((a) => /^[A-Za-z0-9_-]{16}$/.test(a.id)));
  const take = (id, token = sprig) => call(env, `/v1/drawing?id=${id}`, { token });
  assert.equal((await take(acts[0].id, await viewer("1"))).status, 401);  // only the paired SprigCast
  assert.deepEqual(await (await take(acts[0].id)).json(), { picture });
  assert.equal((await take(acts[0].id)).status, 404);  // taken once: gone from the helper
  // a drawing nobody took goes after ten minutes
  const data = env.CHANNELS.get("42").obj.data;
  await data.keepDrawing(picture, Date.now() + 11 * 60 * 1000);
  assert.equal(await data.storage.get(`drawing:${acts[1].id}`), undefined);
  assert.equal((await data.storage.get("drawings")).length, 1);
});

test("a lone drawing nobody takes is gone after ten minutes, with no other drawing coming", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const picture = `data:image/webp;base64,${"A".repeat(2000)}`;
  const start = Date.now();
  assert.equal((await call(env, "/v1/act", { method: "POST", token: await jwt({ role: "viewer", user_id: "1" }),
    body: { kind: "drawing", style: "corner", picture } })).status, 200);
  const obj = env.CHANNELS.get("42").obj;
  const storage = obj.state.storage;
  const [[id]] = await storage.get("drawings");
  assert.ok(storage.alarm <= start + DRAWING_KEEP_MS + 1000);  // the alarm comes by the time it's due
  const realNow = Date.now;
  try {
    Date.now = () => start + DRAWING_KEEP_MS + 1000;
    await obj.alarm();
  } finally {
    Date.now = realNow;
  }
  assert.equal(await storage.get(`drawing:${id}`), undefined);
  assert.deepEqual(await storage.get("drawings"), []);
  assert.ok(storage.alarm > start + 29 * 24 * 3600 * 1000);  // back to the 30 day forget
});

test("Lucky Leaf Wheel acts are free and checked for shape", async () => {
  const env = makeEnv();
  const owner = await jwt({ role: "broadcaster" });
  const { code: made } = await (await call(env, "/v1/pair/start", { method: "POST", token: owner })).json();
  const { key } = await (await call(env, "/v1/pair/finish", { method: "POST", body: { code: made } })).json();
  const app = `42.${key}`;
  const act = (id, body) => jwt({ role: "viewer", user_id: id }).then((token) => call(env, "/v1/act", { method: "POST", token, body }));
  assert.equal((await call(env, "/v1/act", { method: "POST", token: await jwt({ role: "viewer" }), body: { kind: "wheel", do: "letter", value: "T", round: "ab1" } })).status, 403);
  assert.equal((await act("1", { kind: "wheel", do: "letter", value: "T" })).status, 409);  // no puzzle named
  assert.equal((await act("2", { kind: "wheel", do: "letter", value: "t", round: "ab1" })).status, 409);
  assert.equal((await act("3", { kind: "wheel", do: "hack", value: "T", round: "ab1" })).status, 409);
  assert.equal((await act("4", { kind: "wheel", do: "buy", value: "T", round: "ab1" })).status, 409);
  assert.equal((await act("5", { kind: "wheel", do: "solve", value: "  ", round: "ab1" })).status, 409);
  assert.equal((await act("6", { kind: "wheel", do: "pick", value: "C D M", round: "ab1" })).status, 409);
  assert.equal((await act("7", { kind: "wheel", do: "letter", value: "T", round: "ab1" })).status, 200);
  assert.equal((await act("8", { kind: "wheel", do: "solve", value: "  a stitch\u0007 in time " + "x".repeat(90), round: "ab1" })).status, 200);
  assert.equal((await act("9", { kind: "wheel", do: "pick", value: "c, d, m, a", round: "ab1" })).status, 200);
  assert.equal((await act("10", { kind: "wheel", do: "join" })).status, 200);
  const { acts } = await (await call(env, "/v1/picks", { token: app })).json();
  assert.deepEqual(acts.map((a) => [a.user, a.kind, a.do, a.value, a.round]), [
    ["7", "wheel", "letter", "T", "ab1"], ["8", "wheel", "solve", ("a stitch  in time " + "x".repeat(90)).slice(0, 60), "ab1"],
    ["9", "wheel", "pick", "CDMA", "ab1"], ["10", "wheel", "join", undefined, ""]]);
  await call(env, "/v1/settings", { method: "POST", token: owner, body: { hide: ["wheel_puzzle"] } });
  assert.equal((await act("11", { kind: "wheel", do: "letter", value: "T", round: "ab1" })).status, 409);
});

test("one viewer's move taps in one fight stop at MOVES_A_FIGHT; a new fight starts over", async () => {
  const data = new ChannelData(new Storage());
  const tap = (i, round) => data.act("7", { kind: "move", round, move: "Tackle" }, 1000000 + i * 5000);
  for (let i = 0; i < MOVES_A_FIGHT; i += 1) assert.equal(await tap(i, "1234-1"), "");
  assert.match(await tap(MOVES_A_FIGHT, "1234-1"), /plenty of moves/);
  assert.equal(await tap(MOVES_A_FIGHT + 1, "1234-2"), "");
});

test("face and voice picks: a free one carries its id, a bad id or Bits on a free pick is refused, the switch hides it", async () => {
  const data = new ChannelData(new Storage());
  assert.equal(await data.act("7", { kind: "face", id: "glasses" }, 1000000), "");
  assert.equal(await data.act("7", { kind: "voice", id: "sleepy_sloth" }, 1010000), "");
  assert.equal(await data.act("7", { kind: "voice", id: "Not A Voice!" }, 1020000), "pick a voice");
  assert.equal(await data.act("7", { kind: "boost", part: "voices", id: "ghost" }, 1030000) === "not something the extension does", false);
  await data.storage.put("hide", ["voices"]);
  assert.equal(await data.act("7", { kind: "voice", id: "deep" }, 1040000), "the streamer turned this off");
});
