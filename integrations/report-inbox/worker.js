// SprigCast report inbox: a Cloudflare Worker that takes the crash and problem reports SprigCast sends
// (Help → Report a problem, and the card after a crash) and keeps them in an R2 bucket for 30 days.
//
//   POST /v1/report   body: the report .zip (application/zip, at most 8 MB)
//                     headers: X-SprigCast-Version, X-SprigCast-Kind (crash | problem | stream), X-SprigCast-Cause
//                     ("stream": the summary a tester chose to send after each stream, app/share_reports.py)
//                     reply 201 {"id": "SC-7F3K"}: the number the tester can quote
//                     X-SprigCast-Install: a random id made on that PC ("import": what an import couldn't carry
//                     over, sent when "Share logs automatically" is on; the install id lets a tester ask for
//                     their uploads to be deleted)
//   GET  /v1/health   {"ok": true}
//   GET  /v1/reports?since=YYYY-MM-DD   [{id, date, version, kind, cause, install, size, opened}], newest first
//   GET  /v1/reports/SC-XXXXXX          the zip; the first download stamps "opened" (UTC time) on the report,
//                                       so the team can tell new reports from ones already pulled
//   DELETE /v1/reports/SC-XXXXXX        removes the report (inbox clean-up, 3 days after it was opened)
//                     All three need "Authorization: Bearer <READ_TOKEN>" (a Worker secret); without it they
//                     answer 404, as if they weren't there. For the team (and Claude threads) to pull reports.
//
//
// My Reports (V1): Send Feedback and crash reports also start a small conversation, kept apart from the zip.
//   The app sends X-SprigCast-Key (a private random key made on that PC, never shown) and X-SprigCast-Note (what the
//   streamer wrote, base64 UTF-8). Only a hash of the key is kept: only that PC can read its conversations.
//   GET  /v1/mine                  (X-SprigCast-Key) [{id, title, kind, status, date, unread}], newest first
//   GET  /v1/mine/SC-XXXXXX        (X-SprigCast-Key) {id, title, kind, status, date, attachments, messages}; marks it read
//   POST /v1/mine/SC-XXXXXX        (X-SprigCast-Key) {"text"}: the streamer writes back (opens it again if solved)
//   GET  /v1/threads?waiting=1     (read token) every conversation [{id, title, kind, status, date, waiting, solved,
//                                  unread, messages}]; waiting=1: only ones the streamer wrote in last
//   GET  /v1/threads/SC-XXXXXX     (read token) one conversation
//   POST /v1/threads/SC-XXXXXX     (read token) {"text", "status": sent|in_review|answered|fixed, "fixed_in"}: the
//                                  team answers; answered or fixed stamps "solved" (UTC) for the clean-up
//   Statuses: sent, in_review, answered, fixed. A conversation lives at threads/SC-XXXXXX.json and is deleted with
//   its report (DELETE /v1/reports/...). The bucket's 30-day rule should cover only the dated zips (README).
//
// The zip is scrubbed on the tester's PC before it is sent (no keys, passwords, names or IPs inside), and
// this Worker stores nothing else: not the IP address, not cookies. It only reads the IP to rate-limit.
// Optional: a Discord webhook (secret DISCORD_WEBHOOK) gets one line per new report.

export const MAX_BYTES = 8 * 1024 * 1024;
const KINDS = ["crash", "problem", "stream", "import", "bug", "idea", "question"];  // the last three: Send Feedback (V1)
const LIST_DAYS = 31; // reports live 30 days
const THREAD_KINDS = ["bug", "idea", "question", "crash", "problem"];  // reports with a conversation (My Reports)
export const STATUSES = ["sent", "in_review", "answered", "fixed"];
const NOTE_MAX = 4000;
const TEXT_MAX = 4000;
const MOST_MESSAGES = 60;
const ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"; // no 0/O or 1/I: easy to read out loud

export function reportId(random = crypto.getRandomValues(new Uint8Array(6))) {
  let id = "";
  for (const byte of random) id += ALPHABET[byte % ALPHABET.length];
  return `SC-${id}`;
}

function reply(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}

function clean(value, max) {
  return (value || "").replace(/[^\x20-\x7E]/g, "").slice(0, max);
}

function words(value, max) {  // any language, no control characters
  return String(value || "").replace(/[\u0000-\u0008\u000B-\u001F\u007F]/g, "").trim().slice(0, max);
}

function now() {
  return new Date().toISOString().slice(0, 19) + "Z";
}

export async function keyHash(key) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`sprigcast-my-reports:${key}`));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function givenKey(request) {
  const key = clean(request.headers.get("x-sprigcast-key"), 128);
  return /^[0-9a-f]{32,128}$/i.test(key) ? key.toLowerCase() : "";
}

function fromBase64(text) {
  try {
    const bytes = Uint8Array.from(atob(text || ""), (c) => c.charCodeAt(0));
    return new TextDecoder().decode(bytes);
  } catch {
    return "";
  }
}

const threadKey = (id) => `threads/${id}.json`;

async function readThread(id, env) {
  if (!/^SC-[2-9A-HJ-NP-Z]{6}$/.test(id)) return null;
  const object = await env.REPORTS.get(threadKey(id));
  if (!object) return null;
  try {
    return JSON.parse(await object.text());
  } catch {
    return null;
  }
}

async function writeThread(thread, env) {
  thread.messages = thread.messages.slice(-MOST_MESSAGES);
  await env.REPORTS.put(threadKey(thread.id), JSON.stringify(thread), {
    httpMetadata: { contentType: "application/json" },
    customMetadata: { owner: thread.owner, status: thread.status, title: thread.title.slice(0, 160), kind: thread.kind,
                      date: thread.date, unread: thread.unread ? "1" : "", waiting: thread.waiting ? "1" : "",
                      solved: thread.solved || "" },
  });
}

function forStreamer(thread) {
  return { id: thread.id, title: thread.title, kind: thread.kind, status: thread.status, date: thread.date,
           attachments: thread.attachments || "", messages: thread.messages };
}

async function upload(request, env, ctx) {
  if (env.LIMITER) {
    const ip = request.headers.get("cf-connecting-ip") || "?";
    const { success } = await env.LIMITER.limit({ key: ip });
    if (!success) return reply({ error: "too many reports, try again in a minute" }, 429);
  }
  const length = Number(request.headers.get("content-length") || 0);
  if (length > MAX_BYTES) return reply({ error: "report too big" }, 413);
  const body = await request.arrayBuffer();
  if (body.byteLength === 0) return reply({ error: "empty report" }, 400);
  if (body.byteLength > MAX_BYTES) return reply({ error: "report too big" }, 413);
  const head = new Uint8Array(body, 0, Math.min(4, body.byteLength));
  if (!(head[0] === 0x50 && head[1] === 0x4b && head[2] === 0x03 && head[3] === 0x04)) {
    return reply({ error: "not a zip" }, 415);
  }
  // Room for a test build's label: "0.2.0 test build 44932007527 (eafa358)".
  const version = clean(request.headers.get("x-sprigcast-version"), 60) || "?";
  const asked = clean(request.headers.get("x-sprigcast-kind"), 10);
  const kind = KINDS.includes(asked) ? asked : "problem";
  const cause = clean(request.headers.get("x-sprigcast-cause"), 160);
  const install = clean(request.headers.get("x-sprigcast-install"), 40).replace(/[^0-9a-f-]/gi, "");
  const id = reportId();
  const day = new Date().toISOString().slice(0, 10);
  await env.REPORTS.put(`${day}/${id}.zip`, body, {
    httpMetadata: { contentType: "application/zip" },
    customMetadata: install ? { version, kind, cause, install } : { version, kind, cause },
  });
  const key = givenKey(request);
  if (key && THREAD_KINDS.includes(kind)) {
    const note = words(fromBase64(request.headers.get("x-sprigcast-note")), NOTE_MAX);
    const title = words(fromBase64(request.headers.get("x-sprigcast-title")), 160) || cause ||
                  (kind === "crash" ? "SprigCast closed unexpectedly" : "Report");
    const at = now();
    await writeThread({ id, owner: await keyHash(key), kind, title, date: day, status: "sent", unread: false,
                        waiting: true, solved: "", attachments: clean(request.headers.get("x-sprigcast-attached"), 80),
                        messages: note ? [{ from: "you", text: note, at }] : [] }, env);
  }
  if (env.DISCORD_WEBHOOK) {
    const line = `New SprigCast ${kind} report **${id}** (${version})${cause ? `: ${cause}` : ""}`;
    ctx.waitUntil(
      fetch(env.DISCORD_WEBHOOK, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ content: line, allowed_mentions: { parse: [] } }),
      }).catch(() => {}),
    );
  }
  return reply({ id }, 201);
}

// Reading ------------------------------------------------------------------------------------------------

function same(a, b) {
  // constant time for equal lengths, so the token can't be guessed a letter at a time
  const x = new TextEncoder().encode(a), y = new TextEncoder().encode(b);
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] || 0) ^ (y[i] || 0);
  return diff === 0;
}

export function allowed(request, env) {
  const token = env.READ_TOKEN || "";
  const given = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  return token.length >= 16 && same(given, token);
}

function days(since, today = new Date()) {
  const midnight = new Date(today.toISOString().slice(0, 10) + "T00:00:00Z");
  const start = /^\d{4}-\d{2}-\d{2}$/.test(since || "") ? new Date(`${since}T00:00:00Z`) : midnight;
  const out = [];
  for (let d = new Date(today.toISOString().slice(0, 10) + "T00:00:00Z"); d >= start && out.length < LIST_DAYS;
       d.setUTCDate(d.getUTCDate() - 1)) {
    out.push(d.toISOString().slice(0, 10));
  }
  return out;
}

async function list(url, env) {
  const rows = [];
  for (const day of days(url.searchParams.get("since"))) {
    let cursor;
    do {
      const page = await env.REPORTS.list({ prefix: `${day}/`, cursor, include: ["customMetadata"] });
      for (const object of page.objects) {
        const meta = object.customMetadata || {};
        rows.push({ id: object.key.slice(11, -4), date: day, version: meta.version || "?", kind: meta.kind || "?",
                    cause: meta.cause || "", install: meta.install || "", size: object.size,
                    opened: meta.opened || "" });
      }
      cursor = page.truncated ? page.cursor : undefined;
    } while (cursor);
  }
  return reply(rows);
}

async function find(id, env) {
  if (!/^SC-[2-9A-HJ-NP-Z]{6}$/.test(id)) return null;
  for (const day of days(new Date(Date.now() - LIST_DAYS * 864e5).toISOString().slice(0, 10))) {
    const key = `${day}/${id}.zip`;
    const object = await env.REPORTS.get(key);
    if (object) return { key, object };
  }
  return null;
}

async function fetchOne(id, env, now = new Date()) {
  const found = await find(id, env);
  if (!found) return reply({ error: "not found" }, 404);
  const { key, object } = found;
  const meta = object.customMetadata || {};
  let body = object.body;
  if (!meta.opened) {
    // R2 can't change a stored object's metadata, so the first download writes it again with the stamp.
    body = await object.arrayBuffer();
    await env.REPORTS.put(key, body, {
      httpMetadata: { contentType: "application/zip" },
      customMetadata: { ...meta, opened: now.toISOString().slice(0, 19) + "Z" },
    });
  }
  return new Response(body, {
    headers: { "content-type": "application/zip", "cache-control": "no-store",
               "content-disposition": `attachment; filename="${id}.zip"` },
  });
}

async function remove(id, env) {
  const found = await find(id, env);
  if (!found) return reply({ error: "not found" }, 404);
  await env.REPORTS.delete(found.key);
  await env.REPORTS.delete(threadKey(id));
  return reply({ deleted: id });
}

// My Reports: the streamer's side --------------------------------------------------------------------------

async function allThreads(env) {
  const rows = [];
  let cursor;
  do {
    const page = await env.REPORTS.list({ prefix: "threads/", cursor, include: ["customMetadata"] });
    for (const object of page.objects) {
      rows.push({ id: object.key.slice(8, -5), ...(object.customMetadata || {}) });
    }
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);
  return rows.sort((a, b) => (b.date || "").localeCompare(a.date || "") || b.id.localeCompare(a.id));
}

async function mine(request, env, id) {
  const key = givenKey(request);
  if (!key) return reply({ error: "not found" }, 404);
  const owner = await keyHash(key);
  if (!id) {
    const rows = (await allThreads(env)).filter((row) => row.owner === owner);
    return reply(rows.map((row) => ({ id: row.id, title: row.title || "", kind: row.kind || "", status: row.status || "sent",
                                      date: row.date || "", unread: row.unread === "1" })));
  }
  const thread = await readThread(id, env);
  if (!thread || thread.owner !== owner) return reply({ error: "not found" }, 404);
  if (request.method === "GET") {
    if (thread.unread) {
      thread.unread = false;
      await writeThread(thread, env);
    }
    return reply(forStreamer(thread));
  }
  if (request.method !== "POST") return reply({ error: "not found" }, 404);
  if (env.LIMITER) {
    const { success } = await env.LIMITER.limit({ key: request.headers.get("cf-connecting-ip") || "?" });
    if (!success) return reply({ error: "too many, try again in a minute" }, 429);
  }
  let text = "";
  try {
    text = words((await request.json()).text, TEXT_MAX);
  } catch {
    text = "";
  }
  if (!text) return reply({ error: "nothing to send" }, 400);
  thread.messages.push({ from: "you", text, at: now() });
  thread.waiting = true;
  if (thread.solved) {  // written back after it was answered or fixed: open again, the clean-up clock stops
    thread.solved = "";
    thread.status = "in_review";
  }
  await writeThread(thread, env);
  return reply(forStreamer(thread));
}

// My Reports: the team's side -------------------------------------------------------------------------------

async function threads(request, env, id, url) {
  if (!id) {
    const rows = await allThreads(env);
    const wanted = url.searchParams.get("waiting") === "1" ? rows.filter((row) => row.waiting === "1") : rows;
    return reply(wanted.map(({ owner, ...row }) => ({ ...row, waiting: row.waiting === "1", unread: row.unread === "1" })));
  }
  const thread = await readThread(id, env);
  if (!thread) return reply({ error: "not found" }, 404);
  const { owner, ...shown } = thread;
  if (request.method === "GET") return reply(shown);
  if (request.method !== "POST") return reply({ error: "not found" }, 404);
  let body = {};
  try {
    body = await request.json();
  } catch {
    return reply({ error: "send JSON" }, 400);
  }
  const text = words(body.text, TEXT_MAX);
  const status = body.status ? String(body.status).toLowerCase().replace(/[ -]/g, "_") : "";
  if (status && !STATUSES.includes(status)) return reply({ error: `status is one of ${STATUSES.join(", ")}` }, 400);
  const fixedIn = words(body.fixed_in, 80);
  if (!text && !status && !fixedIn) return reply({ error: "nothing to change" }, 400);
  if (text) {
    thread.messages.push({ from: "slothbloom", text, at: now() });
    thread.unread = true;
    thread.waiting = false;
  }
  if (fixedIn) thread.fixed_in = fixedIn;
  const next = fixedIn ? "fixed" : status;
  if (next) {
    thread.status = next;
    thread.unread = true;
    thread.solved = next === "answered" || next === "fixed" ? (thread.solved || now()) : "";
    if (next === "answered" || next === "fixed") thread.waiting = false;
  }
  await writeThread(thread, env);
  const { owner: _, ...after } = thread;
  return reply(after);
}

export default {
  async fetch(request, env, ctx) {
    const { pathname } = new URL(request.url);
    if (pathname === "/v1/report") {
      if (request.method !== "POST") return reply({ error: "use POST" }, 405);
      return upload(request, env, ctx);
    }
    if (pathname === "/v1/health") return reply({ ok: true });
    if (pathname === "/v1/mine" || pathname.startsWith("/v1/mine/")) {
      return mine(request, env, pathname.slice("/v1/mine/".length));
    }
    if (pathname === "/v1/threads" || pathname.startsWith("/v1/threads/")) {
      if (!allowed(request, env)) return reply({ error: "not found" }, 404);
      return threads(request, env, pathname.slice("/v1/threads/".length), new URL(request.url));
    }
    if (pathname === "/v1/reports" || pathname.startsWith("/v1/reports/")) {
      if (!allowed(request, env)) return reply({ error: "not found" }, 404);
      const url = new URL(request.url);
      const id = pathname.slice("/v1/reports/".length);
      if (request.method === "GET") return pathname === "/v1/reports" ? list(url, env) : fetchOne(id, env);
      if (request.method === "DELETE" && pathname !== "/v1/reports") return remove(id, env);
      return reply({ error: "not found" }, 404);
    }
    return reply({ error: "not found" }, 404);
  },
};
