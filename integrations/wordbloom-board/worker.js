// SprigCast Word Bloom global board: https://wordbloom.slothbloom.com
//
// One board across every streamer's channel that never resets: each viewer's single best round (not summed).
//
//   POST /wordbloom/round  {channel: "twitch:<login>", level, letters, players: [{key: "twitch:<id>", name, words: [...]}]}
//        -> {ok: true, counted: n}   (each word checked, score worked out again: board.js)
//   GET  /wordbloom/top?n=50   -> [{name, place, score, at}]   (kept 60 s at the edge)
//   GET  /wordbloom/daily?day=YYYY-MM-DD&n=50 -> {day, top: [{name, place, score, at}]}  (the day's Daily Bloom,
//        today in UTC when no day is given, up to 30 days back; kept 60 s at the edge)
//   POST /wordbloom/hide   {key, hidden?: true|false}   (a viewer's "!bloom hide"; false shows them again)
//   GET  /v1/health        -> {ok: true}
//
// Light on purpose (free plan): the word list is loaded once per Worker start, a round is one D1 batch, the top
// list is one indexed read a minute per data center. It keeps only a viewer's platform id, shown name, best score
// and when; no chat, no IPs (the IP is read only for the rate limit).
//
// Anyone can call it (SprigCast is open source, so it can't hold a secret); the checks are what keeps it fair:
// real words from the round's letters, the game's own scoring, 3 players or more, one round per channel per 20 s.

import WORDS_GZ from "../../src/sprigcast/store/assets/word_bloom/words.txt.gz";
import { ROUND_GAP_MS, checkRound, dailyOk, dailyRoots, dayAskable, dayOf, wordSet } from "./board.js";

const TOP_SECONDS = 60;
const TOP_MOST = 100;
const MAX_BODY = 64 * 1024;
const KEY = /^(twitch|youtube|kick):[A-Za-z0-9_-]{1,64}$/;
const CORS = { "access-control-allow-origin": "*" };

// The list is read once per Worker start; the Daily Bloom's roots only when a daily round first needs them, so a
// cold start's request stays inside the free plan's 10 ms of CPU (Spruce's review of PR 2337).
let textPromise = null;
let wordsPromise = null;
let rootsPromise = null;
function listText() {
  textPromise ??= new Response(new Blob([WORDS_GZ]).stream().pipeThrough(new DecompressionStream("gzip"))).text();
  return textPromise;
}
function words() {
  wordsPromise ??= listText().then(wordSet);
  return wordsPromise;
}
function roots() {
  rootsPromise ??= listText().then(dailyRoots);
  return rootsPromise;
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;

function json(body, status = 200, more = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", ...CORS, ...more },
  });
}

async function readJson(request) {
  // Refuse a big body before reading it, so nobody can make the Worker read megabytes.
  const length = Number(request.headers.get("content-length") || 0);
  if (length > MAX_BODY) return null;
  const text = await request.text();
  if (text.length > MAX_BODY) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

async function round(request, env) {
  const body = await readJson(request);
  if (!body) return json({ error: "send JSON (at most 64 KB)" }, 400);
  const day = body.daily == null ? "" : String(body.daily);
  if (day && !(DAY.test(day) && (await dailyOk(day, String(body.letters ?? "").toLowerCase(), await roots())))) {
    return json({ ok: false, error: "those aren't that day's Daily Bloom letters" }, 200);
  }
  const result = checkRound(body, await words(), { daily: Boolean(day) });
  if (result.error) return json({ ok: false, error: result.error }, result.soft ? 200 : 400);

  const now = Date.now();
  // One round per channel per 20 seconds: only takes the slot if the last round is old enough.
  const slot = await env.DB.prepare(
    "INSERT INTO channels (channel, last) VALUES (?1, ?2) ON CONFLICT(channel) DO UPDATE SET last = ?2 WHERE last <= ?3",
  )
    .bind(result.channel, now, now - ROUND_GAP_MS)
    .run();
  if (!slot.meta.changes) return json({ ok: false, error: "one round per channel every 20 seconds" }, 429);

  // Keep each viewer's best: a better round replaces score, name and when; a lower one changes nothing.
  const upsert = env.DB.prepare(
    `INSERT INTO best (key, name, place, score, at) VALUES (?1, ?2, ?3, ?4, ?5)
     ON CONFLICT(key) DO UPDATE SET name = excluded.name, score = excluded.score, at = excluded.at
     WHERE excluded.score > best.score`,
  );
  const writes = result.players.map((p) => upsert.bind(p.key, p.name, p.place, p.score, now));
  if (day) {  // the day's board: each viewer's best Daily Bloom round that day
    const daily = env.DB.prepare(
      `INSERT INTO daily (day, key, name, place, score, at) VALUES (?1, ?2, ?3, ?4, ?5, ?6)
       ON CONFLICT(day, key) DO UPDATE SET name = excluded.name, score = excluded.score, at = excluded.at
       WHERE excluded.score > daily.score`,
    );
    writes.push(...result.players.map((p) => daily.bind(day, p.key, p.name, p.place, p.score, now)));
  }
  await env.DB.batch(writes);
  return json({ ok: true, counted: result.players.length });
}

// One copy of the top 100 for every n, so asking with different n can't make the Worker read D1 more often.
async function top(url, env, ctx) {
  const n = Math.min(TOP_MOST, Math.max(1, Number.parseInt(url.searchParams.get("n") || "50", 10) || 50));
  const cache = caches.default;
  const key = new Request(`${url.origin}/wordbloom/top`);
  let rows = null;
  const hit = await cache.match(key);
  if (hit) rows = await hit.json();
  else {
    ({ results: rows } = await env.DB.prepare(
      "SELECT name, place, score, at FROM best WHERE hidden = 0 ORDER BY score DESC, at ASC LIMIT ?1",
    )
      .bind(TOP_MOST)
      .all());
    ctx.waitUntil(cache.put(key, json(rows, 200, { "cache-control": `public, max-age=${TOP_SECONDS}` })));
  }
  return json(rows.slice(0, n), 200, { "cache-control": `public, max-age=${TOP_SECONDS}` });
}

// The day's Daily Bloom board: one cached copy of its top 100 per day, like top().
async function daily(url, env, ctx) {
  const asked = url.searchParams.get("day") || dayOf(Date.now());
  if (!dayAskable(asked)) return json({ error: "day must be today or one of the last 30 days, like 2026-12-24" }, 404);
  const n = Math.min(TOP_MOST, Math.max(1, Number.parseInt(url.searchParams.get("n") || "50", 10) || 50));
  const cache = caches.default;
  const key = new Request(`${url.origin}/wordbloom/daily/${asked}`);
  let rows = null;
  const hit = await cache.match(key);
  if (hit) rows = await hit.json();
  else {
    ({ results: rows } = await env.DB.prepare(
      `SELECT d.name, d.place, d.score, d.at FROM daily d LEFT JOIN best b ON b.key = d.key
       WHERE d.day = ?1 AND COALESCE(b.hidden, 0) = 0 ORDER BY d.score DESC, d.at ASC LIMIT ?2`,
    )
      .bind(asked, TOP_MOST)
      .all());
    ctx.waitUntil(cache.put(key, json(rows, 200, { "cache-control": `public, max-age=${TOP_SECONDS}` })));
  }
  return json({ day: asked, top: rows.slice(0, n) }, 200, { "cache-control": `public, max-age=${TOP_SECONDS}` });
}

async function hide(request, env) {
  const body = await readJson(request);
  const key = String(body?.key ?? "");
  if (!KEY.test(key)) return json({ error: "key must look like twitch:<id>" }, 400);
  const hidden = body.hidden === false ? 0 : 1;
  // A viewer who isn't on the board yet is remembered as hidden, so their later rounds stay off it too.
  await env.DB.prepare(
    `INSERT INTO best (key, name, place, score, at, hidden) VALUES (?1, '', ?2, 0, 0, ?3)
     ON CONFLICT(key) DO UPDATE SET hidden = ?3`,
  )
    .bind(key, key.split(":")[0], hidden)
    .run();
  return json({ ok: true, hidden: Boolean(hidden) });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method === "OPTIONS") {
      return new Response(null, { headers: { ...CORS, "access-control-allow-methods": "GET, POST", "access-control-allow-headers": "content-type" } });
    }
    if (url.pathname === "/v1/health") return json({ ok: true });
    if (request.method === "GET" && url.pathname === "/wordbloom/top") return top(url, env, ctx);
    if (request.method === "GET" && url.pathname === "/wordbloom/daily") return daily(url, env, ctx);
    if (request.method !== "POST" || (url.pathname !== "/wordbloom/round" && url.pathname !== "/wordbloom/hide")) {
      return json({ error: "not found" }, 404);
    }
    const ip = request.headers.get("cf-connecting-ip") || "unknown";
    if (env.LIMITER && !(await env.LIMITER.limit({ key: ip })).success) return json({ error: "too many calls; try again in a minute" }, 429);
    return url.pathname === "/wordbloom/round" ? round(request, env) : hide(request, env);
  },
};
