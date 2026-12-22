import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";
import { beforeEach, test } from "node:test";

import { makePass } from "../../signin-helper/pass.js";
import { LIMITS, MEMBER_CEILING, ceilingOf, costOf, monthOf, renewsAt } from "../limits.js";
import worker, { question } from "../worker.js";

const SECRET = "pass-secret";
const MONTH = monthOf(new Date());
const schema = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");

// D1's small API on a real SQLite, so the SQL itself is tested.
function fakeD1() {
  const db = new DatabaseSync(":memory:");
  db.exec(schema);
  const prepare = (sql) => {
    let values = {};
    const statement = {
      bind: (...given) => {
        values = Object.fromEntries(given.map((value, i) => [`?${i + 1}`, value]));
        return statement;
      },
      all: async () => ({ results: db.prepare(sql).all(values) }),
      first: async () => db.prepare(sql).get(values) ?? null,
    };
    return statement;
  };
  return { raw: db, prepare, batch: (jobs) => Promise.all(jobs.map((job) => job.all())) };
}

let env, calls, waiting;
const ctx = { waitUntil: (job) => waiting.push(job) };

function fakeClaude(reply = {}, status = 200) {
  calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, headers: init.headers, body: JSON.parse(init.body) });
    if (reply instanceof Error) throw reply;
    return new Response(JSON.stringify({ content: [{ type: "text", text: "Hi Fern!" }], stop_reason: "end_turn",
                                         usage: { input_tokens: 600, output_tokens: 60 }, ...reply }), { status });
  };
}

beforeEach(() => {
  waiting = [];
  env = { PASS_SECRET: SECRET, ANTHROPIC_API_KEY: "sk-ours", SPEND_CEILING_USD: "25", DB: fakeD1(),
          LIMITER: { limit: async () => ({ success: true }) } };
  fakeClaude();
});

const soon = () => Math.floor(Date.now() / 1000) + 600;
const good = { kind: "reply", system: "You are sprout.", text: "Fern: hi sprout", max_words: 30 };

async function send(body = good, { pass, path = "/v1/ask", method = "POST" } = {}) {
  pass ??= await makePass(SECRET, "42", ["ai"], soon());
  const init = { method, headers: { authorization: `Bearer ${pass}` } };
  if (method === "POST") init.body = typeof body === "string" ? body : JSON.stringify(body);
  const response = await worker.fetch(new Request(`https://ai.example${path}`, init), env, ctx);
  await Promise.all(waiting);
  return { status: response.status, body: await response.json() };
}
const usage = () => send(null, { path: "/v1/usage", method: "GET" });
const rows = (table) => env.DB.raw.prepare(`SELECT * FROM ${table}`).all().map((row) => ({ ...row }));

test("a member gets an answer, it's counted and its cost is added up", async () => {
  const { status, body } = await send();
  assert.equal(status, 200);
  assert.equal(body.text, "Hi Fern!");
  assert.deepEqual(body.left, { ...LIMITS, replies: LIMITS.replies - 1 });
  assert.deepEqual(rows("used"), [{ member: "42", month: MONTH, replies: 1, summaries: 0, notes: 0, cost: 90 }]);
  assert.deepEqual(rows("spent"), [{ month: MONTH, cost: 90 }]);
  await send();
  assert.equal(rows("used")[0].replies, 2);
  assert.equal(rows("spent")[0].cost, 180);
});

test("Claude is asked with our key, thinking off, and nothing Haiku 5.5 refuses", async () => {
  await send();
  const { url, headers, body } = calls[0];
  assert.equal(url, "https://api.anthropic.com/v1/messages");
  assert.equal(headers["x-api-key"], "sk-ours");
  assert.equal(body.model, "claude-haiku-5-5");
  assert.deepEqual(body.thinking, { type: "disabled" });
  assert.equal(body.temperature, undefined);
  assert.equal(body.max_tokens, 110);
  assert.ok(body.system.endsWith("You are sprout."));
  assert.deepEqual(body.messages, [{ role: "user", content: "Fern: hi sprout" }]);
});

test("no pass, a changed pass, a run-out pass or a pass without AI never reaches Claude", async () => {
  const fine = await makePass(SECRET, "42", ["ai"], soon());
  assert.equal((await send(good, { pass: "" })).status, 401);
  assert.equal((await send(good, { pass: `${fine.slice(0, -3)}AAA` })).status, 401);
  assert.equal((await send(good, { pass: await makePass("other", "42", ["ai"], soon()) })).status, 401);
  assert.equal((await send(good, { pass: await makePass(SECRET, "42", ["ai"], 5) })).status, 401);
  assert.deepEqual(await send(good, { pass: await makePass(SECRET, "42", ["harvest"], soon()) }),
                   { status: 403, body: { error: "not_a_member" } });
  assert.equal(calls.length, 0);
  assert.equal(rows("used").length, 0);
});

test("the last reply of the month goes out once, then it says used up; summaries still work", async () => {
  env.DB.raw.exec(`INSERT INTO used (member, month, replies) VALUES ('42', '${MONTH}', ${LIMITS.replies - 1})`);
  const both = await Promise.all([send(), send()]);
  assert.deepEqual(both.map((r) => r.status).sort(), [200, 429]);
  const { status, body } = await send();
  assert.equal(status, 429);
  assert.equal(body.error, "used_up");
  assert.equal(body.renews, renewsAt(new Date()));
  assert.equal((await send({ ...good, kind: "summary" })).status, 200);
  assert.equal(rows("used")[0].replies, LIMITS.replies);
});

test("last month's use doesn't count, and one member's use isn't another's", async () => {
  env.DB.raw.exec(`INSERT INTO used (member, month, replies) VALUES ('42', '2020-01', ${LIMITS.replies})`);
  env.DB.raw.exec(`INSERT INTO used (member, month, replies) VALUES ('7', '${MONTH}', ${LIMITS.replies})`);
  assert.equal((await send()).status, 200);
});

test("the spending ceiling pauses everyone, also a member who hasn't asked yet", async () => {
  env.DB.raw.exec(`INSERT INTO spent VALUES ('${MONTH}', 25000000)`);
  const { status, body } = await send();
  assert.equal(status, 503);
  assert.equal(body.error, "paused");
  assert.equal((await usage()).body.paused, true);
  assert.equal(calls.length, 0);
});

test("a member who already asked is paused by the ceiling too", async () => {
  await send();
  env.DB.raw.exec("UPDATE spent SET cost = 25000000");
  assert.equal((await send()).body.error, "paused");
  assert.equal(calls.length, 1);
});

test("a missing or broken ceiling means paused, never unlimited", async () => {
  for (const value of [undefined, "", "lots", "-5", "0"]) assert.equal(ceilingOf(value), 0);
  assert.equal(ceilingOf("25"), 25_000_000);
  delete env.SPEND_CEILING_USD;
  assert.equal((await send()).body.error, "paused");
});

test("one member can't cost more than their own ceiling", async () => {
  env.DB.raw.exec(`INSERT INTO used (member, month, cost) VALUES ('42', '${MONTH}', ${MEMBER_CEILING})`);
  assert.equal((await send()).body.error, "used_up");
  assert.equal((await usage()).body.left.replies, 0);
});

test("when Claude is busy the reply is handed back; our own key trouble reads as paused", async () => {
  fakeClaude({}, 529);
  assert.deepEqual(await send(), { status: 502, body: { error: "busy" } });
  fakeClaude({}, 402);
  assert.equal((await send()).body.error, "paused");
  assert.equal(rows("used")[0].replies, 0);
  assert.equal(rows("spent").length, 0);
});

test("no answer in time: handed back, but what it may have cost still counts toward the ceiling", async () => {
  fakeClaude(new DOMException("late", "TimeoutError"));
  assert.equal((await send()).status, 502);
  assert.equal(rows("used")[0].replies, 0);
  assert.ok(rows("spent")[0].cost > 0);
});

test("a declined question shows nothing", async () => {
  fakeClaude({ content: [{ type: "text", text: "partial" }], stop_reason: "refusal" });
  const { status, body } = await send();
  assert.equal(status, 200);
  assert.equal(body.text, "");
  assert.equal(body.declined, true);
});

test("questions are checked and kept short", () => {
  assert.equal(question({ ...good, max_words: 9999 }).tokens, 200);
  assert.equal(question({ ...good, kind: "summary", max_words: undefined }).tokens, 680);
  for (const bad of [null, {}, { ...good, kind: "constructor" }, { ...good, text: " " }, { ...good, text: "x".repeat(8001) },
                     { ...good, system: "x".repeat(4001) }, { ...good, system: 5 }]) assert.equal(question(bad), null);
});

test("bad JSON, a huge body, a wrong method and an unknown page are refused", async () => {
  assert.equal((await send("nope")).status, 400);
  assert.equal((await send("x".repeat(60_000))).status, 400);
  assert.equal((await send(null, { method: "GET" })).status, 405);
  assert.equal((await send(good, { path: "/v2" })).status, 404);
  assert.equal(calls.length, 0);
});

test("too many a minute, and a Worker with no secrets yet", async () => {
  env.LIMITER = { limit: async ({ key }) => ({ success: key !== "42" }) };
  assert.deepEqual(await send(), { status: 429, body: { error: "slow_down" } });
  delete env.ANTHROPIC_API_KEY;
  assert.equal((await send()).body.error, "not_set_up");
});

test("usage shows a full month before the first question", async () => {
  assert.deepEqual((await usage()).body, { left: LIMITS, limits: LIMITS, renews: renewsAt(new Date()), paused: false });
});

test("chat words never reach the log", async () => {
  const said = [];
  const real = console.log;
  console.log = (...words) => said.push(words.join(" "));
  try {
    fakeClaude({}, 500);
    await send({ ...good, text: "secretword" });
    env.DB.prepare = () => { throw new Error("near secretword"); };
    assert.equal((await send({ ...good, text: "secretword" })).status, 502);
  } finally {
    console.log = real;
  }
  assert.equal(said.length, 2);
  assert.ok(!said.join().includes("secretword"));
});

test("costs and months", () => {
  assert.equal(costOf({ input_tokens: 1_000_000, output_tokens: 1_000_000 }), 600_000);
  assert.equal(costOf(undefined), 0);
  assert.equal(renewsAt(new Date("2026-12-31T23:59:00Z")), Date.UTC(2027, 0, 1) / 1000);
  // a full month of normal use stays well under what a member pays, and under their own ceiling
  const month = LIMITS.replies * costOf({ input_tokens: 700, output_tokens: 60 }) +
    (LIMITS.summaries + LIMITS.notes) * costOf({ input_tokens: 2500, output_tokens: 250 });
  assert.ok(month < MEMBER_CEILING);
});

test("the join link goes where the setting says", async () => {
  env.JOIN_URL = "https://ko-fi.com/example/tiers";
  const response = await worker.fetch(new Request("https://ai.example/join"), env, ctx);
  assert.equal(response.status, 302);
  assert.equal(response.headers.get("location"), "https://ko-fi.com/example/tiers");
});
