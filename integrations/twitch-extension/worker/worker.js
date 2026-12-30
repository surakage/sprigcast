// SprigCast Twitch extension backend: a Cloudflare Worker (free plan) between a streamer's SprigCast and the
// SprigCast extension their viewers open on Twitch. Design: https://claude.ai/artifact/25cTrKFigQXiEcbKDGbihh
//
// Pairing (once per channel):
//   POST /v1/pair/start      viewer page = the extension's setup page, Authorization: Bearer <extension JWT of the
//                            broadcaster>  →  {"code": "K7M2QX"} for ten minutes
//   POST /v1/pair/finish     SprigCast, body {"code"}  →  {"channel": "<channel id>", "key": "<secret>"}
//   GET  /v1/pair/status     the setup page, signed as for a code  →  {"paired", "pairedAt", "seen", "hide", "setup"}: whether
//                            a SprigCast is connected, since when, when it last sent something (times in ms, or 0),
//                            what the streamer hides from viewers, and what's on in SprigCast
//   POST /v1/settings        the setup page, body {"hide": ["fan_crown"]}: what viewers don't get to see (PARTS)
//   POST /v1/unpair          SprigCast (Authorization as below), when the streamer presses Disconnect
// From SprigCast (Authorization: Bearer <channel id>.<key>):
//   POST /v1/setup           body {"parts": {"fan_crown": [false, "the step that turns it on"]}}: what's on in
//                            SprigCast, for the setup page only (viewers never get it), when it changes
// and only while the streamer is live:
//   POST /v1/snapshot        body: what every viewer sees (leaderboards, plugins on), at most 4 KB. Kept, and sent to
//                            the channel's viewers through Twitch's extension messages (at most once a second).
//   POST /v1/journals        body {"keepers": {"<twitch user id>": {"name", "v", "g", "title", "lv"}}}: Field Journals that changed
//   POST /v1/commands        body {"commands": [["name", "what it says", "" | "subscribers" | "vips", cost]]}: the
//                            Chat Bot commands viewers can use, at most 4 KB (all of them each time they change)
//   POST /v1/points          body {"viewers": {"<twitch user id>": [rank this month, earned this month, to spend]}}:
//                            Chat Bot points that changed ([0, 0, 0]: gone), at most 64 KB; and "levels": {"<twitch
//                            user id>": [place, level, XP into it, XP it takes, XP in all]}, the same way; and
//                            "pond": {"<twitch user id>": {"v", "n", "of", "best"}}, each viewer's fish Dex; and
//                            "quiz": {"<twitch user id>": [place this game, score this game (can be below 0), place
//                            this month, points this month]}, Canopy Quiz ([0, 0, 0, 0]: gone)
//   GET  /v1/drawing?id=     a viewer's drawing (Doodle Patch) for the streamer's yes: {"picture"}; deleted as it's taken
//   GET  /v1/picks           walker picks waiting since the last call: [{"user", "name", "num", "glimmer"}], and
//                            "acts": what viewers did in the extension since ([{"user", "kind", ...}], see act())
//   POST /v1/told            body {"told": {"<twitch user id>": "what happened"}}: the answer to a viewer's act,
//                            shown to that viewer only (they ask for it with /v1/told)
//   POST /v1/extras          body {"requests", "throws", "memes", "quotes"}: lists viewers pick from, at most 16 KB
//   POST /v1/pictures        body {"throws": {"my:<name>": "data:image/...;base64,..."}}: small pictures of the
//                            streamer's own Acorn Toss throwables (96 px, each at most 12 KB), at most 120 KB
//   GET  /v1/link?channel=   (WebSocket, Authorization as above: checked before it's opened) SprigCast's one link
//                            while it's live, instead of a call every few seconds (user 2026-12-25 "lets fix it":
//                            polling took ~9,000 Worker calls a 4-hour stream). It hears {"type": "hello"}. Then
//                            {"type": "posts", "items": [{"path": "/v1/snapshot" | any POST above, "body": <the same
//                            body>}]} (one message a round) does what those calls do ({"type": "post", "path", "body"}
//                            for one); an error comes back as {"type": "error", "path", "error"};
//                            the room says {"type": "waiting"} when picks or acts wait, and SprigCast takes them
//                            with GET /v1/picks. A "ping" is answered "pong" without waking the room. One link per
//                            channel: a new one closes the old (4409); unpairing or pairing again closes it (4401).
// and live or not, when it changed:
//   POST /v1/schedule        body {"next": <unix s>, "slots": [<unix s>], "label"}: Next Stream's times
// From the extension (Authorization: Bearer <the viewer's extension JWT>, checked with the extension secret):
//   GET  /v1/state           the snapshot and the commands, plus the viewer's own journal, walker and Chat Bot
//                            points ({"rank", "score", "points"}) and level when they shared their id
//   POST /v1/pick            body {"num", "glimmer"}: walk as a critter in their journal (identity shared);
//                            {"num", "starter": true}: pick their starter critter, one of the snapshot's "starters"
//   POST /v1/act             body {"kind": "catch" | "request" | "throw" | "meme" | "guess" | "bingo" | "stamp" | "boost" | "punish" | "wheel" | "answer" | "move" | "swap" | "bait" | "team" | "face", ...}: a viewer's act
//                            (identity shared), queued for SprigCast, which checks it, spends their points and answers
//                            "drawing" (Doodle Patch) also carries "picture", a data URL of the viewer's drawing (WebP
//                            or PNG, at most MAX_DRAWING): kept under its own key, never in the act row, and taken
//                            by SprigCast with GET /v1/drawing (or let go after DRAWING_KEEP_MS)
//   GET  /v1/told            the answer to the viewer's last act ({"text", "at"} or null)
//   GET  /v1/fight           the viewer's own critter fight now, for the move buttons ({"fight": {...} or null})
//   GET  /v1/pictures        the streamer's own throwables' small pictures ({"throws": {...}}), unless Acorn Toss is hidden
//
//
// From the companion app's viewer side (Authorization: Bearer <viewer pass> from signin.slothbloom.com/v1/viewer, and
// ?channel=<channel id>), only for a streamer who turned sharing on (POST /v1/share):
//   GET /v1/state, POST /v1/act, POST /v1/pick, GET /v1/told, GET /v1/fight   as the extension's (a Twitch viewer is
//                            their bare id, the same key as the extension's; YouTube and Kick viewers are
//                            "youtube:UC..." and "kick:678"). Acts carry "from": "phone" and the viewer's "name".
//                            Never Bits: a receipt with a pass is refused (app stores only allow their own payments).
//   GET /v1/room             (WebSocket, the pass in the Authorization header, checked before it's opened) one
//                            sleeping connection while On Stream is open: it hears {"type": "hello", "viewer"} and
//                            {"type": "state", ..., "live", "streamer": {"name", "places"}}, then {"type": "snapshot"}
//                            (at most once a second), {"type": "told"}, {"type": "state"} and {"type": "live"} pushed; it sends {"type": "act" | "pick", "id", ...} and
//                            hears {"type": "done", "id", "ok" | "error"} (a repeated id is dropped), or {"type":
//                            "state"}. ROOM_MESSAGES a second, MAX_ROOM_MESSAGE, MAX_PHONES a channel.
//   GET /v1/find?name=       streamers who share, by name (Directory): {"streamers": [{"channel", "name", "places"}]}
//   DELETE /v1/me?channel=   Delete My Data: that viewer's rows in this channel go at once, the channel won't keep new
//                            ones (SprigCast's rows for them are dropped as they come) until the viewer plays here
//                            again, and SprigCast hears {"kind": "forget"} so it deletes its own copy
// From SprigCast: POST /v1/share  body {"on", "name", "places": {"twitch", "youtube", "kick"}}: sharing with the app.
//
// Kept per channel (one Durable Object each): the snapshot, what the streamer hides, what's on in their SprigCast, viewers' Twitch ids + names + caught critters,
// waiting acts (what kind, the Twitch id, what was picked or typed) and the answer to each viewer's last one (5 min), the lists viewers pick from, Next Stream's times,
// viewers' drawings until SprigCast takes them (DRAWING_KEEP_MS at most), waiting picks, the Chat Bot's commands, viewers' Twitch ids + their points, levels and Canopy Quiz places (numbers only), the SprigCast key. A channel
// that sends nothing for 30 days is deleted. Nothing else, no IP addresses.
// Secrets: EXT_SECRET (the extension's base64 secret), EXT_CLIENT_ID, EXT_OWNER_ID (the developer's Twitch id),
// VIEWER_PASS_SECRET (the sign-in helper's, for viewer passes).

import { readViewerPass } from "../../signin-helper/pass.js";

export const MAX_SNAPSHOT = 4096;
export const MAX_LINK_MESSAGE = 512 * 1024;  // one round's posts (pictures 120 KB, points 64 KB, ...) as JSON text
export const MAX_LINK_ITEMS = 16;
export const MOVES_A_FIGHT = 40;  // move taps kept from one viewer in one fight
export const FIGHT_KEPT_MS = 3600000;  // a viewer's fight row older than this is gone (no fight lasts an hour)
export const MAX_KEEPERS = 5000;
export const AWAY_AFTER_MS = 60000;  // no link and no ask for picks this long: the page says SprigCast isn't connected
// a viewer's key: a Twitch id as the extension's JWT has it, or a phone viewer's place and id
export const VIEWER_KEY = /^(\d{1,20}|youtube:UC[A-Za-z0-9_-]{22}|kick:\d{1,20})$/;
export const MAX_PHONES = 1000;  // phones in one channel's room at once
export const PHONES_A_VIEWER = 3;  // one viewer's phones in one room (a fourth closes the oldest)
export const MAX_ROOM_MESSAGE = 40 * 1024;  // a phone's message (a drawing is the big one)
export const ROOM_MESSAGES = 2;  // a phone's messages a second
export const TAPS_KEPT = 500;  // phone tap ids already seen, so a resent tap never plays twice
export const MAX_PICKS = 200;
export const MAX_COMMANDS = 4096;
export const MAX_COMMAND_ROWS = 40;
export const MAX_POINTS = 64 * 1024;
export const MAX_RANKED = 5000;
export const CODE_TTL_MS = 10 * 60 * 1000;
export const MAX_EXTRAS = 16 * 1024;
export const MAX_ACTS = 300;
export const MAX_PICTURES = 120 * 1024;
export const MAX_PICTURE = 12 * 1024;
const PICTURE_URL = /^data:image\/(webp|png|jpeg);base64,[A-Za-z0-9+/]+={0,2}$/;
export const BITS_SKU = /^(catch|throw|snap|boost|draw)-\d{1,5}$/;
// Doodle Patch: one viewer drawing, as a data URL (the extension's 480 x 270 pad), kept apart from the acts until
// SprigCast takes it; at most DRAWINGS_KEPT wait at once, each at most DRAWING_KEEP_MS
export const MAX_DRAWING = 32 * 1024;
const MAX_ACT_READ = 1024 * 1024;  // the most of an act body the helper reads at all
export const DRAWINGS_KEPT = 40;
export const DRAWING_KEEP_MS = 10 * 60 * 1000;
const DRAWING_URL = /^data:image\/(webp|png);base64,[A-Za-z0-9+/]+={0,2}$/;
export const DRAWING_STYLES = ["corner", "card", "spotlight"];  // Small Corner (points), Big Card, Spotlight (Bits)
// games that offer a named boost for Bits (a hint, a cast): SprigCast's extension_perks.BOOST_PARTS
export const BOOST_PARTS = ["word_bloom", "letter_race", "picture_peek", "tier_vote", "pond_cast", "chat_walkers", "punishments", "critter_faces", "voices"];
export const ACORN_PER_CALL = 100;  // viewers' Acorn Toss parts in one /v1/points (each its own key)
const SKU_OF = { catch: "catch-", throw: "throw-", stamp: "throw-", meme: "snap-", boost: "boost-", drawing: "draw-" };  // which products pay for which act  // the products in the developer console (README)
const TXS_KEPT = 2000;  // purchases already used, so one receipt never plays twice
export const ACT_GAP_MS = 700;  // one unpaid act per viewer every 0.7 s at most: a double tap is one act, and the
// streamer's own wait (Acorn Toss's "Each Viewer Waits") is the one that paces throws (user 2026-12-26: "instant or faster")
export const TOLD_KEEP_MS = 5 * 60 * 1000;
export const FORGET_AFTER_MS = 30 * 24 * 3600 * 1000;
// What a streamer can hide on the setup page: the plugins and the Chat Bot's points as the snapshot names them, and
// the Chat Bot's commands
export const PARTS = ["break_guard", "punishments", "chat_walkers", "commands", "critter_catch", "fan_crown", "roll_call",
                      "first_five", "word_bloom", "chat_points", "levels", "next_stream", "catch_button",
                      "requests", "acorn_toss", "critter_memes", "quotes", "critter_bingo",
                      "tier_vote", "picture_peek", "letter_race", "pond_cast", "doodle_patch", "canopy_quiz",
                      "wheel_puzzle", "critter_faces", "voices"];
// Lists viewers pick from (POST /v1/extras), each hidden with its switch
const EXTRAS = { requests: "requests", throws: "acorn_toss", memes: "critter_memes", quotes: "quotes" };
const ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";
const WHEEL_DOES = ["letter", "solve", "join", "spin", "buy", "pick"];  // store/wheel_puzzle.py EXTENSION_DOES

// JWT (HS256, what Twitch extensions use) ---------------------------------------------------------------------

const enc = new TextEncoder();

function b64urlBytes(bytes) {
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function bytesOfB64(text) {
  const s = atob(text.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((text.length + 3) % 4));
  return Uint8Array.from(s, (c) => c.charCodeAt(0));
}

async function hmacKey(secretB64) {
  return crypto.subtle.importKey("raw", bytesOfB64(secretB64), { name: "HMAC", hash: "SHA-256" }, false,
                                 ["sign", "verify"]);
}

export async function signJwt(payload, secretB64) {
  const head = b64urlBytes(enc.encode(JSON.stringify({ alg: "HS256", typ: "JWT" })));
  const body = b64urlBytes(enc.encode(JSON.stringify(payload)));
  const sig = await crypto.subtle.sign("HMAC", await hmacKey(secretB64), enc.encode(`${head}.${body}`));
  return `${head}.${body}.${b64urlBytes(new Uint8Array(sig))}`;
}

export async function verifyJwt(token, secretB64, now = Date.now(), forChannel = true) {
  const parts = String(token || "").split(".");
  if (parts.length !== 3 || !secretB64) return null;
  try {
    const head = JSON.parse(new TextDecoder().decode(bytesOfB64(parts[0])));
    if (head.alg !== "HS256") return null;
    const ok = await crypto.subtle.verify("HMAC", await hmacKey(secretB64), bytesOfB64(parts[2]),
                                          enc.encode(`${parts[0]}.${parts[1]}`));
    if (!ok) return null;
    const claims = JSON.parse(new TextDecoder().decode(bytesOfB64(parts[1])));
    if (forChannel ? !claims.exp || claims.exp * 1000 < now || !claims.channel_id : claims.exp && claims.exp * 1000 < now) {
      return null;
    }
    return claims;
  } catch {
    return null;
  }
}

// Plain helpers -------------------------------------------------------------------------------------------------

const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "authorization, content-type",
  "access-control-allow-methods": "GET, POST, OPTIONS",
};

export function reply(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status, headers: { "content-type": "application/json", "cache-control": "no-store", ...CORS },
  });
}

export function code(random = crypto.getRandomValues(new Uint8Array(6))) {
  let out = "";
  for (const byte of random) out += ALPHABET[byte % ALPHABET.length];
  return out;
}

function bearer(request) {
  const value = request.headers.get("authorization") || "";
  return value.startsWith("Bearer ") ? value.slice(7).trim() : "";
}

function hasBit(mask, num) {
  try {
    return ((BigInt(`0x${mask || "0"}`) >> BigInt(num)) & 1n) === 1n;
  } catch {
    return false;
  }
}

function sameText(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

// The snapshot without what the streamer hides: it never reaches a viewer's page, live or when it opens
export function without(text, hide) {
  if (!hide.length) return text;
  let shown;
  try {
    shown = JSON.parse(text);
  } catch {
    return text;
  }
  if (Array.isArray(shown.on)) shown.on = shown.on.filter((kind) => !hide.includes(kind));
  for (const kind of hide) if (shown.boards) delete shown.boards[kind];
  if (hide.includes("punishments")) delete shown.punish;
  if (hide.includes("break_guard")) delete shown.stream;
  if (hide.includes("word_bloom")) delete shown.bloom;
  if (hide.includes("critter_catch") || hide.includes("catch_button")) delete shown.catch;
  if (hide.includes("acorn_toss")) delete shown.storm;
  if (hide.includes("critter_bingo")) delete shown.bingo;
  if (hide.includes("wheel_puzzle")) delete shown.wheel;
  if (hide.includes("pond_cast")) delete shown.pond;
  if (hide.includes("canopy_quiz")) delete shown.quiz;
  if (hide.includes("critter_faces")) delete shown.faces;
  if (hide.includes("voices")) delete shown.voices;
  if (hide.includes("chat_walkers")) { delete shown.starters; delete shown.fight; }
  return JSON.stringify(shown);
}

// One channel's data: plain logic over a storage with get/put/delete (a Durable Object's, or a Map in tests) ------

export class ChannelData {
  constructor(storage) {
    this.storage = storage;
  }

  async touch(now) {
    await this.storage.put("seen", now);
  }

  async setKey(key, now = Date.now()) {
    await this.storage.put("key", key);
    await this.storage.put("pairedAt", now);
  }

  async forgetKey() {
    await this.storage.delete("key");
    await this.storage.delete("pairedAt");
    await this.storage.delete("setup");
    await this.storage.delete("share");  // a new pairing starts with sharing off: the streamer turns it on again
  }

  // For the streamer's setup page. A SprigCast paired before pairedAt was kept is paired since 0.
  async pairing() {
    const hide = await this.hidden();
    if (!(await this.storage.get("key"))) return { paired: false, pairedAt: 0, seen: 0, hide };
    return { paired: true, pairedAt: (await this.storage.get("pairedAt")) || 0,
             seen: (await this.storage.get("seen")) || 0, hide, setup: (await this.storage.get("setup")) || {} };
  }

  async setSetup(parts) {
    const kept = {};
    for (const part of PARTS) {
      const row = parts && parts[part];
      if (Array.isArray(row)) kept[part] = [row[0] === true, String(row[1] || "").slice(0, 160)];
    }
    await this.storage.put("setup", kept);
  }

  async hidden() {
    return (await this.storage.get("hide")) || [];
  }

  async setHidden(hide) {
    const wanted = Array.isArray(hide) ? hide : [];
    const kept = PARTS.filter((part) => wanted.includes(part));
    await this.storage.put("hide", kept);
    return kept;
  }

  // What every viewer sees now, as the text sent
  async shown() {
    return without((await this.storage.get("snapshot")) || "{}", await this.hidden());
  }

  async keyMatches(key) {
    const kept = (await this.storage.get("key")) || "";
    return Boolean(kept) && sameText(kept, key);
  }

  async setSnapshot(text) {
    await this.storage.put("snapshot", text);
  }

  async mergeJournals(keepers) {
    const all = (await this.storage.get("keepers")) || {};
    const puts = {};
    const drops = [];
    for (const [id, row] of Object.entries(keepers || {})) {
      if (!VIEWER_KEY.test(id) || typeof row !== "object" || row === null) continue;
      all[id] = { name: String(row.name || "").slice(0, 40), v: String(row.v || "").slice(0, 64),
                  g: String(row.g || "").slice(0, 64), title: String(row.title || "").slice(0, 40) };
      // "lv": the level each caught critter was caught at, two hex digits a critter in number order over "v". Kept
      // under the viewer's own key, so the one list of every journal stays small
      const lv = typeof row.lv === "string" && /^[0-9a-f]{2,512}$/.test(row.lv) ? row.lv : "";
      if (lv) puts[`lv:${id}`] = lv;
      else drops.push(`lv:${id}`);
    }
    for (let i = 0; i < drops.length; i += 128) await this.storage.delete(drops.slice(i, i + 128));  // (128 keys a call)
    const rows = Object.entries(puts);
    for (let i = 0; i < rows.length; i += 128) await this.storage.put(Object.fromEntries(rows.slice(i, i + 128)));
    const ids = Object.keys(all);
    for (const id of ids.slice(0, Math.max(0, ids.length - MAX_KEEPERS))) delete all[id];
    await this.storage.put("keepers", all);
  }

  async setCommands(rows) {
    const kept = [];
    for (const row of Array.isArray(rows) ? rows : []) {
      if (!Array.isArray(row) || !/^[a-z0-9_-]{1,25}$/.test(String(row[0] || ""))) continue;
      const who = row[2] || "";
      if (!["", "subscribers", "vips"].includes(who)) continue;  // moderators' commands are never listed
      const cost = Number.isInteger(row[3]) && row[3] > 0 ? Math.min(row[3], 1e9) : 0;
      kept.push([String(row[0]), String(row[1] || "").slice(0, 100), who, cost]);
      if (kept.length >= MAX_COMMAND_ROWS) break;
    }
    await this.storage.put("commands", kept);
  }

  async mergePoints(viewers) {
    await this.mergeNumbers("points", 3, viewers);
  }

  // Acorn Toss's part of each viewer (Pouch, medals, Stamp Card, Golden Acorns), one key each: {"p": [[item, n]],
  // "m": [[item, medal, throws]], "s": [in a row, goal, stamped today 0/1, a missed day to buy 0/1], "g": n}; null drops
  // Each viewer's partner critter (Starter Critters): {"key", "num", "glimmer", "level", "xp": [have, need], "next",
  // "at", "type", "stats": [Health, Power, Guard, Speed], "moves": [[name, type, kind, power]], "learned": the same for every move it unlocked, "bond", "touch"}, one
  // key each; null drops it
  async mergePartners(viewers) {
    const puts = {};
    const drops = [];
    const count = (n) => Number.isInteger(n) && n >= 0 && n <= 1e9;
    const word = (w) => typeof w === "string" && /^[a-z0-9 '_-]{1,30}$/i.test(w);
    for (const [id, row] of Object.entries(viewers || {}).slice(0, 200)) {
      if (!VIEWER_KEY.test(id)) continue;
      if (row === null) { drops.push(`partner:${id}`); continue; }
      if (!row || typeof row !== "object" || !word(row.key) || !count(row.num) || !count(row.level)) continue;
      if (!Array.isArray(row.xp) || row.xp.length !== 2 || !row.xp.every(count)) continue;
      puts[`partner:${id}`] = { key: row.key, num: row.num, glimmer: row.glimmer === true, level: row.level, xp: row.xp,
                                next: word(row.next) ? row.next : null, at: count(row.at) ? row.at : null };
      // its battle side (type, stats, the moves it knows, bond): only what has the right shape is kept
      const kept = puts[`partner:${id}`];
      if (typeof row.type === "string" && /^[A-Za-z]{1,12}( \/ [A-Za-z]{1,12})?$/.test(row.type)) kept.type = row.type;
      if (Array.isArray(row.stats) && row.stats.length === 4 && row.stats.every(count)) kept.stats = row.stats;
      if (Array.isArray(row.moves)) {
        kept.moves = row.moves.slice(0, 6).filter((m) => Array.isArray(m) && m.length === 4 && word(m[0]) && word(m[1])
                                                         && word(m[2]) && count(m[3]));
      }
      if (Array.isArray(row.learned)) {  // every move it has unlocked: the ones outside its four can be swapped in
        kept.learned = row.learned.slice(0, 16).filter((m) => Array.isArray(m) && m.length === 4 && word(m[0]) && word(m[1])
                                                              && word(m[2]) && count(m[3]));
      }
      if (Array.isArray(row.team)) {  // who comes out in a team battle: [number, glimmer, level], the partner first
        kept.team = row.team.slice(0, 3).filter((t) => Array.isArray(t) && t.length === 3 && count(t[0])
                                                       && typeof t[1] === "boolean" && count(t[2]));
      }
      if (count(row.bond)) kept.bond = row.bond;
      if (word(row.touch)) kept.touch = row.touch;
      // its health between fights (Briar, for the phone's Bag): "hurt" [missing thousandths, Unix seconds when that
      // was so], "used" [[move, missing thousandths, Unix seconds, full count]] and a lasting "effect"; the page
      // works the healing out itself, so nothing is sent again while it heals
      const part = (n) => Number.isInteger(n) && n >= 0 && n <= 1000;
      if (Array.isArray(row.hurt) && row.hurt.length === 2 && part(row.hurt[0]) && count(row.hurt[1])) kept.hurt = row.hurt;
      if (Array.isArray(row.used)) {
        const used = row.used.slice(0, 16).filter((u) => Array.isArray(u) && u.length === 4 && word(u[0]) && part(u[1])
                                                         && count(u[2]) && count(u[3]));
        if (used.length) kept.used = used;
      }
      if (word(row.effect)) kept.effect = row.effect;
    }
    if (drops.length) await this.storage.delete(drops);
    if (Object.keys(puts).length) await this.storage.put(puts);
  }

  // A viewer's critter fight (Chat Walkers' move buttons), one key each, with when it came: {"fight", "you" and "foe":
  // {name, level, types}, "moves": [[name, type, kind, power]]}; null drops it. It's sent once a fight (no health, no
  // turns: the stream shows those), and the page asks for it once a fight.
  async mergeFights(viewers, now = Date.now()) {
    const puts = {};
    const drops = [];
    const count = (n) => Number.isInteger(n) && n >= 0 && n <= 1e9;
    const word = (w) => typeof w === "string" && /^[a-z0-9 '_-]{1,30}$/i.test(w);
    const name = (w) => String(w || "").replace(/[\u0000-\u001f<>]/g, " ").trim().slice(0, 25);
    const side = (f) => (f && typeof f === "object" && count(f.level)
      ? { name: name(f.name), level: f.level, types: (Array.isArray(f.types) ? f.types : []).filter(word).slice(0, 2) } : null);
    for (const [id, row] of Object.entries(viewers || {}).slice(0, 200)) {
      if (!VIEWER_KEY.test(id)) continue;
      if (row === null) { drops.push(`fight:${id}`); continue; }
      if (!row || typeof row !== "object" || !/^[0-9-]{1,24}$/.test(String(row.fight))) continue;
      const you = side(row.you);
      const foe = side(row.foe);
      const moves = (Array.isArray(row.moves) ? row.moves : []).slice(0, 4)
        .filter((m) => Array.isArray(m) && m.length === 4 && word(m[0]) && word(m[1]) && word(m[2]) && count(m[3]));
      if (!you || !foe || !moves.length) continue;
      puts[`fight:${id}`] = { fight: String(row.fight), you, foe, moves, at: now };
    }
    if (drops.length) await this.storage.delete(drops);
    if (Object.keys(puts).length) await this.storage.put(puts);
  }

  // The viewer's fight (one SprigCast never said was over, because it closed, goes after FIGHT_KEPT_MS)
  async fight(userId, now = Date.now()) {
    if ((await this.hidden()).includes("chat_walkers")) return null;
    const row = await this.storage.get(`fight:${userId}`);
    if (!row) return null;
    if (now - row.at > FIGHT_KEPT_MS) {
      await this.storage.delete(`fight:${userId}`);
      return null;
    }
    const { at, ...shown } = row;
    return shown;
  }

  // Pond Cast's part of each viewer, one key each: their fish Dex {"v": caught numbers as hex, "n", "of", "best": [number, cm]}
  async mergePond(viewers) {
    const puts = {};
    const count = (n) => Number.isInteger(n) && n >= 0 && n <= 1e6;
    for (const [id, row] of Object.entries(viewers || {}).slice(0, 200)) {
      if (!VIEWER_KEY.test(id) || !row || typeof row !== "object") continue;
      if (typeof row.v !== "string" || !/^[0-9a-f]{1,256}$/.test(row.v) || !count(row.n) || !count(row.of)) continue;
      const best = Array.isArray(row.best) && row.best.length === 2 && row.best.every(count) ? row.best : [];
      puts[`pond:${id}`] = { v: row.v, n: row.n, of: row.of, best };
    }
    if (Object.keys(puts).length) await this.storage.put(puts);
  }

  async mergeAcorn(viewers) {
    const puts = {};
    const drops = [];
    const word = (w) => typeof w === "string" && /^[a-z0-9:_ -]{1,40}$/i.test(w);
    const count = (n) => Number.isInteger(n) && n >= 0 && n <= 1e6;
    for (const [id, row] of Object.entries(viewers || {}).slice(0, ACORN_PER_CALL)) {
      if (!VIEWER_KEY.test(id)) continue;
      if (row === null) { drops.push(`acorn:${id}`); continue; }
      if (!row || typeof row !== "object") continue;
      const kept = {
        p: (Array.isArray(row.p) ? row.p : []).filter((r) => Array.isArray(r) && word(r[0]) && count(r[1])).slice(0, 40)
          .map((r) => [r[0], r[1]]),
        m: (Array.isArray(row.m) ? row.m : []).filter((r) => Array.isArray(r) && word(r[0]) && ["", "bronze", "silver", "gold",
          "platinum"].includes(r[1]) && count(r[2])).slice(0, 24).map((r) => [r[0], r[1], r[2]]),
        s: Array.isArray(row.s) && row.s.length === 4 && row.s.every(count) ? row.s : [0, 0, 0, 0],
        g: count(row.g) ? row.g : 0,
      };
      puts[`acorn:${id}`] = kept;
    }
    if (drops.length) await this.storage.delete(drops);
    if (Object.keys(puts).length) await this.storage.put(puts);
  }

  // Canopy Quiz: [place this game, score this game, place this month, points this month] by Twitch id; the game's
  // score may be below 0; all zeros drops one
  async mergeQuiz(viewers) {
    if (!viewers || !Object.keys(viewers).length) return;
    const all = (await this.storage.get("quiz")) || {};
    const whole = (n) => Number.isInteger(n) && Math.abs(n) <= 1e12;
    for (const [id, row] of Object.entries(viewers)) {
      if (!VIEWER_KEY.test(id) || !Array.isArray(row) || row.length !== 4 || !row.every(whole)) continue;
      if (row.every((n) => n === 0)) delete all[id];
      else all[id] = row;
    }
    const ids = Object.keys(all);
    for (const id of ids.slice(0, Math.max(0, ids.length - MAX_RANKED))) delete all[id];
    await this.storage.put("quiz", all);
  }

  async mergeLevels(viewers) {
    await this.mergeNumbers("levels", 5, viewers);
  }

  // Rows of `size` whole numbers by Twitch id: the changed ones over what's kept, all zeros drops one
  async mergeNumbers(where, size, viewers) {
    if (!viewers || !Object.keys(viewers).length) return;
    const all = (await this.storage.get(where)) || {};
    const whole = (n) => Number.isInteger(n) && n >= 0 && n <= 1e12;
    for (const [id, row] of Object.entries(viewers || {})) {
      if (!VIEWER_KEY.test(id) || !Array.isArray(row) || row.length !== size || !row.every(whole)) continue;
      if (row.every((n) => n === 0)) delete all[id];
      else all[id] = row;
    }
    const ids = Object.keys(all);
    for (const id of ids.slice(0, Math.max(0, ids.length - MAX_RANKED))) delete all[id];
    await this.storage.put(where, all);
  }

  async state(userId) {
    const hide = await this.hidden();
    const out = { snapshot: JSON.parse(await this.shown()) };
    const commands = (await this.storage.get("commands")) || [];
    if (commands.length && !hide.includes("commands")) out.commands = commands;
    const schedule = await this.storage.get("schedule");
    if (schedule && !hide.includes("next_stream") && (schedule.next || schedule.slots.length)) out.schedule = schedule;
    const extras = (await this.storage.get("extras")) || {};
    for (const [key, part] of Object.entries(EXTRAS)) {
      if (extras[key] !== undefined && !hide.includes(part)) out[key] = extras[key];
    }
    if (userId) {
      const keepers = (await this.storage.get("keepers")) || {};
      const walkers = (await this.storage.get("walkers")) || {};
      const points = ((await this.storage.get("points")) || {})[userId];
      const level = ((await this.storage.get("levels")) || {})[userId];
      out.journal = keepers[userId] || { v: "", g: "" };
      const lv = keepers[userId] ? await this.storage.get(`lv:${userId}`) : "";
      if (lv) out.journal = { ...out.journal, lv };
      out.walker = walkers[userId] || null;
      out.points = points && !hide.includes("chat_points") ? { rank: points[0], score: points[1], points: points[2] } : null;
      let acorn = hide.includes("acorn_toss") && hide.includes("critter_memes") ? null
        : await this.storage.get(`acorn:${userId}`);
      if (acorn && hide.includes("acorn_toss")) {  // Acorn Toss hidden: only the saved snaps (Critter Memes) show
        const snaps = (acorn.p || []).filter(([item]) => item === "snap" || item.startsWith("boost:") || item.startsWith("draw:"));
        acorn = snaps.length ? { p: snaps } : null;
      }
      if (acorn) out.acorn = acorn;
      const pond = hide.includes("pond_cast") ? null : await this.storage.get(`pond:${userId}`);
      if (pond) out.pond = pond;
      const partner = hide.includes("chat_walkers") ? null : await this.storage.get(`partner:${userId}`);
      if (partner) out.partner = partner;
      const quiz = hide.includes("canopy_quiz") ? null : ((await this.storage.get("quiz")) || {})[userId];
      if (quiz) out.quiz = { rank: quiz[0], score: quiz[1], monthRank: quiz[2], month: quiz[3] };
      if (level && !hide.includes("levels")) {
        out.level = { rank: level[0], level: level[1], into: level[2], next: level[3], xp: level[4] };
      }
    }
    return out;
  }

  // `starter`: their first critter, one of the channel's starters (the snapshot's "starters"), before they have a
  // partner. SprigCast checks it again and answers with the viewer's partner (mergePartners).
  async pick(userId, num, glimmer, starter = false, phone = null) {
    const keepers = (await this.storage.get("keepers")) || {};
    const mine = keepers[userId];
    if (!Number.isInteger(num) || num < 1 || num > 151) return "no such critter";
    if (starter) {
      let offered = [];
      try {
        offered = JSON.parse((await this.storage.get("snapshot")) || "{}").starters || [];
      } catch { /* no snapshot yet */ }
      if (glimmer || !Array.isArray(offered) || !offered.includes(num)) return "that isn't a starter";
      if (await this.storage.get(`partner:${userId}`)) return "you already picked your starter";
    } else if (!mine || !hasBit(glimmer ? mine.g : mine.v, num)) return "not caught yet";
    const picks = (await this.storage.get("picks")) || [];
    picks.push({ user: userId, name: (mine && mine.name) || (phone ? String(phone.name || "").slice(0, 40) : ""), num,
                 glimmer: Boolean(glimmer), ...(starter ? { starter: true } : {}), ...(phone ? { from: "phone" } : {}) });
    await this.storage.put("picks", picks.slice(-MAX_PICKS));
    const walkers = (await this.storage.get("walkers")) || {};
    walkers[userId] = { num, glimmer: Boolean(glimmer) };
    await this.storage.put("walkers", walkers);
    return "";
  }

  // Sharing with the companion app (SprigCast's switch): {on, name, places}, or null
  async setShare(body, channel = "") {
    const place = (v) => String(v || "").replace(/[\u0000-\u001f]/g, " ").trim().slice(0, 40);
    const places = {};
    for (const key of ["twitch", "youtube", "kick"]) if (body && body.places && body.places[key]) places[key] = place(body.places[key]);
    // keys: 2 = this SprigCast knows "youtube:..." and "kick:..." viewers (an older one only knows Twitch ids)
    const share = { on: Boolean(body && body.on === true), name: place(body && body.name), places, channel: String(channel),
                    keys: body && body.keys === 2 ? 2 : 1 };
    await this.storage.put("share", share);
    return share;
  }

  // Sharing went off: every YouTube and Kick viewer's rows go (only phones bring them; Twitch ids stay for the
  // extension). SprigCast sends them all again when sharing comes back on.
  async dropPhoneViewers() {
    await this.dropViewers((id) => /^(youtube|kick):/.test(id));
  }

  // Every row of the viewers `gone` picks; `queued`: their waiting acts, picks and tap ids too
  async dropViewers(gone, queued = true) {
    const phoneOnly = gone;
    for (const key of ["keepers", "points", "levels", "quiz", "walkers", "told", "actAt", "moveTaps"]) {
      const all = await this.storage.get(key);
      if (!all || !Object.keys(all).some(phoneOnly)) continue;
      for (const id of Object.keys(all)) if (phoneOnly(id)) delete all[id];
      await this.storage.put(key, all);
    }
    for (const key of queued ? ["acts", "picks"] : []) {
      const rows = (await this.storage.get(key)) || [];
      const kept = rows.filter((row) => !phoneOnly(String(row.user || "")));
      if (kept.length !== rows.length) await this.storage.put(key, kept);
    }
    const taps = queued ? (await this.storage.get("tapIds")) || [] : [];
    const keptTaps = taps.filter((id) => !phoneOnly(id.split("|")[0]));
    if (keptTaps.length !== taps.length) await this.storage.put("tapIds", keptTaps);
    if (!this.storage.list) return;
    for (const row of ["acorn", "pond", "partner", "fight", "lv"]) {
      const found = [...(await this.storage.list({ prefix: `${row}:` })).keys()]
        .filter((key) => phoneOnly(key.slice(row.length + 1)));
      for (let i = 0; i < found.length; i += 128) await this.storage.delete(found.slice(i, i + 128));
    }
  }

  // Delete My Data: one viewer's rows here go, and the channel won't keep new ones until they play here again
  async forgetViewer(viewer) {
    await this.dropViewers((id) => id === viewer);
    const out = (await this.storage.get("optout")) || [];
    if (!out.includes(viewer)) out.push(viewer);
    await this.storage.put("optout", out.slice(-MAX_KEEPERS));
  }

  // They played here again: they want to be kept
  async optBackIn(viewer) {
    const out = (await this.storage.get("optout")) || [];
    if (out.includes(viewer)) await this.storage.put("optout", out.filter((id) => id !== viewer));
  }

  // SprigCast sent rows: any for a viewer who asked to be deleted go again
  async scrubOptouts() {
    const out = (await this.storage.get("optout")) || [];
    if (out.length) await this.dropViewers((id) => out.includes(id), false);
  }

  async sharing() {
    return Boolean(((await this.storage.get("share")) || {}).on) && Boolean(await this.storage.get("key"));
  }

  // A phone tap already played (its id, kept per viewer so one phone can't use up another's)
  async tapPlayed(viewer, id) {
    return ((await this.storage.get("tapIds")) || []).includes(`${viewer}|${id}`);
  }

  async keepTap(viewer, id) {
    const ids = (await this.storage.get("tapIds")) || [];
    ids.push(`${viewer}|${id}`);
    await this.storage.put("tapIds", ids.slice(-TAPS_KEPT));
  }

  // Can this channel's SprigCast take an act or pick from this viewer: Twitch ids always, YouTube and Kick ones
  // only when it said it knows them (an older one would file them under a made-up Twitch key)
  async takesViewer(viewer) {
    return /^\d{1,20}$/.test(viewer) || ((await this.storage.get("share")) || {}).keys === 2;
  }

  async takePicks() {
    const picks = (await this.storage.get("picks")) || [];
    await this.storage.put("picks", []);
    return picks;
  }

  // What SprigCast set out for viewers to pick from, without what the streamer hides
  async setExtras(body) {
    const kept = {};
    for (const key of Object.keys(EXTRAS)) if (body && body[key] !== undefined) kept[key] = body[key];
    await this.storage.put("extras", kept);
  }

  // Small pictures of the streamer's own throwables (and Critter Memes' own pictures, under "memes"): data URLs of
  // pictures only, each a little one, both inside the one body limit (MAX_PICTURES)
  async setPictures(body) {
    const only = (from) => {
      const kept = {};
      for (const [id, url] of Object.entries(from || {}).slice(0, 24)) {
        if (/^my:.{1,30}$/.test(id) && typeof url === "string" && url.length <= MAX_PICTURE && PICTURE_URL.test(url)) {
          kept[id] = url;
        }
      }
      return kept;
    };
    await this.storage.put("pictures", only(body && body.throws));
    await this.storage.put("memePictures", only(body && body.memes));
  }

  async pictures() {
    const hide = await this.hidden();
    return { throws: hide.includes("acorn_toss") ? {} : (await this.storage.get("pictures")) || {},
             memes: hide.includes("critter_memes") ? {} : (await this.storage.get("memePictures")) || {} };
  }

  async setSchedule(body) {
    const whole = (n) => Number.isInteger(n) && n > 0 && n < 1e11;
    const slots = (Array.isArray(body && body.slots) ? body.slots : []).filter(whole).slice(0, 14);
    await this.storage.put("schedule", { next: whole(body && body.next) ? body.next : 0, slots,
                                         label: String((body && body.label) || "").slice(0, 40) });
  }

  // A viewer's act, checked for shape only (SprigCast checks the rest, spends points and answers). "" or why not.
  async act(userId, body, now = Date.now(), phone = null) {
    const kind = String((body && body.kind) || "");
    const hide = await this.hidden();
    const part = kind === "boost" ? (BOOST_PARTS.includes(body.part) ? body.part : "")
      : { punish: "punishments", catch: "catch_button", request: "requests", throw: "acorn_toss", meme: "critter_memes",
          guess: "word_bloom", bingo: "critter_bingo", stamp: "acorn_toss", drawing: "doodle_patch",
          wheel: "wheel_puzzle", answer: "canopy_quiz", move: "chat_walkers", swap: "chat_walkers",
          bait: "pond_cast", team: "chat_walkers", face: "critter_faces",
          voice: "voices" }[kind];
    if (!part) return "not something the extension does";
    if (hide.includes(part)) return "the streamer turned this off";
    const last = (await this.storage.get("actAt")) || {};
    if (!(body && body.bits) && now - (last[userId] || 0) < ACT_GAP_MS) return "one moment: that was a little fast";
    const row = { user: userId, kind, at: now };
    if (phone) {  // the companion app: its own name (SprigCast can't look up a YouTube or Kick name), and never Bits
      row.from = "phone";
      row.name = String(phone.name || "").slice(0, 40);
    }
    const bits = phone ? null : body && body.bits;
    if (bits) {
      if (!SKU_OF[kind] || !bits.sku.startsWith(SKU_OF[kind])) return "that purchase is for something else";
      if (((await this.storage.get("txs")) || []).includes(bits.tx)) return "that purchase was used already";
      row.bits = bits.amount;
    }
    const short = (text, most) => String(text || "").replace(/[\u0000-\u001f]/g, " ").trim().slice(0, most);
    if (kind === "request" || kind === "throw") {
      row.id = short(body.id, 40);
      if (!row.id) return "pick one first";
      if (kind === "request") row.note = short(body.note, 100);
      if (kind === "throw") {
        row.x = Math.min(1, Math.max(0, Number(body.x) || 0));
        row.y = Math.min(1, Math.max(0, Number(body.y) || 0));
        if ([10, 25].includes(body.n)) row.n = body.n;  // a bundle, into the Pouch
        if (body.pouch === true) row.pouch = true;  // thrown from the Pouch
        if (body.note) row.note = short(body.note, 100);  // what Chimeling Says says
      }
    } else if (kind === "catch" && body.partner === true) {  // Send Partner: their partner wears the wild critter down
      if (bits) return "that one is free";
      row.partner = true;
    } else if (kind === "catch" && body.use !== undefined) {  // an item from their bag used on their partner: free
      if (bits) return "that one is from your bag";
      row.use = typeof body.use === "string" && /^[a-z]{1,12}$/.test(body.use) ? body.use : "";
      if (!row.use) return "pick one first";
    } else if (kind === "catch" && (body.buy !== undefined || body.jar !== undefined)) {
      // The Basket shop (user 2026-12-26): "buy" puts Baskets of a kind in their bag, for points ("n" of them) or as
      // a Bits pack (SprigCast decides what the Bits amount buys, never the page); "jar" throws one from the bag
      const kindOf = (word) => (typeof word === "string" && /^[a-z]{1,12}$/.test(word) ? word : "");
      if (body.buy !== undefined) {
        row.buy = kindOf(body.buy);
        if (!row.buy) return "pick one first";
        if (!bits) {
          row.n = Number(body.n === undefined ? 1 : body.n);
          if (!Number.isInteger(row.n) || row.n < 1 || row.n > 25) return "pick one first";
        }
      } else {
        if (bits) return "that one is from your bag";
        row.jar = kindOf(body.jar);
        if (!row.jar) return "pick one first";
      }
    } else if (kind === "punish") {  // a line off the Punish page for points (SprigCast checks the cost still fits)
      if (bits) return "that one is for points";
      row.id = Number(body.id);
      row.cost = Number(body.cost);
      if (!Number.isInteger(row.id) || row.id < 0 || row.id > 40 || !Number.isInteger(row.cost) || row.cost < 1) return "pick one first";
    } else if (kind === "bait") {  // Pond Cast's bait shop: points only (SprigCast checks the bait and charges)
      if (bits) return "that one is for points";
      row.id = short(body.id, 16).toLowerCase().replace(/[^a-z0-9_]/g, "");
      row.n = Number(body.n === undefined ? 1 : body.n);
      if (!row.id || !Number.isInteger(row.n) || row.n < 1 || row.n > 25) return "pick one first";
    } else if (kind === "boost") {  // a game's named boost: for Bits, or one SprigCast saved for them (it checks)
      row.part = part;
      row.id = short(body.id, 20).toLowerCase().replace(/[^a-z0-9_]/g, "");
      if (!row.id) return "pick one first";
      // ("points": one the game sells for the streamer's points, as Pond Cast's cast; SprigCast checks and charges)
      if (!bits && body.saved !== true && body.points !== true) return "that one is for Bits";
      if (!bits && body.saved === true) row.saved = true;
      else if (!bits) row.points = true;
    } else if (kind === "meme") {
      row.id = short(body.id, 40);
      row.top = short(body.top, 60);
      row.bottom = short(body.bottom, 60);
      const mood = short(body.mood, 12).toLowerCase().replace(/[^a-z]/g, "");
      if (mood) row.mood = mood;  // the critter's pose and face (SprigCast knows which there are)
      if (body.credit === false) row.credit = false;  // the viewer leaves their name off the meme
      if (body.saved === true) row.saved = true;  // a saved snap from Snap the Streamer (SprigCast checks it)
      if (bits && row.id !== "cam") return "Bits only pay for Snap the Streamer";
      if (!row.id || !(row.top || row.bottom)) return "pick a picture and write a caption";
    } else if (kind === "drawing") {  // Doodle Patch: Small Corner for points, Big Card and Spotlight for Bits
      row.style = DRAWING_STYLES.includes(body.style) ? body.style : "";
      // Bits already used never stop here: the row goes on (a Big Card when the style is wrong, no picture when
      // the picture is bad) and SprigCast saves the turn in the viewer's Pouch
      if (bits && (!row.style || row.style === "corner")) row.style = "card";
      if (!row.style) return "pick how your drawing shows";
      if (body.saved === true && !bits) row.saved = true;  // a turn saved from a Big Card or Spotlight (SprigCast checks it)
      if (row.style !== "corner" && !bits && !row.saved) return "that one is for Bits";
      const url = body.picture;
      const good = typeof url === "string" && url.length <= MAX_DRAWING && DRAWING_URL.test(url);
      if (!good && !bits) return "that drawing is too big or isn't a picture";
      row.id = good ? await this.keepDrawing(url, now) : "";
    } else if (kind === "bingo") {
      row.round = short(body.round, 20);
      if (!row.round) return "no game of Critter Bingo is on";
    } else if (kind === "wheel") {  // Lucky Leaf Wheel: free, played as if typed in chat (SprigCast checks the turn)
      if (bits) return "that one is free";
      row.round = short(body.round, 20);
      row.do = WHEEL_DOES.includes(body.do) ? body.do : "";
      if (!row.do) return "not something the wheel does";
      if (!row.round && row.do !== "join") return "no puzzle is up right now";
      const value = String(body.value || "");
      if (row.do === "letter") {
        if (!/^[A-Z]$/.test(value)) return "pick a letter";
        row.value = value;
      } else if (row.do === "buy") {
        if (!/^[AEIOU]$/.test(value)) return "pick a vowel";
        row.value = value;
      } else if (row.do === "pick") {  // the Bonus Round: three consonants and a vowel
        row.value = value.toUpperCase().replace(/[^A-Z]/g, "").slice(0, 4);
        if (row.value.length !== 4) return "pick 3 consonants and a vowel";
      } else if (row.do === "solve") {  // only ever compared with the answer: never shown, said or kept
        row.value = short(value, 60);
        if (!row.value) return "type the whole answer";
      }
    } else if (kind === "answer") {  // Canopy Quiz's Final Bloom: a wager (game points only) or an answer, never shown to others
      if (bits) return "that one isn't for Bits";
      row.round = short(body.round, 20);
      if (!row.round) return "Final Bloom isn't open right now";
      if (body.all === true) row.all = true;
      else if (Number.isInteger(body.wager) && body.wager >= 0 && body.wager <= 1e9) row.wager = body.wager;
      else {
        row.text = short(body.text, 60);
        if (!row.text) return "type your answer";
      }
    } else if (kind === "move") {  // a move button in a critter fight: free (SprigCast checks the fight and the move)
      if (bits) return "that one is free";
      row.round = short(body.round, 24).replace(/[^0-9-]/g, "");
      row.move = short(body.move, 30);
      if (!row.round || !/^[a-z0-9 '_-]{1,30}$/i.test(row.move)) return "pick a move";
      // a fight has a few dozen turns: more taps than MOVES_A_FIGHT from one viewer aren't kept (calls are counted)
      const taps = (await this.storage.get("moveTaps")) || {};
      const [fight, n] = taps[userId] || ["", 0];
      if (fight === row.round && n >= MOVES_A_FIGHT) return "that's plenty of moves for one fight: your critter picks the rest";
      taps[userId] = [row.round, fight === row.round ? n + 1 : 1];
      for (const id of Object.keys(taps).slice(0, -300)) delete taps[id];
      await this.storage.put("moveTaps", taps);
    } else if (kind === "swap") {  // a partner's move swapped for one it has unlocked: free (SprigCast checks both)
      if (bits) return "that one is free";
      row.out = short(body.out, 30);
      row.in = short(body.in, 30);
      const move = /^[a-z0-9 '_-]{1,30}$/i;
      if (!move.test(row.out) || !move.test(row.in) || row.out === row.in) return "pick two moves";
    } else if (kind === "team") {  // their team of up to three, the lead first: free (SprigCast checks they have them)
      if (bits) return "that one is free";
      const team = (Array.isArray(body.team) ? body.team : []).slice(0, 4);
      if (team.length < 1 || team.length > 3) return "pick one to three critters";
      if (!team.every((t) => Array.isArray(t) && t.length === 2 && Number.isInteger(t[0]) && t[0] >= 1 && t[0] <= 151
                             && typeof t[1] === "boolean")) return "pick one to three critters";
      if (new Set(team.map(([num, glimmer]) => `${num}:${glimmer}`)).size < team.length) return "each critter once";
      row.team = team.map(([num, glimmer]) => [num, glimmer]);
    } else if (kind === "face") {  // a free face filter (Critter Faces checks it's free, one at a time and the wait)
      if (bits) return "that one is free";
      row.id = short(body.id, 20);
      if (!/^[a-z]{1,20}$/.test(row.id)) return "pick a filter";
    } else if (kind === "voice") {  // a free voice (Viewer Voices checks it is free; voices wait their turn)
      if (bits) return "that one is free";
      row.id = short(body.id, 20);
      if (!/^[a-z_]{1,20}$/.test(row.id)) return "pick a voice";
    } else if (kind === "guess") {
      row.word = short(body.word, 20).toLowerCase().replace(/[^a-z]/g, "");
      if (!row.word) return "type a word";
    }
    if (bits) {
      const txs = (await this.storage.get("txs")) || [];
      txs.push(bits.tx);
      await this.storage.put("txs", txs.slice(-TXS_KEPT));
    }
    const acts = (await this.storage.get("acts")) || [];
    acts.push(row);
    await this.storage.put("acts", acts.slice(-MAX_ACTS));
    last[userId] = now;
    for (const [id, at] of Object.entries(last)) if (now - at > 60000) delete last[id];
    await this.storage.put("actAt", last);
    return "";
  }

  // A viewer's drawing waits under its own key (a Durable Object value holds at most 128 KB: never in the act row);
  // the oldest go past DRAWINGS_KEPT, and any older than DRAWING_KEEP_MS
  async keepDrawing(url, now = Date.now()) {
    const id = b64urlBytes(crypto.getRandomValues(new Uint8Array(12)));
    const all = (await this.storage.get("drawings")) || [];
    const kept = all.filter(([, at]) => now - at < DRAWING_KEEP_MS);
    const old = all.filter(([, at]) => now - at >= DRAWING_KEEP_MS);
    kept.push([id, now]);
    while (kept.length > DRAWINGS_KEPT) old.push(kept.shift());
    await this.storage.put({ [`drawing:${id}`]: url, drawings: kept });
    if (old.length) await this.storage.delete(old.map(([k]) => `drawing:${k}`));
    // wake up by the time this one is due to go, even if no other drawing comes (alarm() sweeps)
    const due = now + DRAWING_KEEP_MS;
    const alarm = await this.storage.getAlarm();
    if (alarm === null || alarm === undefined || alarm > due) await this.storage.setAlarm(due);
    return id;
  }

  // Drawings older than DRAWING_KEEP_MS go; the time the next one is due, or 0 when none wait
  async sweepDrawings(now = Date.now()) {
    const all = (await this.storage.get("drawings")) || [];
    const kept = all.filter(([, at]) => now - at < DRAWING_KEEP_MS);
    const old = all.filter(([, at]) => now - at >= DRAWING_KEEP_MS);
    if (old.length) {
      await this.storage.delete(old.map(([k]) => `drawing:${k}`));
      await this.storage.put("drawings", kept);
    }
    return kept.length ? Math.min(...kept.map(([, at]) => at)) + DRAWING_KEEP_MS : 0;
  }

  // SprigCast takes a drawing once: it's deleted here as it goes
  async takeDrawing(id) {
    if (!/^[A-Za-z0-9_-]{8,32}$/.test(String(id || ""))) return null;
    const url = await this.storage.get(`drawing:${id}`);
    if (url === undefined) return null;
    await this.storage.delete(`drawing:${id}`);
    await this.storage.put("drawings", ((await this.storage.get("drawings")) || []).filter(([k]) => k !== id));
    return url;
  }

  async takeActs() {
    const acts = (await this.storage.get("acts")) || [];
    if (acts.length) await this.storage.put("acts", []);
    const forgets = (await this.storage.get("forgets")) || [];  // Delete My Data asks (never cut by MAX_ACTS)
    if (forgets.length) await this.storage.put("forgets", []);
    return [...forgets, ...acts];
  }

  async setTold(told, now = Date.now()) {
    const all = (await this.storage.get("told")) || {};
    for (const [id, text] of Object.entries(told || {})) {
      if (VIEWER_KEY.test(id)) all[id] = { text: String(text || "").slice(0, 200), at: now };
    }
    for (const [id, row] of Object.entries(all)) if (now - row.at > TOLD_KEEP_MS) delete all[id];
    await this.storage.put("told", all);
  }

  async told(userId) {
    return ((await this.storage.get("told")) || {})[userId] || null;
  }
}

// Twitch: the extension's message to every viewer of a channel ------------------------------------------------

// Bits: the receipt Twitch hands the viewer's page after a purchase (onTransactionComplete), signed with the
// extension secret. What it bought, or null when it isn't a real receipt for this viewer.
export async function bitsOf(receipt, userId, secretB64, now = Date.now()) {
  const claims = await verifyJwt(receipt, secretB64, now, false);
  const data = claims && claims.topic === "bits_transaction_receipt" && claims.data;
  const product = data && data.product;
  if (!product || String(data.userId) !== String(userId) || !data.transactionId) return null;
  const amount = Number(product.cost && product.cost.amount);
  if (!BITS_SKU.test(String(product.sku)) || !Number.isInteger(amount) || amount < 1) return null;
  return { sku: String(product.sku), amount, tx: String(data.transactionId).slice(0, 80) };
}

export async function broadcast(env, channel, message, fetcher = fetch) {
  if (!env.EXT_SECRET || !env.EXT_CLIENT_ID || !env.EXT_OWNER_ID) return false;
  const token = await signJwt({ exp: Math.floor(Date.now() / 1000) + 60, user_id: env.EXT_OWNER_ID,
                                role: "external", channel_id: channel,
                                pubsub_perms: { send: ["broadcast"] } }, env.EXT_SECRET);
  const response = await fetcher("https://api.twitch.tv/helix/extensions/pubsub", {
    method: "POST",
    headers: { "client-id": env.EXT_CLIENT_ID, authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify({ target: ["broadcast"], broadcaster_id: channel, is_global_broadcast: false, message }),
  });
  return response.ok;
}

// What SprigCast sends: the same checks whether it comes as a call or over the link ----------------------------

export const APP_POSTS = ["/v1/snapshot", "/v1/journals", "/v1/commands", "/v1/points", "/v1/setup", "/v1/extras",
                          "/v1/schedule", "/v1/pictures", "/v1/told", "/v1/share"];

/** One of SprigCast's posts as the room's op and body, or {error, status}. */
export function appBody(path, text, channel) {
  if (!APP_POSTS.includes(path)) return { error: "not found", status: 404 };
  if (path === "/v1/snapshot") {
    if (text.length > MAX_SNAPSHOT) return { error: "snapshot too big", status: 413 };
    return { op: "snapshot", body: { channel, text } };
  }
  const most = { "/v1/commands": MAX_COMMANDS, "/v1/points": MAX_POINTS, "/v1/setup": MAX_SNAPSHOT,
                 "/v1/extras": MAX_EXTRAS, "/v1/schedule": MAX_SNAPSHOT, "/v1/pictures": MAX_PICTURES,
                 "/v1/told": MAX_SNAPSHOT, "/v1/share": MAX_SNAPSHOT }[path];
  if (most && text.length > most) return { error: "too big", status: 413 };
  let body = {};
  try {
    body = JSON.parse(text) || {};
  } catch {
    return { error: "not JSON", status: 400 };
  }
  if (path === "/v1/commands") return { op: "commands", body: { commands: body.commands || [] } };
  if (path === "/v1/setup") return { op: "setup", body: { parts: body.parts } };
  if (path === "/v1/extras") return { op: "extras", body: { extras: body } };
  if (path === "/v1/pictures") return { op: "pictures", body: { pictures: body } };
  if (path === "/v1/schedule") return { op: "schedule", body: { schedule: body } };
  if (path === "/v1/told") return { op: "told", body: { told: body.told || {} } };
  if (path === "/v1/share") return { op: "share", body: { channel, share: body } };
  if (path === "/v1/points") {
    return { op: "points", body: { viewers: body.viewers || {}, levels: body.levels || {}, acorn: body.acorn || {},
                                   pond: body.pond || {}, partners: body.partners || {}, quiz: body.quiz || {},
                                   fights: body.fights || {} } };
  }
  return { op: "journals", body: { keepers: body.keepers || {} } };
}

function sendTo(socket, data) {
  try {
    socket.send(JSON.stringify(data));
  } catch {
    // one that just went away
  }
}

// The Durable Objects ---------------------------------------------------------------------------------------------

export class Channel {
  constructor(state, env) {
    this.state = state;
    this.env = env;
    this.data = new ChannelData(state.storage);
    this.lastSent = 0;
    this.nudged = false;  // "waiting" said and nothing taken since (forgotten when the room sleeps: said again then)
    if (typeof WebSocketRequestResponsePair !== "undefined" && state.setWebSocketAutoResponse) {
      state.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));  // keep-alive, no wake
    }
  }

  async fetch(request) {
    const url = new URL(request.url);
    const op = url.pathname.split("/").pop();
    if (op === "link") return this.link(url);  // (the front door checked the key)
    if (op === "room") return this.room(url);  // (the front door checked the pass)
    const body = request.method === "POST" ? await request.json().catch(() => ({})) : {};
    return this.handle(op, body, Date.now());
  }

  async handle(op, body, now) {
    if (body && body.phone && !(await this.data.sharing())) return reply({ error: "this streamer isn't sharing with the app" }, 404);
    if (op === "set-key") {
      for (const socket of this.links()) socket.close(4401, "paired again");  // the old key's link goes
      this.livePush(false);
      await this.data.setKey(body.key, now);
      await this.data.touch(now);
      await this.forgetLater(now);
      return reply({ ok: true });
    }
    if (op === "pairing") return reply(await this.data.pairing());
    if (op === "forget-key") {
      await this.data.forgetKey();
      for (const socket of this.links()) socket.close(4401, "unpaired");
      for (const socket of this.phones()) socket.close(4404, "not sharing");
      await this.unlist(body.channel);
      return reply({ ok: true });
    }
    if (op === "check-key") return reply({ ok: await this.data.keyMatches(body.key || "") });
    if (op === "snapshot") {
      await this.data.setSnapshot(body.text);
      await this.data.touch(now);
      await this.forgetLater(now);
      if (now - this.lastSent >= 1000) {
        this.lastSent = now;
        const shown = await this.data.shown();
        await broadcast(this.env, body.channel, shown).catch(() => false);
        this.toPhones(shown);
      }
      return reply({ ok: true });
    }
    if (op === "setup") {
      await this.data.setSetup(body.parts);
      await this.data.touch(now);
      await this.forgetLater(now);
      return reply({ ok: true });
    }
    if (op === "settings") {
      const hide = await this.data.setHidden(body.hide);
      this.lastSent = now;  // viewers watching now see the change at once
      const shown = await this.data.shown();
      await broadcast(this.env, body.channel, shown).catch(() => false);
      this.toPhones(shown);
      return reply({ hide });
    }
    if (op === "forget-me") {
      await this.data.forgetViewer(body.user);
      for (const socket of this.phones(body.user)) socket.close(4410, "data deleted");
      // SprigCast deletes its own copy: kept apart from the acts, so a busy stream's 300 acts never push it out and
      // it waits for the next stream (it goes only when SprigCast takes it, or with the channel after 30 quiet days)
      const forgets = ((await this.state.storage.get("forgets")) || []).filter((row) => row.user !== body.user);
      forgets.push({ user: body.user, kind: "forget", at: now, from: "phone" });
      await this.state.storage.put("forgets", forgets.slice(-MAX_KEEPERS));
      this.nudge();
      return reply({ ok: true });
    }
    if (op === "journals") {
      await this.data.mergeJournals(body.keepers);
      await this.data.scrubOptouts();
      return reply({ ok: true });
    }
    if (op === "commands") {
      await this.data.setCommands(body.commands);
      return reply({ ok: true });
    }
    if (op === "points") {
      await this.data.mergePoints(body.viewers);
      await this.data.mergeLevels(body.levels);
      await this.data.mergeAcorn(body.acorn);
      await this.data.mergePond(body.pond);
      await this.data.mergePartners(body.partners);
      await this.data.mergeFights(body.fights, now);
      await this.data.mergeQuiz(body.quiz);
      await this.data.scrubOptouts();
      await this.newState(body);
      return reply({ ok: true });
    }
    if (op === "picks") {
      this.nudged = false;
      this.pickedAt = now;  // (in memory only: SprigCast asks every few seconds while it's open without the link)
      return reply({ picks: await this.data.takePicks(), acts: await this.data.takeActs() });
    }
    if (op === "pictures") {
      await this.data.setPictures(body.pictures);
      return reply({ ok: true });
    }
    if (op === "get-pictures") return reply(await this.data.pictures());
    if (op === "drawing") {
      const picture = await this.data.takeDrawing(body.id);
      return picture ? reply({ picture }) : reply({ error: "that drawing is gone" }, 404);
    }
    if (op === "extras") {
      await this.data.setExtras(body.extras);
      return reply({ ok: true });
    }
    if (op === "schedule") {
      await this.data.setSchedule(body.schedule);
      await this.data.touch(now);
      await this.forgetLater(now);
      return reply({ ok: true });
    }
    if (op === "fight") return reply({ fight: await this.data.fight(body.user, now) });
    if (op === "told") {
      if (body.user) return reply({ told: await this.data.told(body.user) });
      await this.data.setTold(body.told, now);
      for (const id of Object.keys(body.told || {})) {
        const told = await this.data.told(id);
        if (told) for (const socket of this.phones(id)) sendTo(socket, { type: "told", ...told });
      }
      return reply({ ok: true });
    }
    if (op === "share") {
      const share = await this.data.setShare(body.share, body.channel);
      if (!share.on) {
        for (const socket of this.phones()) socket.close(4404, "not sharing");
        await this.data.dropPhoneViewers();
      }
      await (share.on ? this.list(body.channel, share) : this.unlist(body.channel));
      return reply({ ok: true });
    }
    if ((op === "act" || op === "pick") && body.phone && !(await this.data.takesViewer(body.user))) {
      return reply({ error: "this streamer's SprigCast needs an update before YouTube and Kick viewers can play" }, 409);
    }
    if ((op === "act" || op === "pick") && body.user) await this.data.optBackIn(body.user);  // from the app or the extension
    if (op === "act") {
      const why = await this.data.act(body.user, body.act, now, body.phone ? { name: body.name } : null);
      if (!why) this.nudge();
      return why ? reply({ error: why }, 409) : reply({ ok: true });
    }
    if (op === "state") {
      // "away": this channel's SprigCast isn't reaching the helper now (closed, or it lost its pairing), so the page
      // says so before a viewer pays for something nobody would play. True only when sure: no link is open, and it
      // hasn't asked for picks in a minute (or, when this room just woke, sent nothing for ten). A phone viewer's
      // state says it too.
      const out = body.phone ? await this.phoneState(body.user) : await this.data.state(body.user || "");
      const quiet = this.pickedAt !== undefined ? now - this.pickedAt > AWAY_AFTER_MS
        : now - ((await this.state.storage.get("seen")) || 0) > 10 * AWAY_AFTER_MS;
      if (out && typeof out === "object" && !this.links().length && quiet) out.away = true;
      return reply(out);
    }
    if (op === "pick") {
      const why = await this.data.pick(body.user, body.num, body.glimmer, body.starter === true,
                                       body.phone ? { name: body.name } : null);
      if (!why) this.nudge();
      return why ? reply({ error: why }, 409) : reply({ ok: true });
    }
    return reply({ error: "not found" }, 404);
  }

  // SprigCast's link: one sleeping socket (hibernation), so a live stream isn't a call every few seconds -----------

  // Only the front door comes here, once it checked SprigCast's key (no socket is ever taken without it)
  async link(url) {
    for (const old of this.links()) old.close(4409, "replaced");  // SprigCast came back (a restart, a new network)
    const [client, server] = Object.values(new WebSocketPair());
    this.state.acceptWebSocket(server, ["pc"]);
    server.serializeAttachment({ channel: url.searchParams.get("channel") || "", ok: true });
    sendTo(server, { type: "hello" });
    this.livePush(true);
    const now = Date.now();
    await this.data.touch(now);
    await this.forgetLater(now);
    this.nudged = false;
    const picks = (await this.state.storage.get("picks")) || [];
    const acts = (await this.state.storage.get("acts")) || [];
    const forgets = (await this.state.storage.get("forgets")) || [];
    if (picks.length || acts.length || forgets.length) this.nudge();  // a Delete My Data from between streams too
    return new Response(null, { status: 101, webSocket: client });
  }

  links() {
    if (!this.state.getWebSockets) return [];  // (tests without sockets)
    return this.state.getWebSockets("pc").filter((s) => (s.deserializeAttachment() || {}).ok);
  }

  /** Picks or acts wait: SprigCast hears it once (until it takes them), and takes them with GET /v1/picks. */
  nudge() {
    if (this.nudged) return;
    const links = this.links();
    if (!links.length) return;
    this.nudged = true;
    for (const socket of links) sendTo(socket, { type: "waiting" });
  }

  async webSocketMessage(socket, text) {
    if (typeof text !== "string" || text.length > MAX_LINK_MESSAGE) {
      socket.close(1009, "too big");
      return;
    }
    const me = socket.deserializeAttachment() || {};
    if (me.phone) {
      await this.phoneMessage(socket, me, text);
      return;
    }
    let message;
    try {
      message = JSON.parse(text);
    } catch {
      return;
    }
    if (!message || typeof message !== "object") return;
    if (!me.ok) {
      socket.close(4401, "not paired");
      return;
    }
    const items = message.type === "posts" && Array.isArray(message.items) ? message.items.slice(0, MAX_LINK_ITEMS)
      : message.type === "post" ? [message] : [];
    for (const item of items) {
      if (!item || typeof item !== "object") continue;
      const path = String(item.path || "");
      const body = typeof item.body === "string" ? item.body : JSON.stringify(item.body ?? {});
      const asked = appBody(path, body, me.channel);
      if (asked.error) {
        sendTo(socket, { type: "error", path, error: asked.error, status: asked.status });
        continue;
      }
      const answer = await this.handle(asked.op, asked.body, Date.now());
      if (!answer.ok) sendTo(socket, { type: "error", path, status: answer.status });
    }
  }

  async webSocketClose(socket) {
    const me = socket.deserializeAttachment() || {};
    if (me.ok && !this.links().some((s) => s !== socket)) this.livePush(false);  // SprigCast went off air
    try {
      socket.close(1000, "bye");
    } catch {
      // already closed
    }
  }

  async webSocketError(socket) {
    await this.webSocketClose(socket);
  }

  // The companion app's room: phones while On Stream is open (hibernating, so a quiet room costs nothing) ----------

  // Only the front door comes here, once it checked the viewer's pass
  async room(url) {
    const viewer = url.searchParams.get("viewer") || "";
    if (!VIEWER_KEY.test(viewer)) return reply({ error: "not a viewer" }, 401);
    if (!(await this.data.sharing())) return reply({ error: "this streamer isn't sharing with the app" }, 404);
    if (this.phones().length >= MAX_PHONES) return reply({ error: "the room is full: try again soon" }, 429);
    const mine = this.phones(viewer);
    for (const old of mine.slice(0, Math.max(0, mine.length - PHONES_A_VIEWER + 1))) old.close(4409, "opened on another phone");
    const [client, server] = Object.values(new WebSocketPair());
    this.state.acceptWebSocket(server, ["phone", `v:${viewer}`]);
    server.serializeAttachment({ phone: true, viewer, name: (url.searchParams.get("name") || "").slice(0, 40),
                                 sec: 0, n: 0 });
    sendTo(server, { type: "hello", viewer });
    sendTo(server, { type: "state", ...(await this.phoneState(viewer)) });
    return new Response(null, { status: 101, webSocket: client });
  }

  /** What a phone gets: the viewer's state, whether the streamer is live now (SprigCast's link is open only while
   * it's live) and whose stream it is. */
  async phoneState(viewer, live = this.links().length > 0) {
    const share = (await this.state.storage.get("share")) || {};
    return { ...(await this.data.state(viewer)), live, streamer: { name: share.name || "", places: share.places || {} } };
  }

  livePush(live) {
    for (const socket of this.phones()) sendTo(socket, { type: "live", live });
  }

  /** The phones in the room: all of them, or one viewer's. */
  phones(viewer = "") {
    if (!this.state.getWebSockets) return [];
    return this.state.getWebSockets(viewer ? `v:${viewer}` : "phone");
  }

  toPhones(shown) {
    const phones = this.phones();
    if (!phones.length) return;
    let snapshot = {};
    try {
      snapshot = JSON.parse(shown);
    } catch { /* an empty one */ }
    const text = JSON.stringify({ type: "snapshot", snapshot });
    for (const socket of phones) {
      try {
        socket.send(text);
      } catch { /* one that just went away */ }
    }
  }

  /** SprigCast sent points, partners, bags...: each viewer in the room who's in it gets their state again. */
  async newState(body) {
    if (!this.phones().length) return;
    const ids = new Set();
    for (const key of ["viewers", "levels", "acorn", "pond", "partners", "quiz", "fights"]) {
      for (const id of Object.keys((body && body[key]) || {})) ids.add(id);
    }
    for (const id of ids) {
      const phones = this.phones(id);
      if (!phones.length) continue;
      const state = { type: "state", ...(await this.phoneState(id)) };
      for (const socket of phones) sendTo(socket, state);
    }
  }

  async phoneMessage(socket, me, text) {
    if (text.length > MAX_ROOM_MESSAGE) {
      socket.close(1009, "too big");
      return;
    }
    const second = Math.floor(Date.now() / 1000);
    const n = me.sec === second ? me.n + 1 : 1;
    socket.serializeAttachment({ ...me, sec: second, n });
    let message;
    try {
      message = JSON.parse(text);
    } catch {
      return;
    }
    if (!message || typeof message !== "object") return;
    const id = String(message.id || "");
    if (n > ROOM_MESSAGES) {
      sendTo(socket, { type: "done", id, error: "one moment: that was a lot of taps" });
      return;
    }
    if (message.type === "state") {
      sendTo(socket, { type: "state", ...(await this.phoneState(me.viewer)) });
      return;
    }
    if (message.type !== "act" && message.type !== "pick") return;
    if (!/^[A-Za-z0-9_-]{8,32}$/.test(id)) {
      sendTo(socket, { type: "done", id, error: "that tap had no id" });
      return;
    }
    if (await this.data.tapPlayed(me.viewer, id)) {  // sent again after a dropped connection: it played already
      sendTo(socket, { type: "done", id, ok: true });
      return;
    }
    const body = { user: me.viewer, name: me.name, phone: true };
    if (message.type === "act") {
      const act = message.act && typeof message.act === "object" ? { ...message.act } : {};
      delete act.bits;
      if (act.receipt) {
        sendTo(socket, { type: "done", id, error: "Bits are only in the Twitch extension" });
        return;
      }
      if (typeof act.picture === "string" && act.picture.length > MAX_DRAWING) act.picture = "";
      body.act = act;
    } else {
      Object.assign(body, { num: Number(message.num), glimmer: Boolean(message.glimmer), starter: message.starter === true });
    }
    const answer = await this.handle(message.type, body, Date.now());
    const said = await answer.json().catch(() => ({}));
    if (!said.error) await this.data.keepTap(me.viewer, id);  // only a tap that went in uses its id
    sendTo(socket, said.error ? { type: "done", id, error: said.error } : { type: "done", id, ok: true });
  }

  // The list of streamers who share (one Directory for everyone, so a phone can find them by name)
  async list(channel, share) {
    if (!this.env.DIRECTORY || !/^\d{1,20}$/.test(String(channel || ""))) return;
    await this.env.DIRECTORY.get(this.env.DIRECTORY.idFromName("all")).fetch("https://do/put", {
      method: "POST", body: JSON.stringify({ channel, name: share.name, places: share.places }) });
  }

  async unlist(channel) {
    if (!this.env.DIRECTORY || !/^\d{1,20}$/.test(String(channel || ""))) return;
    await this.env.DIRECTORY.get(this.env.DIRECTORY.idFromName("all")).fetch("https://do/drop", {
      method: "POST", body: JSON.stringify({ channel }) });
  }

  // The 30 day forget moves on, but a sooner alarm (a drawing due to go) stays
  async forgetLater(now) {
    const alarm = await this.state.storage.getAlarm();
    const forget = now + FORGET_AFTER_MS;
    await this.state.storage.setAlarm(alarm && alarm > now && alarm < forget ? alarm : forget);
  }

  async alarm() {
    const now = Date.now();
    const seen = (await this.state.storage.get("seen")) || 0;
    if (now - seen >= FORGET_AFTER_MS) {
      const share = (await this.state.storage.get("share")) || {};
      if (share.channel) await this.unlist(share.channel);
      return this.state.storage.deleteAll();
    }
    const next = await this.data.sweepDrawings(now);  // a drawing nobody took goes after DRAWING_KEEP_MS
    const forget = seen + FORGET_AFTER_MS;
    await this.state.storage.setAlarm(next ? Math.min(next, forget) : forget);
  }
}

export class Pairing {
  constructor(state) {
    this.state = state;
  }

  async fetch(request) {
    const url = new URL(request.url);
    const body = await request.json().catch(() => ({}));
    const now = Date.now();
    if (url.pathname.endsWith("/start")) {
      const made = code();
      await this.state.storage.put(`code:${made}`, { channel: body.channel, until: now + CODE_TTL_MS });
      return reply({ code: made });
    }
    const wanted = String(body.code || "").toUpperCase().replace(/[^0-9A-Z]/g, "");
    const row = await this.state.storage.get(`code:${wanted}`);
    if (!row) return reply({ error: "no such code" }, 404);
    await this.state.storage.delete(`code:${wanted}`);
    if (row.until < now) return reply({ error: "that code ran out: get a new one" }, 410);
    return reply({ channel: row.channel });
  }
}

// Streamers who share with the companion app, so a phone can find one by name: one for everyone (SQLite) ----------

export class Directory {
  constructor(state) {
    this.sql = state.storage.sql;
    this.sql.exec("CREATE TABLE IF NOT EXISTS shared (channel TEXT PRIMARY KEY, name TEXT, places TEXT, words TEXT)");
  }

  async fetch(request) {
    const url = new URL(request.url);
    const body = request.method === "POST" ? await request.json().catch(() => ({})) : {};
    if (url.pathname === "/put") {
      const places = body.places || {};
      const words = [body.name, places.twitch, places.youtube, places.kick].filter(Boolean).join(" ").toLowerCase();
      this.sql.exec("INSERT OR REPLACE INTO shared (channel, name, places, words) VALUES (?, ?, ?, ?)",
                    String(body.channel), String(body.name || ""), JSON.stringify(places), words);
      return reply({ ok: true });
    }
    if (url.pathname === "/drop") {
      this.sql.exec("DELETE FROM shared WHERE channel = ?", String(body.channel));
      return reply({ ok: true });
    }
    const name = (url.searchParams.get("name") || "").toLowerCase().replace(/[%_\\]/g, "").trim().slice(0, 40);
    if (name.length < 3) return reply({ streamers: [] });
    const rows = this.sql.exec("SELECT channel, name, places FROM shared WHERE words LIKE ? LIMIT 10", `%${name}%`).toArray();
    return reply({ streamers: rows.map((row) => ({ channel: row.channel, name: row.name, places: JSON.parse(row.places || "{}") })) });
  }
}

// The front door --------------------------------------------------------------------------------------------------

function channelStub(env, channel) {
  return env.CHANNELS.get(env.CHANNELS.idFromName(String(channel)));
}

async function ask(stub, op, body) {
  return stub.fetch(`https://do/${op}`, { method: "POST", body: JSON.stringify(body || {}) });
}

// A viewer: the extension's (its JWT names the channel) or the companion app's (a viewer pass, ?channel=). null
// when neither checks out.
async function fromViewer(request, env, needChannel = true) {
  const token = bearer(request);
  if (token.startsWith("sbv1.")) {
    const pass = await readViewerPass(env.VIEWER_PASS_SECRET, token);
    const channel = new URL(request.url).searchParams.get("channel") || "";
    if (!pass || (needChannel && !/^\d{1,20}$/.test(channel))) return null;
    const user = pass.sub.startsWith("twitch:") ? pass.sub.slice(7) : pass.sub;  // the extension's key for Twitch
    return { phone: true, user, name: pass.n, channel };
  }
  const claims = await verifyJwt(token, env.EXT_SECRET);
  return claims ? { phone: false, user: claims.user_id || "", name: "", channel: claims.channel_id } : null;
}

async function roomSlot(env, request, what) {
  if (!env.ROOM_LIMITER) return true;
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  return (await env.ROOM_LIMITER.limit({ key: `${what}:${ip}` })).success;
}

async function fromSprigCast(request, env) {
  const [channel, key] = bearer(request).split(".");
  if (!/^\d{1,20}$/.test(channel || "") || !key) return null;
  const stub = channelStub(env, channel);
  const { ok } = await (await ask(stub, "check-key", { key })).json();
  return ok ? { channel, stub } : null;
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    const path = new URL(request.url).pathname;
    if (path === "/v1/health") return reply({ ok: true });

    if (path === "/v1/pair/start" && request.method === "POST") {
      const claims = await verifyJwt(bearer(request), env.EXT_SECRET);
      if (!claims || claims.role !== "broadcaster") return reply({ error: "only the broadcaster can pair" }, 403);
      return env.PAIRING.get(env.PAIRING.idFromName("all")).fetch("https://do/start", {
        method: "POST", body: JSON.stringify({ channel: claims.channel_id }) });
    }
    if (path === "/v1/pair/status" && request.method === "GET") {
      const claims = await verifyJwt(bearer(request), env.EXT_SECRET);
      if (!claims || claims.role !== "broadcaster") return reply({ error: "only the broadcaster can see this" }, 403);
      return ask(channelStub(env, claims.channel_id), "pairing");
    }
    if (path === "/v1/settings" && request.method === "POST") {
      const claims = await verifyJwt(bearer(request), env.EXT_SECRET);
      if (!claims || claims.role !== "broadcaster") return reply({ error: "only the broadcaster can change this" }, 403);
      const text = await request.text();
      if (text.length > MAX_SNAPSHOT) return reply({ error: "too big" }, 413);
      let body = null;
      try {
        body = JSON.parse(text);
      } catch { /* said below */ }
      if (!body || !Array.isArray(body.hide)) return reply({ error: "not a list" }, 400);
      return ask(channelStub(env, claims.channel_id), "settings", { channel: claims.channel_id, hide: body.hide });
    }
    if (path === "/v1/unpair" && request.method === "POST") {
      const who = await fromSprigCast(request, env);
      if (!who) return reply({ error: "not paired" }, 401);
      return ask(who.stub, "forget-key", { channel: who.channel });
    }
    if (path === "/v1/pair/finish" && request.method === "POST") {
      const body = await request.json().catch(() => ({}));
      const answer = await env.PAIRING.get(env.PAIRING.idFromName("all")).fetch("https://do/finish", {
        method: "POST", body: JSON.stringify({ code: body.code }) });
      if (!answer.ok) return answer;
      const { channel } = await answer.json();
      const key = b64urlBytes(crypto.getRandomValues(new Uint8Array(24)));
      await ask(channelStub(env, channel), "set-key", { key });
      return reply({ channel, key });
    }

    if (path === "/v1/link") {  // SprigCast's link (WebSocket), with its key in the Authorization header
      if (request.headers.get("upgrade")?.toLowerCase() !== "websocket") return reply({ error: "websocket only" }, 426);
      const who = await fromSprigCast(request, env);  // before anything is opened: no socket without the key
      if (!who) return reply({ error: "pair SprigCast with the extension again" }, 401);
      return who.stub.fetch(`https://do/link?channel=${who.channel}`, { headers: request.headers });
    }
    if (path === "/v1/room") {  // a phone's room (WebSocket), with its viewer pass in the Authorization header
      if (request.headers.get("upgrade")?.toLowerCase() !== "websocket") return reply({ error: "websocket only" }, 426);
      const who = await fromViewer(request, env);  // before anything is opened: no socket without a pass
      if (!who || !who.phone) return reply({ error: "sign in again" }, 401);
      if (!(await roomSlot(env, request, "room"))) return reply({ error: "slow down" }, 429);
      const at = new URLSearchParams({ viewer: who.user, name: who.name });
      return channelStub(env, who.channel).fetch(`https://do/room?${at}`, { headers: request.headers });
    }
    if (path === "/v1/me" && request.method === "DELETE") {  // Delete My Data, from the phone app
      const who = await fromViewer(request, env);
      if (!who || !who.phone) return reply({ error: "sign in again" }, 401);
      return ask(channelStub(env, who.channel), "forget-me", { user: who.user });
    }
    if (path === "/v1/find" && request.method === "GET") {  // a phone looks for a streamer who shares
      const who = await fromViewer(request, env, false);
      if (!who || !who.phone) return reply({ error: "sign in again" }, 401);
      if (!(await roomSlot(env, request, "find"))) return reply({ error: "slow down" }, 429);
      if (!env.DIRECTORY) return reply({ streamers: [] });
      const name = new URL(request.url).searchParams.get("name") || "";
      return env.DIRECTORY.get(env.DIRECTORY.idFromName("all")).fetch(`https://do/find?${new URLSearchParams({ name })}`);
    }
    const fromApp = ["/v1/snapshot", "/v1/journals", "/v1/picks", "/v1/commands", "/v1/points", "/v1/setup",
                     "/v1/extras", "/v1/schedule", "/v1/pictures", "/v1/share"];
    if (path === "/v1/pictures" && request.method === "GET") {  // a viewer's extension (or phone)
      const who = await fromViewer(request, env);
      if (!who) return reply({ error: "not signed by Twitch" }, 401);
      return ask(channelStub(env, who.channel), "get-pictures", { phone: who.phone });
    }
    if (path === "/v1/drawing" && request.method === "GET") {  // SprigCast takes a viewer's drawing (Doodle Patch)
      const who = await fromSprigCast(request, env);
      if (!who) return reply({ error: "pair SprigCast with the extension again" }, 401);
      return ask(who.stub, "drawing", { id: new URL(request.url).searchParams.get("id") || "" });
    }
    if (fromApp.includes(path)) {
      const who = await fromSprigCast(request, env);
      if (!who) return reply({ error: "pair SprigCast with the extension again" }, 401);
      if (path === "/v1/picks") return ask(who.stub, "picks");
      const asked = appBody(path, await request.text(), who.channel);
      return asked.error ? reply({ error: asked.error }, asked.status) : ask(who.stub, asked.op, asked.body);
    }

    if (path === "/v1/told" && request.method === "POST") {
      const who = await fromSprigCast(request, env);
      if (!who) return reply({ error: "pair SprigCast with the extension again" }, 401);
      const asked = appBody(path, await request.text(), who.channel);
      return asked.error ? reply({ error: asked.error }, asked.status) : ask(who.stub, asked.op, asked.body);
    }
    if (path === "/v1/act" || path === "/v1/told" || path === "/v1/fight") {
      const who = await fromViewer(request, env);
      if (!who) return reply({ error: "not signed by Twitch" }, 401);
      if (!who.user) return reply({ error: "share your Twitch ID first" }, 403);
      const stub = channelStub(env, who.channel);
      const asWho = { user: who.user, ...(who.phone ? { phone: true, name: who.name } : {}) };
      if (path === "/v1/told") return ask(stub, "told", asWho);
      if (path === "/v1/fight") return ask(stub, "fight", asWho);
      const text = await request.text();
      // never read past MAX_ACT_READ (the extension never sends that); a drawing too big for MAX_DRAWING goes
      // on to act(), so Bits already used for it end as a saved turn and are never lost here
      if (text.length > MAX_ACT_READ) return reply({ error: "too big" }, 413);
      let act = {};
      try {
        act = JSON.parse(text) || {};
      } catch {
        return reply({ error: "not JSON" }, 400);
      }
      if (text.length > 4096 && act.kind !== "drawing") return reply({ error: "too big" }, 413);  // only a drawing is big
      if (text.length > MAX_DRAWING + 4096 && !act.receipt) return reply({ error: "too big" }, 413);
      if (typeof act.picture === "string" && act.picture.length > MAX_DRAWING) act.picture = "";  // act() says why
      const receipt = act.receipt;
      delete act.receipt;
      delete act.bits;  // only a checked receipt says Bits were used
      if (receipt && who.phone) return reply({ error: "Bits are only in the Twitch extension" }, 403);
      if (receipt) {
        act.bits = await bitsOf(receipt, who.user, env.EXT_SECRET);
        if (!act.bits) return reply({ error: "that purchase couldn't be checked" }, 403);
      }
      return ask(stub, "act", { ...asWho, act });
    }
    if (path === "/v1/state" || path === "/v1/pick") {
      const who = await fromViewer(request, env);
      if (!who) return reply({ error: "not signed by Twitch" }, 401);
      const stub = channelStub(env, who.channel);
      const asWho = { user: who.user, ...(who.phone ? { phone: true, name: who.name } : {}) };
      if (path === "/v1/state") return ask(stub, "state", asWho);
      if (!who.user) return reply({ error: "share your Twitch id to pick a walker" }, 403);
      const body = await request.json().catch(() => ({}));
      return ask(stub, "pick", { ...asWho, num: Number(body.num), glimmer: Boolean(body.glimmer),
                                 starter: body.starter === true });
    }
    return reply({ error: "not found" }, 404);
  },
};
