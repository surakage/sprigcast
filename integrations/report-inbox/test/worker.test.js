import assert from "node:assert/strict";
import { test } from "node:test";

import worker, { MAX_BYTES, reportId } from "../worker.js";

function env({ limited = false } = {}) {
  const stored = [];
  return {
    stored,
    REPORTS: { put: async (key, body, options) => stored.push({ key, size: body.byteLength, options }) },
    LIMITER: { limit: async () => ({ success: !limited }) },
  };
}
const ctx = { waitUntil() {} };
const zip = () => new Uint8Array([0x50, 0x4b, 0x03, 0x04, 1, 2, 3]);

function post(body, headers = {}) {
  return new Request("https://reports.example/v1/report", {
    method: "POST",
    body,
    headers: { "content-type": "application/zip", ...headers },
  });
}

test("a report is kept by day and number, with its version, kind and cause", async () => {
  const e = env();
  const response = await worker.fetch(
    post(zip(), { "x-sprigcast-version": "0.2.0", "x-sprigcast-kind": "crash",
                  "x-sprigcast-cause": "Access violation in nvcuda64.dll" }), e, ctx);
  assert.equal(response.status, 201);
  const { id } = await response.json();
  assert.match(id, /^SC-[2-9A-HJ-NP-Z]{6}$/);
  assert.equal(e.stored.length, 1);
  assert.match(e.stored[0].key, new RegExp(`^\\d{4}-\\d{2}-\\d{2}/${id}\\.zip$`));
  assert.deepEqual(e.stored[0].options.customMetadata,
                   { version: "0.2.0", kind: "crash", cause: "Access violation in nvcuda64.dll" });
});

test("a stream summary keeps its kind, and a test build's whole version label", async () => {
  const e = env();
  const version = "0.2.0 test build 44932007527 (eafa358)";
  const response = await worker.fetch(
    post(zip(), { "x-sprigcast-version": version, "x-sprigcast-kind": "stream",
                  "x-sprigcast-cause": "stream of 148 min" }), e, ctx);
  assert.equal(response.status, 201);
  assert.deepEqual(e.stored[0].options.customMetadata, { version, kind: "stream", cause: "stream of 148 min" });
  await worker.fetch(post(zip(), { "x-sprigcast-kind": "anything" }), e, ctx);
  assert.equal(e.stored[1].options.customMetadata.kind, "problem");
  await worker.fetch(post(zip(), { "x-sprigcast-kind": "idea" }), e, ctx);  // Send Feedback's kinds are kept
  assert.equal(e.stored[2].options.customMetadata.kind, "idea");
});

test("not a zip, too big, too many or the wrong method is refused and nothing is kept", async () => {
  const e = env();
  assert.equal((await worker.fetch(post(new Uint8Array([1, 2, 3, 4])), e, ctx)).status, 415);
  assert.equal((await worker.fetch(post(new Uint8Array(MAX_BYTES + 1)), e, ctx)).status, 413);
  assert.equal((await worker.fetch(post(zip()), env({ limited: true }), ctx)).status, 429);
  assert.equal((await worker.fetch(new Request("https://reports.example/v1/report"), e, ctx)).status, 405);
  assert.equal(e.stored.length, 0);
});

test("health answers and ids avoid look-alike letters", async () => {
  const r = await worker.fetch(new Request("https://reports.example/v1/health"), env(), ctx);
  assert.deepEqual(await r.json(), { ok: true });
  assert.equal(reportId(new Uint8Array([0, 1, 31, 32, 8, 9])), "SC-23Z2AB");
});

function readable(objects) {
  const bytes = new TextEncoder().encode("zipbytes");
  return {
    READ_TOKEN: "a-long-read-token-1234",
    objects,
    REPORTS: {
      list: async ({ prefix }) => ({ objects: objects.filter((o) => o.key.startsWith(prefix)), truncated: false }),
      get: async (key) => {
        const o = objects.find((x) => x.key === key);
        return o ? { body: bytes, customMetadata: o.customMetadata, arrayBuffer: async () => bytes.buffer } : null;
      },
      put: async (key, body, options) => {
        const o = objects.find((x) => x.key === key);
        o.customMetadata = options.customMetadata;
        o.rewrites = (o.rewrites || 0) + 1;
      },
      delete: async (key) => {
        const at = objects.findIndex((x) => x.key === key);
        if (at >= 0) objects.splice(at, 1);
      },
    },
  };
}

// A whole little bucket, for My Reports: keeps bodies and metadata, lists by prefix.
function bucket() {
  const objects = new Map();
  return {
    READ_TOKEN: "a-long-read-token-1234",
    objects,
    REPORTS: {
      put: async (key, body, options) => {
        const text = typeof body === "string" ? body : "";
        objects.set(key, { key, text, size: text.length || body.byteLength || 0, customMetadata: options.customMetadata });
      },
      get: async (key) => {
        const o = objects.get(key);
        return o ? { body: o.text, customMetadata: o.customMetadata, text: async () => o.text,
                     arrayBuffer: async () => new TextEncoder().encode(o.text).buffer } : null;
      },
      list: async ({ prefix }) => ({ objects: [...objects.values()].filter((o) => o.key.startsWith(prefix)),
                                     truncated: false }),
      delete: async (key) => { objects.delete(key); },
    },
  };
}

test("an import report keeps its install id", async () => {
  const e = env();
  const response = await worker.fetch(post(zip(), { "x-sprigcast-kind": "import", "x-sprigcast-version": "0.4.0",
                                                    "x-sprigcast-install": "3f2a9c1e-5b7d-4e8a-9c21-7d4e5f6a8b90" }),
                                      e, ctx);
  assert.equal(response.status, 201);
  assert.equal(e.stored[0].options.customMetadata.kind, "import");
  assert.equal(e.stored[0].options.customMetadata.install, "3f2a9c1e-5b7d-4e8a-9c21-7d4e5f6a8b90");
});

test("reports can be listed and fetched only with the read token", async () => {
  const today = new Date().toISOString().slice(0, 10);
  const e = readable([{ key: `${today}/SC-ABCDEF.zip`, size: 1234,
                        customMetadata: { version: "0.4.0", kind: "crash", cause: "x" } }]);
  const get = (path, token) => new Request(`https://reports.example${path}`,
                                           { headers: token ? { authorization: `Bearer ${token}` } : {} });
  assert.equal((await worker.fetch(get("/v1/reports"), e, ctx)).status, 404);
  assert.equal((await worker.fetch(get("/v1/reports", "wrong-token-wrong-token"), e, ctx)).status, 404);
  const listed = await worker.fetch(get(`/v1/reports?since=${today}`, e.READ_TOKEN), e, ctx);
  assert.equal(listed.status, 200);
  assert.deepEqual(await listed.json(), [{ id: "SC-ABCDEF", date: today, version: "0.4.0", kind: "crash", cause: "x",
                                           install: "", size: 1234, opened: "" }]);
  const one = await worker.fetch(get("/v1/reports/SC-ABCDEF", e.READ_TOKEN), e, ctx);
  assert.equal(one.status, 200);
  assert.equal(await one.text(), "zipbytes");
  assert.equal((await worker.fetch(get("/v1/reports/SC-ZZZZZZ", e.READ_TOKEN), e, ctx)).status, 404);
  assert.equal((await worker.fetch(get("/v1/reports/../x", e.READ_TOKEN), e, ctx)).status, 404);
});

test("the first download stamps opened once, and the list shows it", async () => {
  const today = new Date().toISOString().slice(0, 10);
  const e = readable([{ key: `${today}/SC-ABCDEF.zip`, size: 9,
                        customMetadata: { version: "0.5.0", kind: "stream", cause: "y" } }]);
  const get = (path) => new Request(`https://reports.example${path}`,
                                    { headers: { authorization: `Bearer ${e.READ_TOKEN}` } });
  assert.equal(await (await worker.fetch(get("/v1/reports/SC-ABCDEF"), e, ctx)).text(), "zipbytes");
  const stamp = e.objects[0].customMetadata.opened;
  assert.match(stamp, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
  assert.equal(e.objects[0].customMetadata.kind, "stream");
  await worker.fetch(get("/v1/reports/SC-ABCDEF"), e, ctx);
  assert.equal(e.objects[0].rewrites, 1);
  const rows = await (await worker.fetch(get(`/v1/reports?since=${today}`), e, ctx)).json();
  assert.equal(rows[0].opened, stamp);
});

test("a report can be deleted only with the read token", async () => {
  const today = new Date().toISOString().slice(0, 10);
  const e = readable([{ key: `${today}/SC-ABCDEF.zip`, size: 9, customMetadata: {} }]);
  const del = (id, token) => new Request(`https://reports.example/v1/reports/${id}`,
                                         { method: "DELETE", headers: token ? { authorization: `Bearer ${token}` } : {} });
  assert.equal((await worker.fetch(del("SC-ABCDEF"), e, ctx)).status, 404);
  assert.equal(e.objects.length, 1);
  assert.equal((await worker.fetch(del("SC-ZZZZZZ", e.READ_TOKEN), e, ctx)).status, 404);
  const gone = await worker.fetch(del("SC-ABCDEF", e.READ_TOKEN), e, ctx);
  assert.equal(gone.status, 200);
  assert.deepEqual(await gone.json(), { deleted: "SC-ABCDEF" });
  assert.equal(e.objects.length, 0);
  const all = new Request("https://reports.example/v1/reports", { method: "DELETE",
                                                                   headers: { authorization: `Bearer ${e.READ_TOKEN}` } });
  assert.equal((await worker.fetch(all, e, ctx)).status, 404);
});

test("a list without since shows today's reports", async () => {
  const today = new Date().toISOString().slice(0, 10);
  const e = readable([{ key: `${today}/SC-ABCDEF.zip`, size: 9, customMetadata: {} }]);
  const r = await worker.fetch(new Request("https://reports.example/v1/reports",
                                           { headers: { authorization: `Bearer ${e.READ_TOKEN}` } }), e, ctx);
  assert.equal((await r.json()).length, 1);
});

const KEY = "0123456789abcdef0123456789abcdef";
const b64 = (text) => btoa(String.fromCharCode(...new TextEncoder().encode(text)));
const call = (path, { method = "GET", key, token, body } = {}) => new Request(`https://reports.example${path}`, {
  method,
  body: body === undefined ? undefined : JSON.stringify(body),
  headers: { ...(key ? { "x-sprigcast-key": key } : {}), ...(token ? { authorization: `Bearer ${token}` } : {}),
             ...(body === undefined ? {} : { "content-type": "application/json" }) },
});

async function sendFeedback(e, { key = KEY, kind = "bug", note = "The mic cuts out — ça coupe", title = "Mic cuts out" } = {}) {
  const response = await worker.fetch(post(zip(), { "x-sprigcast-kind": kind, "x-sprigcast-cause": "Mic cuts out",
                                                    "x-sprigcast-key": key, "x-sprigcast-note": b64(note),
                                                    "x-sprigcast-title": b64(title),
                                                    "x-sprigcast-attached": "2 pictures, clip" }), e, ctx);
  return (await response.json()).id;
}

test("My Reports: only the PC that sent a report reads its conversation", async () => {
  const e = bucket();
  const id = await sendFeedback(e);
  const stored = e.objects.get(`threads/${id}.json`);
  assert.ok(stored, "a conversation is kept beside the zip");
  assert.ok(!stored.text.includes(KEY), "never the key itself");
  const rows = await (await worker.fetch(call("/v1/mine", { key: KEY }), e, ctx)).json();
  assert.deepEqual(rows.map((r) => [r.id, r.title, r.kind, r.status, r.unread]), [[id, "Mic cuts out", "bug", "sent", false]]);
  const thread = await (await worker.fetch(call(`/v1/mine/${id}`, { key: KEY }), e, ctx)).json();
  assert.equal(thread.messages[0].from, "you");
  assert.equal(thread.messages[0].text, "The mic cuts out — ça coupe");
  assert.equal(thread.attachments, "2 pictures, clip");
  assert.equal(thread.owner, undefined);
  const other = "fedcba9876543210fedcba9876543210";
  assert.deepEqual(await (await worker.fetch(call("/v1/mine", { key: other }), e, ctx)).json(), []);
  assert.equal((await worker.fetch(call(`/v1/mine/${id}`, { key: other }), e, ctx)).status, 404);
  assert.equal((await worker.fetch(call("/v1/mine"), e, ctx)).status, 404);
});

test("My Reports: stream summaries and reports without a key start no conversation", async () => {
  const e = bucket();
  await sendFeedback(e, { kind: "stream" });
  await worker.fetch(post(zip(), { "x-sprigcast-kind": "bug" }), e, ctx);
  assert.equal([...e.objects.keys()].filter((k) => k.startsWith("threads/")).length, 0);
});

test("My Reports: the team answers, the streamer sees it, writes back, and it opens again", async () => {
  const e = bucket();
  const id = await sendFeedback(e);
  const token = e.READ_TOKEN;
  assert.equal((await worker.fetch(call(`/v1/threads/${id}`, { method: "POST", body: { text: "hi" } }), e, ctx)).status, 404);
  let waiting = await (await worker.fetch(call("/v1/threads?waiting=1", { token }), e, ctx)).json();
  assert.deepEqual(waiting.map((r) => r.id), [id]);
  assert.equal(waiting[0].owner, undefined);
  let answer = await worker.fetch(call(`/v1/threads/${id}`, { method: "POST", token,
                                                              body: { text: "Thanks! Looking at it.", status: "in review" } }), e, ctx);
  assert.equal((await answer.json()).status, "in_review");
  let rows = await (await worker.fetch(call("/v1/mine", { key: KEY }), e, ctx)).json();
  assert.equal(rows[0].unread, true);
  await worker.fetch(call(`/v1/mine/${id}`, { key: KEY }), e, ctx);  // opened: read
  rows = await (await worker.fetch(call("/v1/mine", { key: KEY }), e, ctx)).json();
  assert.equal(rows[0].unread, false);
  answer = await (await worker.fetch(call(`/v1/threads/${id}`, { method: "POST", token,
      body: { text: "Fixed in 0.5 test build 43: update and it's gone.", fixed_in: "0.5 test build 43" } }), e, ctx)).json();
  assert.equal(answer.status, "fixed");
  assert.match(answer.solved, /^\d{4}-\d{2}-\d{2}T/);
  waiting = await (await worker.fetch(call("/v1/threads?waiting=1", { token }), e, ctx)).json();
  assert.equal(waiting.length, 0);
  const back = await (await worker.fetch(call(`/v1/mine/${id}`, { method: "POST", key: KEY,
                                                                  body: { text: "Still happens" } }), e, ctx)).json();
  assert.equal(back.status, "in_review");
  assert.deepEqual(back.messages.map((m) => m.from), ["you", "slothbloom", "slothbloom", "you"]);
  const all = await (await worker.fetch(call("/v1/threads", { token }), e, ctx)).json();
  assert.equal(all[0].solved, "");
  assert.equal(all[0].waiting, true);
  assert.equal((await worker.fetch(call(`/v1/threads/${id}`, { method: "POST", token, body: { status: "done" } }), e, ctx)).status, 400);
});

test("My Reports: deleting a report deletes its conversation", async () => {
  const e = bucket();
  const id = await sendFeedback(e);
  await worker.fetch(call(`/v1/reports/${id}`, { method: "DELETE", token: e.READ_TOKEN }), e, ctx);
  assert.equal(e.objects.size, 0);
});
