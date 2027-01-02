// SprigCast sign-in helper: finishes a YouTube, Kick or TikTok sign-in for the app, adding the client secret,
// so the secret never ships inside SprigCast. It swaps a sign-in code (plus the app's PKCE verifier) for a
// token, only for SprigCast's own redirect back to the PC (127.0.0.1 / localhost). With keep=1 (Stream
// details stays signed in) it also hands back the refresh token, and grant_type=refresh_token swaps one of
// those for a new access token. It keeps nothing: no logs of codes or tokens, no storage. The IP is read
// only for the rate limit. It also serves SprigCast's home page, privacy policy and terms (pages.js), which
// Google's sign-in verification needs on SprigCast's own domain.
//
// SlothBloom membership (paid extras bought on Ko-fi): the app signs in with Discord through /v1/token like the
// others, then posts that Discord token to /v1/membership. The Worker looks up the member's roles in the
// SprigCast Discord (Ko-fi's bot gives and takes back one role per tier), turns them into features with
// MEMBER_ROLES, and hands back a signed pass (pass.js) that the paid Workers check. It keeps nothing here
// either: Ko-fi and Discord stay the only record of who pays.
//
// Viewer pass (the companion app's viewer side): the app signs a viewer in with Twitch, YouTube or Kick itself, then
// posts that token to /v1/viewer as {"service", "access_token"}. The Worker asks that place who it is (and that the
// token was made for SprigCast's own app), and hands back a one-day signed pass ({"pass", "expires_in", "viewer",
// "place", "id", "name"}) that the extension helper checks. The token is used once and kept nowhere.
//
// SprigCast accounts (optional, user 2026-12-30): /v1/identity takes {"service", "access_token"} for a Twitch,
// YouTube, Kick or Discord sign-in the app already has, checks who it is the same way (and that the token was made
// for SprigCast's own app), and hands back a 10-minute identity note (pass.js) that the account Worker trades for an
// account session. TikTok has no way to ask which app a token belongs to, so a TikTok identity note only comes from
// /v1/token itself (a sign-in or refresh this helper just finished with SprigCast's own secret) when the app adds
// identity=1. Google reuses the YouTube sign-in the streamer already gives SprigCast: no new scope.

import { servePage } from "./pages.js";
import { cleanName, IDENTITY_LIFE, IDENTITY_SUB, makeIdentityPass, makePass, makeViewerPass, VIEWER_SUB } from "./pass.js";

const SERVICES = {
  youtube: {
    token: "https://oauth2.googleapis.com/token",
    id: (env) => env.YOUTUBE_CLIENT_ID,
    secret: (env) => env.YOUTUBE_CLIENT_SECRET,
    // Google desktop sign-in: any port on the PC's own address
    redirect: /^http:\/\/127\.0\.0\.1:\d{2,5}\/callback$/,
  },
  kick: {
    token: "https://id.kick.com/oauth/token",
    id: (env) => env.KICK_CLIENT_ID,
    secret: (env) => env.KICK_CLIENT_SECRET,
    redirect: /^http:\/\/localhost:51587\/callback$/, // exactly what's registered with Kick
  },
  tiktok: {
    token: "https://open.tiktokapis.com/v2/oauth/token/",
    revoke: "https://open.tiktokapis.com/v2/oauth/revoke/", // needs the secret, so the app can't call it itself
    id: (env) => env.TIKTOK_CLIENT_KEY,
    secret: (env) => env.TIKTOK_CLIENT_SECRET,
    idField: "client_key", // TikTok's name for the client id
    // Login Kit for Desktop: http://127.0.0.1:*/callback is registered (any port)
    redirect: /^http:\/\/127\.0\.0\.1:\d{2,5}\/callback$/,
  },
  discord: {
    token: "https://discord.com/api/oauth2/token",
    id: (env) => env.DISCORD_CLIENT_ID,
    secret: (env) => env.DISCORD_CLIENT_SECRET,
    redirect: /^http:\/\/127\.0\.0\.1:51588\/callback$/, // Discord wants the exact address registered
  },
};

const DISCORD_API = "https://discord.com/api/v10";
const PASS_LIFE = 24 * 60 * 60; // the app checks again once a day, so a lapsed tier stops within a day
const FEATURES = new Set(["ai", "harvest", "harvest_plus"]);

// MEMBER_ROLES is JSON: {"<Discord role id>": ["ai"], ...}. Unknown feature names are dropped.
export function rolesToFeatures(roles, table) {
  let map = {};
  try {
    map = typeof table === "string" ? JSON.parse(table) : table || {};
  } catch {
    map = {};
  }
  const found = new Set();
  for (const role of roles || []) for (const feature of map[role] || []) if (FEATURES.has(feature)) found.add(feature);
  if (found.has("harvest_plus")) found.add("harvest"); // Plus is Harvest with stills
  return [...found].sort();
}

async function membership(fields, env) {
  const token = fields.access_token;
  if (typeof token !== "string" || !token || token.length > MAX_FIELD) return json({ error: "invalid_request" }, 400);
  if (!env.DISCORD_GUILD_ID || !env.PASS_SECRET) {
    return json({ error: "not_set_up", error_description: "Memberships aren't set up yet." }, 503);
  }
  const reply = await fetch(`${DISCORD_API}/users/@me/guilds/${env.DISCORD_GUILD_ID}/member`, {
    headers: { authorization: `Bearer ${token}`, accept: "application/json" },
  });
  if (reply.status === 401) return json({ error: "signed_out", error_description: "Sign in with Discord again." }, 401);
  if (reply.status === 404) {
    // Signed in, but not in the SprigCast Discord: Ko-fi adds members to it when they link Discord there.
    return json({ member: false, features: [], join: env.DISCORD_INVITE || "" });
  }
  if (!reply.ok) return json({ error: "discord_busy", error_description: "Discord didn't answer. Try again soon." }, 502);
  let member;
  try {
    member = await reply.json();
  } catch {
    return json({ error: "discord_busy" }, 502);
  }
  const sub = member.user && member.user.id;
  if (typeof sub !== "string" || !sub) return json({ error: "discord_busy" }, 502);
  const features = rolesToFeatures(member.roles, env.MEMBER_ROLES);
  const out = { member: true, features };
  if (features.length) {
    out.expires_in = PASS_LIFE;
    out.pass = await makePass(env.PASS_SECRET, sub, features, Math.floor(Date.now() / 1000) + PASS_LIFE);
  }
  return json(out);
}

const MAX_FIELD = 2048;
const VIEWER_LIFE = 24 * 60 * 60;

async function asJson(reply) {
  try {
    return await reply.json();
  } catch {
    return null;
  }
}

// Who the viewer is on that place: {place, id, name}, or {error, status}. Each also checks the token was made for
// SprigCast's own app (its client id), so a token from some other app can't be traded in here.
const VIEWER_CHECKS = {
  async twitch(token, env) {
    const seen = await fetch("https://id.twitch.tv/oauth2/validate", { headers: { authorization: `OAuth ${token}` } });
    if (seen.status === 401) return { error: "signed_out", status: 401 };
    const who = seen.ok ? await asJson(seen) : null;
    if (!who) return { error: "busy", status: 502 };
    if (!env.TWITCH_CLIENT_ID || who.client_id !== env.TWITCH_CLIENT_ID) return { error: "signed_out", status: 401 };
    let name = String(who.login || "");
    const users = await fetch("https://api.twitch.tv/helix/users", {
      headers: { authorization: `Bearer ${token}`, "client-id": env.TWITCH_CLIENT_ID } }).catch(() => null);
    const shown = users && users.ok ? await asJson(users) : null;
    const user = shown && shown.data && shown.data[0];
    if (user && user.display_name) name = String(user.display_name);
    return { place: "twitch", id: String(who.user_id || ""), name, pic: String((user && user.profile_image_url) || "") };
  },
  async youtube(token, env) {
    const info = await fetch(`https://oauth2.googleapis.com/tokeninfo?access_token=${encodeURIComponent(token)}`);
    if (info.status === 400 || info.status === 401) return { error: "signed_out", status: 401 };
    const about = info.ok ? await asJson(info) : null;
    if (!about) return { error: "busy", status: 502 };
    const app = env.YOUTUBE_CLIENT_ID;
    if (!app || (about.aud !== app && about.azp !== app)) return { error: "signed_out", status: 401 };
    const mine = await fetch("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true", {
      headers: { authorization: `Bearer ${token}`, accept: "application/json" } });
    if (mine.status === 401 || mine.status === 403) return { error: "signed_out", status: 401 };
    const body = mine.ok ? await asJson(mine) : null;
    if (!body) return { error: "busy", status: 502 };
    const channel = (body.items || [])[0];
    if (!channel) return { error: "no_channel", status: 400 };  // a Google account with no YouTube channel yet
    const snippet = channel.snippet || {};
    const thumbs = snippet.thumbnails || {};
    const pic = (thumbs.medium || thumbs.default || {}).url || "";
    return { place: "youtube", id: String(channel.id || ""), name: String(snippet.title || ""), pic: String(pic) };
  },
  async kick(token, env) {
    const look = await fetch("https://api.kick.com/public/v1/token/introspect", {
      method: "POST", headers: { authorization: `Bearer ${token}`, accept: "application/json" } });
    if (look.status === 401) return { error: "signed_out", status: 401 };
    const about = look.ok ? await asJson(look) : null;
    const data = about && about.data;
    if (!data) return { error: "busy", status: 502 };
    if (!data.active || !env.KICK_CLIENT_ID || data.client_id !== env.KICK_CLIENT_ID) {
      return { error: "signed_out", status: 401 };
    }
    const users = await fetch("https://api.kick.com/public/v1/users", {
      headers: { authorization: `Bearer ${token}`, accept: "application/json" } });
    if (users.status === 401) return { error: "signed_out", status: 401 };
    const body = users.ok ? await asJson(users) : null;
    const me = body && (body.data || [])[0];
    if (!me) return { error: "busy", status: 502 };
    return { place: "kick", id: String(me.user_id || ""), name: String(me.name || ""), pic: String(me.profile_picture || "") };
  },
};

// Discord says which app a token belongs to (/oauth2/@me), so it can be checked like the others. Accounts only.
async function checkDiscord(token, env) {
  const look = await fetch(`${DISCORD_API}/oauth2/@me`, { headers: { authorization: `Bearer ${token}` } });
  if (look.status === 401) return { error: "signed_out", status: 401 };
  const about = look.ok ? await asJson(look) : null;
  if (!about || !about.user) return { error: "busy", status: 502 };
  if (!env.DISCORD_CLIENT_ID || !about.application || about.application.id !== env.DISCORD_CLIENT_ID) {
    return { error: "signed_out", status: 401 };
  }
  return discordWho(about.user);
}

function discordWho(user) {
  const id = String(user.id || "");
  const pic = user.avatar && /^[a-f0-9_]{1,40}$/.test(user.avatar)
    ? `https://cdn.discordapp.com/avatars/${id}/${user.avatar}.png?size=256` : "";
  return { place: "discord", id, name: String(user.global_name || user.username || ""), pic };
}

// TikTok: only called on a token this helper itself just got with SprigCast's own secret.
async function tiktokWho(token) {
  const reply = await fetch("https://open.tiktokapis.com/v2/user/info/?fields=open_id,display_name,avatar_url", {
    headers: { authorization: `Bearer ${token}` } });
  const body = reply.ok ? await asJson(reply) : null;
  const user = body && body.data && body.data.user;
  if (!user || !user.open_id) return { error: "busy", status: 502 };
  return { place: "tiktok", id: String(user.open_id), name: String(user.display_name || ""), pic: String(user.avatar_url || "") };
}

// Who the helper just signed in through /v1/token, for identity=1. Discord and YouTube/Kick go through their checks.
async function whoFromFreshToken(service, token, env) {
  if (service === "tiktok") return tiktokWho(token);
  if (service === "discord") {
    const me = await fetch(`${DISCORD_API}/users/@me`, { headers: { authorization: `Bearer ${token}` } });
    const user = me.ok ? await asJson(me) : null;
    return user && user.id ? discordWho(user) : { error: "busy", status: 502 };
  }
  return VIEWER_CHECKS[service](token, env);
}

async function identityNote(who, env) {
  if (who.error) return who;
  const sub = `${who.place}:${who.id}`;
  if (!IDENTITY_SUB.test(sub)) return { error: "busy", status: 502 };
  const name = cleanName(who.name);
  const pass = await makeIdentityPass(env.ACCOUNT_PASS_SECRET, sub, name, who.pic,
    Math.floor(Date.now() / 1000) + IDENTITY_LIFE);
  return { identity: pass, identity_expires_in: IDENTITY_LIFE, place: who.place, name };
}

async function identity(fields, env) {
  const token = fields.access_token;
  const check = fields.service === "discord" ? checkDiscord : VIEWER_CHECKS[fields.service];
  if (!check || typeof token !== "string" || !token || token.length > MAX_FIELD) {
    return json({ error: "invalid_request" }, 400);
  }
  if (String(env.ACCOUNT_PASS_SECRET || "").length < 32) {
    return json({ error: "not_set_up", error_description: "Accounts aren't set up yet." }, 503);
  }
  let note;
  try {
    note = await identityNote(await check(token, env), env);
  } catch {
    note = { error: "busy", status: 502 };
  }
  if (note.error) return json({ error: note.error }, note.status);
  return json(note);
}

async function viewer(fields, env) {
  const check = VIEWER_CHECKS[fields.service];
  const token = fields.access_token;
  if (!check || typeof token !== "string" || !token || token.length > MAX_FIELD) {
    return json({ error: "invalid_request" }, 400);
  }
  if (!env.VIEWER_PASS_SECRET) return json({ error: "not_set_up", error_description: "Viewer sign-in isn't set up yet." }, 503);
  let who;
  try {
    who = await check(token, env);
  } catch {
    who = { error: "busy", status: 502 };
  }
  if (who.error) return json({ error: who.error }, who.status);
  const sub = `${who.place}:${who.id}`;
  if (!VIEWER_SUB.test(sub)) return json({ error: "busy" }, 502);
  const name = who.name.replace(/[\u0000-\u001f]/g, " ").trim().slice(0, 40);
  const pass = await makeViewerPass(env.VIEWER_PASS_SECRET, sub, name, Math.floor(Date.now() / 1000) + VIEWER_LIFE);
  // the key the extension helper files this viewer under: a Twitch viewer is the bare id, as the extension's JWT has it
  const key = who.place === "twitch" ? who.id : sub;
  return json({ pass, expires_in: VIEWER_LIFE, viewer: key, place: who.place, id: who.id, name });
}

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}

export async function readFields(request) {
  const type = request.headers.get("content-type") || "";
  if (type.includes("application/json")) return await request.json();
  const form = await request.formData();
  return Object.fromEntries(form.entries());
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/v1/health") return json({ ok: true });
    const shown = servePage(request, url.pathname); // the home page, privacy policy and terms
    if (shown) return shown;
    if (!["/v1/token", "/v1/membership", "/v1/viewer", "/v1/identity"].includes(url.pathname)) return json({ error: "not_found" }, 404);
    if (request.method !== "POST") return json({ error: "method_not_allowed" }, 405);

    const ip = request.headers.get("cf-connecting-ip") || "unknown";
    if (env.LIMITER && !(await env.LIMITER.limit({ key: ip })).success) {
      return json({ error: "slow_down", error_description: "Too many sign-ins. Wait a minute." }, 429);
    }

    let fields;
    try {
      fields = await readFields(request);
    } catch {
      return json({ error: "invalid_request" }, 400);
    }
    if (url.pathname === "/v1/membership") return membership(fields, env);
    if (url.pathname === "/v1/viewer") return viewer(fields, env);
    if (url.pathname === "/v1/identity") return identity(fields, env);
    const service = SERVICES[fields.service];
    if (!service) return json({ error: "invalid_request", error_description: "Unknown service." }, 400);
    const refresh = fields.grant_type === "refresh_token";
    const revoke = fields.grant_type === "revoke";
    if (revoke && !service.revoke) return json({ error: "invalid_request" }, 400);
    const { code, code_verifier: verifier, redirect_uri: redirect, refresh_token: refreshToken, token } = fields;
    for (const value of revoke ? [token] : refresh ? [refreshToken] : [code, verifier, redirect]) {
      if (typeof value !== "string" || !value || value.length > MAX_FIELD) {
        return json({ error: "invalid_request" }, 400);
      }
    }
    if (!refresh && !revoke && !service.redirect.test(redirect)) {
      return json({ error: "invalid_request", error_description: "Only SprigCast's own sign-in." }, 400);
    }
    const id = service.id(env);
    const secret = service.secret(env);
    if (!id || !secret) return json({ error: "not_set_up", error_description: "Sign-in isn't set up yet." }, 503);

    const idField = service.idField || "client_id";
    if (revoke) {
      const done = await fetch(service.revoke, {
        method: "POST",
        headers: { "content-type": "application/x-www-form-urlencoded", accept: "application/json" },
        body: new URLSearchParams({ [idField]: id, client_secret: secret, token }),
      });
      return json({ ok: done.ok }, done.ok ? 200 : 502);
    }
    const ask = refresh
      ? { grant_type: "refresh_token", [idField]: id, client_secret: secret, refresh_token: refreshToken }
      : { grant_type: "authorization_code", [idField]: id, client_secret: secret, code, code_verifier: verifier,
          redirect_uri: redirect };
    const reply = await fetch(service.token, {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded", accept: "application/json" },
      body: new URLSearchParams(ask),
    });
    let body;
    try {
      body = await reply.json();
    } catch {
      body = { error: "bad_reply" };
    }
    // Hand back only what the app uses. TikTok can answer 200 with an error in the body.
    const ok = reply.ok && !!body.access_token;
    const out = ok
      ? { access_token: body.access_token, token_type: body.token_type, expires_in: body.expires_in, scope: body.scope }
      : { error: body.error || "sign_in_failed", error_description: body.error_description || "" };
    // (Discord plugin, 2027-01-01) a Discord sign-in with the webhook.incoming scope: Discord's own server and
    // channel picker made a webhook, handed back here. Only its address goes on (the plugin posts with it).
    const hook = fields.service === "discord" && ok ? body.webhook : null;
    if (hook && typeof hook.url === "string" && /^https:\/\/discord\.com\/api\/webhooks\/\d+\/[\w-]+$/.test(hook.url)) {
      out.webhook = { url: hook.url, name: String(hook.name || ""), channel_id: String(hook.channel_id || ""),
                      guild_id: String(hook.guild_id || "") };
    }
    // Only a sign-in that asked to stay signed in (or a refresh, when the service hands out a new one) gets it.
    if (ok && body.refresh_token && (refresh || fields.keep === "1")) out.refresh_token = body.refresh_token;
    // An account sign-in (identity=1): this token was just made with SprigCast's own secret, so it is ours.
    if (ok && fields.identity === "1" && String(env.ACCOUNT_PASS_SECRET || "").length >= 32) {
      try {
        const note = await identityNote(await whoFromFreshToken(fields.service, body.access_token, env), env);
        if (!note.error) Object.assign(out, note);
      } catch {
        // the sign-in itself still worked; the app can ask /v1/identity again later
      }
    }
    return json(out, ok ? 200 : reply.ok ? 400 : reply.status);
  },
};
