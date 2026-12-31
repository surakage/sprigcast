import assert from "node:assert/strict";
import { test } from "node:test";

import worker from "../worker.js";
import { makeViewerPass, readIdentityPass, readViewerPass } from "../pass.js";

const SECRET = "account-pass-secret-account-pass-1234";
const env = (over = {}) => ({
  TWITCH_CLIENT_ID: "tw-app", YOUTUBE_CLIENT_ID: "yt-app", KICK_CLIENT_ID: "kick-app", DISCORD_CLIENT_ID: "dc-app",
  DISCORD_CLIENT_SECRET: "dc-secret", TIKTOK_CLIENT_KEY: "tt-key", TIKTOK_CLIENT_SECRET: "tt-secret",
  ACCOUNT_PASS_SECRET: SECRET, VIEWER_PASS_SECRET: "v-secret", LIMITER: { limit: async () => ({ success: true }) },
  ...over,
});

const post = (path, fields) => new Request(`https://signin.example${path}`, {
  method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(fields) });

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

test("a Twitch sign-in becomes a 10-minute identity note with name and picture, and no token", async () => {
  fakePlaces({
    "https://id.twitch.tv/oauth2/validate": [200, { client_id: "tw-app", login: "suraruisuh", user_id: "4242" }],
    "https://api.twitch.tv/helix/users": [200, { data: [{ display_name: "Suraruisuh",
      profile_image_url: "https://static-cdn.jtvnw.net/user.png" }] }],
  });
  const response = await worker.fetch(post("/v1/identity", { service: "twitch", access_token: "ttok" }), env());
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.identity_expires_in, 600);
  assert.ok(!body.identity.includes("ttok"));
  const note = await readIdentityPass(SECRET, body.identity);
  assert.deepEqual([note.sub, note.n, note.pic], ["twitch:4242", "Suraruisuh", "https://static-cdn.jtvnw.net/user.png"]);
});

test("a Discord sign-in is checked against SprigCast's own Discord app", async () => {
  fakePlaces({ "https://discord.com/api/v10/oauth2/@me": [200, { application: { id: "other" }, user: { id: "123456789012345678" } }] });
  assert.equal((await worker.fetch(post("/v1/identity", { service: "discord", access_token: "d" }), env())).status, 401);
  fakePlaces({ "https://discord.com/api/v10/oauth2/@me": [200, { application: { id: "dc-app" },
    user: { id: "123456789012345678", global_name: "Sura", avatar: "abc123" } }] });
  const body = await (await worker.fetch(post("/v1/identity", { service: "discord", access_token: "d" }), env())).json();
  const note = await readIdentityPass(SECRET, body.identity);
  assert.equal(note.sub, "discord:123456789012345678");
  assert.equal(note.pic, "https://cdn.discordapp.com/avatars/123456789012345678/abc123.png?size=256");
});

test("TikTok only gets a note from a sign-in the helper itself just finished, and only with identity=1", async () => {
  assert.equal((await worker.fetch(post("/v1/identity", { service: "tiktok", access_token: "t" }), env())).status, 400);
  const routes = {
    "https://open.tiktokapis.com/v2/oauth/token/": [200, { access_token: "tt-token", token_type: "Bearer", expires_in: 86400 }],
    "https://open.tiktokapis.com/v2/user/info/": [200, { data: { user: { open_id: "-000abc.DEF_1", display_name: "Sloth",
      avatar_url: "https://p16-sign.tiktokcdn-us.com/a.jpeg" } } }],
  };
  fakePlaces(routes);
  const fields = { service: "tiktok", code: "c", code_verifier: "v", redirect_uri: "http://127.0.0.1:5000/callback" };
  const plain = await (await worker.fetch(post("/v1/token", fields), env())).json();
  assert.equal(plain.identity, undefined);
  fakePlaces(routes);
  const body = await (await worker.fetch(post("/v1/token", { ...fields, identity: "1" }), env())).json();
  assert.equal(body.access_token, "tt-token");
  const note = await readIdentityPass(SECRET, body.identity);
  assert.equal(note.sub, "tiktok:-000abc.DEF_1");
});

test("a viewer pass is never an identity note, and the other way round", async () => {
  const viewer = await makeViewerPass(SECRET, "twitch:1", "x", Math.floor(Date.now() / 1000) + 600);
  assert.equal(await readIdentityPass(SECRET, viewer), null);
  fakePlaces({
    "https://id.twitch.tv/oauth2/validate": [200, { client_id: "tw-app", login: "a", user_id: "1" }],
    "https://api.twitch.tv/helix/users": [200, { data: [] }],
  });
  const body = await (await worker.fetch(post("/v1/identity", { service: "twitch", access_token: "t" }), env())).json();
  assert.equal(await readViewerPass(SECRET, body.identity), null);
});

test("no ACCOUNT_PASS_SECRET: accounts answer not set up, sign-ins still work", async () => {
  const response = await worker.fetch(post("/v1/identity", { service: "twitch", access_token: "t" }),
    env({ ACCOUNT_PASS_SECRET: "" }));
  assert.equal(response.status, 503);
});
