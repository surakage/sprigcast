import assert from "node:assert/strict";
import { test } from "node:test";

import worker, { rolesToFeatures } from "../worker.js";
import { makePass, readPass } from "../pass.js";

const ROLES = JSON.stringify({ "111": ["ai"], "222": ["harvest"], "333": ["harvest_plus"], "444": ["ai", "harvest_plus"] });
const env = (over = {}) => ({
  DISCORD_CLIENT_ID: "d-id", DISCORD_CLIENT_SECRET: "d-secret", DISCORD_GUILD_ID: "999",
  DISCORD_INVITE: "https://discord.gg/x", PASS_SECRET: "pass-secret", MEMBER_ROLES: ROLES,
  LIMITER: { limit: async () => ({ success: true }) }, ...over,
});

function ask(fields, path = "/v1/membership") {
  return new Request(`https://signin.example${path}`, { method: "POST", body: new URLSearchParams(fields) });
}

function fakeDiscord(reply, status = 200) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return new Response(typeof reply === "string" ? reply : JSON.stringify(reply), { status });
  };
  return calls;
}

test("roles turn into features; Plus brings Harvest with it; unknown roles and names are dropped", () => {
  assert.deepEqual(rolesToFeatures(["111"], ROLES), ["ai"]);
  assert.deepEqual(rolesToFeatures(["333"], ROLES), ["harvest", "harvest_plus"]);
  assert.deepEqual(rolesToFeatures(["444", "111"], ROLES), ["ai", "harvest", "harvest_plus"]);
  assert.deepEqual(rolesToFeatures(["555"], ROLES), []);
  assert.deepEqual(rolesToFeatures(["1"], '{"1":["free_money"]}'), []);
  assert.deepEqual(rolesToFeatures(["1"], "not json"), []);
});

test("a member with a tier role gets a signed pass for a day, read back by the paid Workers", async () => {
  const calls = fakeDiscord({ user: { id: "42", username: "kept-out" }, roles: ["111", "777"] });
  const response = await worker.fetch(ask({ access_token: "dtok" }), env());
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(calls[0].url, "https://discord.com/api/v10/users/@me/guilds/999/member");
  assert.equal(calls[0].init.headers.authorization, "Bearer dtok");
  assert.deepEqual(body.features, ["ai"]);
  assert.equal(body.member, true);
  assert.equal(body.expires_in, 86400);
  const note = await readPass("pass-secret", body.pass);
  assert.equal(note.sub, "42");
  assert.deepEqual(note.f, ["ai"]);
  assert.ok(!body.pass.includes("kept-out") && !JSON.stringify(note).includes("kept-out"));
});

test("in the server without a tier: no pass", async () => {
  fakeDiscord({ user: { id: "42" }, roles: ["777"] });
  const body = await (await worker.fetch(ask({ access_token: "dtok" }), env())).json();
  assert.deepEqual(body, { member: true, features: [] });
});

test("not in the SprigCast Discord: says so and offers the invite", async () => {
  fakeDiscord({ message: "Unknown Guild" }, 404);
  const body = await (await worker.fetch(ask({ access_token: "dtok" }), env())).json();
  assert.deepEqual(body, { member: false, features: [], join: "https://discord.gg/x" });
});

test("an old Discord sign-in, a Discord hiccup, a missing token and an unset Worker each say so", async () => {
  fakeDiscord({}, 401);
  assert.equal((await worker.fetch(ask({ access_token: "old" }), env())).status, 401);
  fakeDiscord("<html>", 200);
  assert.equal((await worker.fetch(ask({ access_token: "t" }), env())).status, 502);
  fakeDiscord({}, 500);
  assert.equal((await worker.fetch(ask({ access_token: "t" }), env())).status, 502);
  const calls = fakeDiscord({});
  assert.equal((await worker.fetch(ask({}), env())).status, 400);
  assert.equal((await worker.fetch(ask({ access_token: "t" }), env({ PASS_SECRET: "" }))).status, 503);
  assert.equal(calls.length, 0);
});

test("discord sign-in swaps a code only on its one registered address, keeping the secret in the Worker", async () => {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, body: Object.fromEntries(new URLSearchParams(init.body.toString())) });
    return new Response(JSON.stringify({ access_token: "dtok", refresh_token: "r", expires_in: 604800 }));
  };
  const fields = { service: "discord", code: "c", code_verifier: "v", redirect_uri: "http://127.0.0.1:51588/callback",
                   keep: "1" };
  const body = await (await worker.fetch(ask(fields, "/v1/token"), env())).json();
  assert.equal(body.access_token, "dtok");
  assert.equal(body.refresh_token, "r");
  assert.equal(calls[0].url, "https://discord.com/api/oauth2/token");
  assert.equal(calls[0].body.client_secret, "d-secret");
  const other = await worker.fetch(ask({ ...fields, redirect_uri: "http://127.0.0.1:50000/callback" }, "/v1/token"), env());
  assert.equal(other.status, 400);
  const unset = await worker.fetch(ask(fields, "/v1/token"), env({ DISCORD_CLIENT_ID: "" }));
  assert.equal(unset.status, 503);
});

test("a pass that was changed, signed with another secret, run out or malformed is refused", async () => {
  const now = 1_000_000;
  const pass = await makePass("s", "42", ["ai"], now + 60);
  assert.ok(await readPass("s", pass, now));
  assert.equal(await readPass("other", pass, now), null);
  assert.equal(await readPass("s", pass, now + 61), null);
  const [p, , sig] = pass.split(".");
  const forged = Buffer.from(JSON.stringify({ sub: "42", f: ["ai", "harvest_plus"], exp: now + 60 })).toString("base64url");
  assert.equal(await readPass("s", `${p}.${forged}.${sig}`, now), null);
  for (const bad of ["", "x", "sbp1.a", "sbp1.!!.!!", null, "y".repeat(3000)]) assert.equal(await readPass("s", bad, now), null);
});

test("a Discord sign-in that made a webhook hands back only its address, name and channel", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({ access_token: "dtok", expires_in: 604800,
    webhook: { id: "11", token: "tok-en_1", url: "https://discord.com/api/webhooks/11/tok-en_1", name: "SprigCast",
               channel_id: "22", guild_id: "33", application_id: "44" } }));
  const fields = { service: "discord", code: "c", code_verifier: "v", redirect_uri: "http://127.0.0.1:51588/callback" };
  const body = await (await worker.fetch(ask(fields, "/v1/token"), env())).json();
  assert.deepEqual(body.webhook, { url: "https://discord.com/api/webhooks/11/tok-en_1", name: "SprigCast",
                                   channel_id: "22", guild_id: "33" });
  globalThis.fetch = async () => new Response(JSON.stringify({ access_token: "dtok",
    webhook: { url: "https://evil.example/api/webhooks/11/x" } }));
  const odd = await (await worker.fetch(ask(fields, "/v1/token"), env())).json();
  assert.equal(odd.webhook, undefined);
});
