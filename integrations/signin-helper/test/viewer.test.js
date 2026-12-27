import assert from "node:assert/strict";
import { test } from "node:test";

import worker from "../worker.js";
import { makePass, readPass, readViewerPass } from "../pass.js";

const env = (over = {}) => ({
  TWITCH_CLIENT_ID: "tw-app", YOUTUBE_CLIENT_ID: "yt-app", KICK_CLIENT_ID: "kick-app", VIEWER_PASS_SECRET: "v-secret",
  PASS_SECRET: "pass-secret", LIMITER: { limit: async () => ({ success: true }) }, ...over,
});

function ask(fields) {
  return new Request("https://signin.example/v1/viewer", {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(fields) });
}

// answers by address start; records what was asked
function fakePlaces(routes) {
  const calls = [];
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), init });
    for (const [start, [status, body]] of Object.entries(routes)) {
      if (String(url).startsWith(start)) return new Response(JSON.stringify(body), { status });
    }
    return new Response("{}", { status: 404 });
  };
  return calls;
}

test("a Twitch viewer gets a day's pass with their Twitch id as the extension files it", async () => {
  const calls = fakePlaces({
    "https://id.twitch.tv/oauth2/validate": [200, { client_id: "tw-app", login: "mikedog151", user_id: "4242" }],
    "https://api.twitch.tv/helix/users": [200, { data: [{ display_name: "Mikedog151" }] }],
  });
  const response = await worker.fetch(ask({ service: "twitch", access_token: "ttok" }), env());
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.viewer, "4242");
  assert.equal(body.place, "twitch");
  assert.equal(body.name, "Mikedog151");
  assert.equal(body.expires_in, 86400);
  assert.equal(calls[0].init.headers.authorization, "OAuth ttok");
  const note = await readViewerPass("v-secret", body.pass);
  assert.equal(note.sub, "twitch:4242");
  assert.equal(note.n, "Mikedog151");
  assert.ok(!body.pass.includes("ttok"));
});

test("a token made for some other app isn't traded in", async () => {
  fakePlaces({ "https://id.twitch.tv/oauth2/validate": [200, { client_id: "other", login: "x", user_id: "1" }] });
  const response = await worker.fetch(ask({ service: "twitch", access_token: "t" }), env());
  assert.equal(response.status, 401);
  assert.equal((await response.json()).error, "signed_out");
  fakePlaces({ "https://oauth2.googleapis.com/tokeninfo": [200, { aud: "other", azp: "other" }] });
  assert.equal((await worker.fetch(ask({ service: "youtube", access_token: "t" }), env())).status, 401);
  fakePlaces({ "https://api.kick.com/public/v1/token/introspect": [200, { data: { active: true, client_id: "other" } }] });
  assert.equal((await worker.fetch(ask({ service: "kick", access_token: "t" }), env())).status, 401);
});

test("YouTube and Kick viewers are filed with their place in front", async () => {
  const uc = "UC" + "a".repeat(22);
  fakePlaces({
    "https://oauth2.googleapis.com/tokeninfo": [200, { aud: "yt-app" }],
    "https://www.googleapis.com/youtube/v3/channels": [200, { items: [{ id: uc, snippet: { title: "Lilo" } }] }],
  });
  let body = await (await worker.fetch(ask({ service: "youtube", access_token: "y" }), env())).json();
  assert.equal(body.viewer, `youtube:${uc}`);
  assert.equal((await readViewerPass("v-secret", body.pass)).sub, `youtube:${uc}`);
  fakePlaces({
    "https://api.kick.com/public/v1/token/introspect": [200, { data: { active: true, client_id: "kick-app" } }],
    "https://api.kick.com/public/v1/users": [200, { data: [{ user_id: 678, name: "kicker" }] }],
  });
  body = await (await worker.fetch(ask({ service: "kick", access_token: "k" }), env())).json();
  assert.equal(body.viewer, "kick:678");
  assert.equal(body.name, "kicker");
});

test("a Google account with no channel, a signed-out token, an unknown place and a missing secret", async () => {
  fakePlaces({
    "https://oauth2.googleapis.com/tokeninfo": [200, { aud: "yt-app" }],
    "https://www.googleapis.com/youtube/v3/channels": [200, { items: [] }],
  });
  assert.equal((await (await worker.fetch(ask({ service: "youtube", access_token: "y" }), env())).json()).error, "no_channel");
  fakePlaces({ "https://id.twitch.tv/oauth2/validate": [401, { status: 401 }] });
  assert.equal((await worker.fetch(ask({ service: "twitch", access_token: "t" }), env())).status, 401);
  assert.equal((await worker.fetch(ask({ service: "tiktok", access_token: "t" }), env())).status, 400);
  assert.equal((await worker.fetch(ask({ service: "twitch" }), env())).status, 400);
  assert.equal((await worker.fetch(ask({ service: "twitch", access_token: "t" }), env({ VIEWER_PASS_SECRET: "" }))).status, 503);
});

test("a viewer pass and a membership pass are never taken for each other", async () => {
  const member = await makePass("same", "42", ["ai"], Math.floor(Date.now() / 1000) + 60);
  assert.equal(await readViewerPass("same", member), null);
  fakePlaces({ "https://id.twitch.tv/oauth2/validate": [200, { client_id: "tw-app", login: "a", user_id: "7" }] });
  const { pass } = await (await worker.fetch(ask({ service: "twitch", access_token: "t" }),
    env({ VIEWER_PASS_SECRET: "same" }))).json();
  assert.equal(await readPass("same", pass), null);
  assert.equal(await readViewerPass("wrong", pass), null);
  assert.equal(await readViewerPass("same", pass, Math.floor(Date.now() / 1000) + 86401), null);  // a day later
  const [head, payload, sig] = pass.split(".");
  assert.equal(await readViewerPass("same", `${head}.${payload}x.${sig}`), null);
});
