// SprigCast away link (away.slothbloom.com), user 2027-01-01: the paired phone reaches its PC from anywhere (mobile
// data, any Wi-Fi) through one sleeping room per phone. Both sides connect out, so no router change and no open port.
//
// What the room does, and only this:
// - forwards binary frames between the PC and its phone. They are sealed end to end (SCA2, with a key only the
//   phone and PC hold, numbered against replay); the room can't read them and never keeps them;
// - tells each side whether the other is there ({"t":"pc"} / {"t":"phones"}), so the PC sends nothing while no
//   phone is open;
// - sends phone notifications for the PC's alerts (sealed notes, at most one per kind every 5 minutes), and "PC
//   offline" when the PC vanishes while live: one alarm, set only while the PC is connected or just left, checks its
//   pings.
//
// Kept (Durable Object storage, a few writes per stream, never per message): the SHA-256 of the PC's and phone's
// room tokens, when the room ends, whether the PC is live, the phone's notification token, and when each alert
// kind last went out. No account is needed: a paired phone is enough. Free plan only.

import { pushReady, sendPush } from "./push.js";

export const ROOM_LIFE_MS = 14 * 24 * 60 * 60 * 1000; // a room lasts this long after its PC was last on it
export const RENEW_MS = 60 * 60 * 1000; // renew that at most once an hour (each renewal is a storage write)
export const MAX_PHONES = 2; // the phone, and its old socket from before a network change
export const MAX_BINARY = 128 * 1024; // one sealed frame: a 35 KB peek picture fits with lots of room
export const MAX_TEXT = 4096; // a room message ({"t": ...}), never a relayed one
export const CHECK_MS = 90 * 1000; // while the PC is on: how often the alarm looks at its pings
export const STALE_MS = 150 * 1000; // no ping for this long (the PC pings every 30 s): the PC is gone
export const GRACE_MS = 60 * 1000; // the PC's socket closed: wait this long for it to come back before "PC offline"
export const ALERT_GAP_MS = 5 * 60 * 1000; // at most one notification per kind this often, unless the PC says again_s
export const AGAIN_RANGE_S = [60, 3600]; // the PC's Phone Alerts setting for "same kind again", clamped
export const ALERT_KINDS = ["frames", "platform", "mic_away", "ends_soon", "pc_offline", "recording", "needs"];
export const NEEDS_GAP_MS = 5 * 1000; // "needs" (Needs You, Allow/Skip): each item is its own, so only a floor
export const MAX_NOTE = 2048; // a sealed alert note (base64url)
// speed caps, per socket: frames a second and bytes a second, with a burst of twice that
export const PC_RATE = { frames: 30, bytes: 256 * 1024 };
export const PHONE_RATE = { frames: 10, bytes: 64 * 1024 };
const OVER_LIMIT_CLOSE = 300; // frames dropped for speed in a row before the socket is closed

const ROOM_ID = /^[0-9a-f]{64}$/;
const HASH = /^[0-9a-f]{64}$/;
const FCM_TOKEN = /^[A-Za-z0-9_:-]{20,512}$/;
const APNS_TOKEN = /^[0-9a-fA-F]{64,200}$/;
const NOTE = /^[A-Za-z0-9_-]{1,2048}$/;

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status, headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}

/** Constant-time compare. */
export function sameKey(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length || !a.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

/** Lowercase hex SHA-256 of some text: how a room keeps its tokens. */
export async function sha256hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(text)));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function bearer(request) {
  const header = request.headers.get("authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7) : "";
  return token.length >= 32 && token.length <= 128 ? token : "";
}

function send(socket, body) {
  try {
    socket.send(typeof body === "string" || body instanceof ArrayBuffer ? body : JSON.stringify(body));
  } catch {
    // it just went
  }
}

function shut(socket, code, why) {
  try {
    socket.close(code, why);
  } catch {
    // already closed
  }
}

/** Only what the room needs from the request: its token (and the WebSocket upgrade). */
function passOn(request) {
  const headers = new Headers();
  for (const name of ["authorization", "upgrade"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  return headers;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/v1/health") return json({ ok: true, push: pushReady(env) });
    const match = url.pathname.match(/^\/v1\/rooms\/([^/]+)(\/pc|\/phone)?$/);
    if (!match) return json({ error: "not_found" }, 404);
    if (!ROOM_ID.test(match[1])) return json({ error: "bad_room" }, 400);
    const ip = request.headers.get("cf-connecting-ip") || "unknown";
    if (env.LIMITER && !(await env.LIMITER.limit({ key: ip })).success) return json({ error: "slow_down" }, 429);
    const stub = env.ROOMS.get(env.ROOMS.idFromName(match[1]));
    if (match[2]) {
      if (request.method !== "GET" || (request.headers.get("upgrade") || "").toLowerCase() !== "websocket") {
        return json({ error: "websocket_only" }, 426);
      }
      return stub.fetch(new Request(`https://room${match[2]}`, { headers: passOn(request) }));
    }
    if (request.method === "PUT" || request.method === "DELETE") {
      if (Number(request.headers.get("content-length") || 0) > 1024) return json({ error: "too_big" }, 413);
      return stub.fetch(new Request(`https://room/${request.method === "PUT" ? "make" : "drop"}`, {
        method: "POST", headers: passOn(request), body: request.method === "PUT" ? await request.text() : "",
      }));
    }
    return json({ error: "method_not_allowed" }, 405);
  },
};

// One paired phone's room -------------------------------------------------------------------------------------

export class AwayRoom {
  constructor(ctx, env) {
    this.ctx = ctx;
    this.env = env;
    this.speed = new WeakMap(); // socket -> {frames, bytes, at, dropped}; lost when asleep, which is fine
    if (typeof WebSocketRequestResponsePair !== "undefined") {
      ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong")); // keep-alive, no wake
    }
  }

  async fetch(request) {
    const path = new URL(request.url).pathname;
    if (await this.expired()) {
      if (path === "/make") return this.make(request);
      return json({ error: "no_room" }, 404);
    }
    if (path === "/make") return this.make(request);
    if (path === "/drop") return this.drop(request);
    if (path === "/pc" || path === "/phone") return this.join(request, path.slice(1));
    return json({ error: "not_found" }, 404);
  }

  /** Gone past its time: everything goes (tokens, notification token, live). */
  async expired() {
    const until = await this.ctx.storage.get("until");
    if (!until) return true;
    if (until > Date.now()) return false;
    await this.wipe();
    return true;
  }

  async wipe() {
    for (const socket of this.ctx.getWebSockets()) shut(socket, 4004, "room gone");
    await this.ctx.storage.deleteAlarm();
    await this.ctx.storage.deleteAll();
  }

  /** PUT /v1/rooms/<id> {pc_hash, phone_hash}, Authorization: Bearer <pc token>. Makes the room, or renews it. */
  async make(request) {
    const token = bearer(request);
    let fields;
    try {
      fields = JSON.parse(await request.text());
    } catch {
      return json({ error: "invalid_request" }, 400);
    }
    const pcHash = String(fields.pc_hash || "");
    const phoneHash = String(fields.phone_hash || "");
    if (!token || !HASH.test(pcHash) || !HASH.test(phoneHash) || pcHash === phoneHash) {
      return json({ error: "invalid_request" }, 400);
    }
    if (!sameKey(await sha256hex(token), pcHash)) return json({ error: "invalid_request" }, 400);
    const have = await this.ctx.storage.get("pc_hash");
    if (have && !sameKey(have, pcHash)) return json({ error: "taken" }, 409);
    const until = Date.now() + ROOM_LIFE_MS;
    if (!have) await this.ctx.storage.deleteAll();
    await this.ctx.storage.put({ pc_hash: pcHash, phone_hash: phoneHash, until, renewed: Date.now() });
    if (!this.pcs().length) await this.ctx.storage.setAlarm(until);
    return json({ ok: true, life_s: ROOM_LIFE_MS / 1000, push: pushReady(this.env) }, have ? 200 : 201);
  }

  /** DELETE /v1/rooms/<id> with the PC's token: the phone was removed or signed out. Everything goes now. */
  async drop(request) {
    if (!(await this.proven(request, "pc"))) return json({ error: "forbidden" }, 403);
    await this.wipe();
    return json({ ok: true });
  }

  async proven(request, role) {
    const token = bearer(request);
    if (!token) return false;
    const want = await this.ctx.storage.get(role === "pc" ? "pc_hash" : "phone_hash");
    return !!want && sameKey(await sha256hex(token), want);
  }

  pcs() {
    return this.ctx.getWebSockets("pc");
  }

  phones() {
    return this.ctx.getWebSockets("phone");
  }

  async join(request, role) {
    if (!(await this.proven(request, role))) return json({ error: "forbidden" }, 403);
    const pair = new WebSocketPair();
    const client = pair[0];
    const server = pair[1];
    if (role === "pc") {
      for (const old of this.pcs()) shut(old, 4001, "replaced"); // the PC again, on a new connection
    } else {
      const phones = this.phones();
      for (const old of phones.slice(0, Math.max(0, phones.length - MAX_PHONES + 1))) shut(old, 4001, "replaced");
    }
    this.ctx.acceptWebSocket(server, [role]);
    server.serializeAttachment({ role, at: Date.now() });
    if (role === "pc") {
      await this.renew();
      if (await this.ctx.storage.get("pc_left")) await this.ctx.storage.delete("pc_left"); // back in time
      await this.ctx.storage.setAlarm(Date.now() + CHECK_MS);
      send(server, { t: "hello", phones: this.phones().length });
      for (const phone of this.phones()) send(phone, { t: "pc", on: true });
    } else {
      send(server, { t: "hello", pc: this.pcs().length > 0 });
      this.tellPc();
    }
    return new Response(null, { status: 101, webSocket: client });
  }

  tellPc() {
    const phones = this.phones().length;
    for (const pc of this.pcs()) send(pc, { t: "phones", n: phones });
  }

  async renew() {
    const renewed = (await this.ctx.storage.get("renewed")) || 0;
    if (Date.now() - renewed < RENEW_MS) return;
    await this.ctx.storage.put({ until: Date.now() + ROOM_LIFE_MS, renewed: Date.now() });
  }

  /** Token bucket per socket. False: drop this frame. */
  allowed(socket, role, size) {
    const rate = role === "pc" ? PC_RATE : PHONE_RATE;
    const now = Date.now();
    let s = this.speed.get(socket);
    if (!s) {
      s = { frames: rate.frames * 2, bytes: rate.bytes * 2, at: now, dropped: 0 };
      this.speed.set(socket, s);
    }
    const gone = (now - s.at) / 1000;
    s.at = now;
    s.frames = Math.min(rate.frames * 2, s.frames + gone * rate.frames);
    s.bytes = Math.min(rate.bytes * 2, s.bytes + gone * rate.bytes);
    if (s.frames < 1 || s.bytes < size) {
      s.dropped += 1;
      if (s.dropped >= OVER_LIMIT_CLOSE) shut(socket, 4008, "too fast");
      return false;
    }
    s.frames -= 1;
    s.bytes -= size;
    s.dropped = 0;
    return true;
  }

  async webSocketMessage(socket, message) {
    const me = socket.deserializeAttachment() || {};
    const role = me.role;
    if (role !== "pc" && role !== "phone") return;
    if (typeof message !== "string") {
      // a sealed frame: straight to the other side, never read, never kept
      const size = message.byteLength;
      if (size > MAX_BINARY) return shut(socket, 1009, "frame too big");
      if (!this.allowed(socket, role, size)) return;
      const others = role === "pc" ? this.phones() : this.pcs();
      for (const other of others) send(other, message);
      return;
    }
    if (message.length > MAX_TEXT) return shut(socket, 1009, "message too big");
    if (!this.allowed(socket, role, message.length)) return;
    let data;
    try {
      data = JSON.parse(message);
    } catch {
      return;
    }
    if (!data || typeof data !== "object") return;
    if (role === "pc" && data.t === "live") return this.setLive(data.on === true);
    if (role === "pc" && data.t === "alert" && data.kind !== "pc_offline") return this.alert(String(data.kind || ""), data.note);
    if (role === "pc" && data.t === "alerts") return this.setAlerts(data);
    if (role === "phone" && data.t === "push") return this.setPush(data);
  }

  async setLive(on) {
    if ((await this.ctx.storage.get("live")) === on) return;
    await this.ctx.storage.put("live", on);
  }

  /** The PC's Phone Alerts settings: {pc_offline: bool, again_s: 60..3600}. Written only on a change. */
  async setAlerts(data) {
    const again = Math.round(Number(data.again_s));
    const settings = {
      pc_offline: data.pc_offline !== false,
      again_s: Number.isFinite(again) ? Math.min(AGAIN_RANGE_S[1], Math.max(AGAIN_RANGE_S[0], again)) : ALERT_GAP_MS / 1000,
    };
    const have = await this.ctx.storage.get("alerts");
    if (have && have.pc_offline === settings.pc_offline && have.again_s === settings.again_s) return;
    await this.ctx.storage.put("alerts", settings);
  }

  /** The phone's notification token: {fcm, ios?} or {apns, sandbox?}; anything else (or {}) removes it. */
  async setPush(data) {
    let target = null;
    if (typeof data.fcm === "string" && FCM_TOKEN.test(data.fcm)) target = { fcm: data.fcm, ios: data.ios === true };
    else if (typeof data.apns === "string" && APNS_TOKEN.test(data.apns)) {
      target = { apns: data.apns.toLowerCase(), sandbox: data.sandbox === true };
    }
    const have = await this.ctx.storage.get("push");
    if (JSON.stringify(have || null) === JSON.stringify(target)) return;
    if (target) await this.ctx.storage.put("push", target);
    else await this.ctx.storage.delete("push");
  }

  /** A notification for one alert kind, unless the phone is open (it hears it over the link) or one just went. */
  async alert(kind, note) {
    if (!ALERT_KINDS.includes(kind)) return "bad_kind";
    if (note !== undefined && (typeof note !== "string" || !NOTE.test(note))) return "bad_note";
    if (this.phones().length) return "phone_open";
    const target = await this.ctx.storage.get("push");
    if (!target) return "no_phone_token";
    const lastKey = `sent:${kind}`;
    const last = (await this.ctx.storage.get(lastKey)) || 0;
    const settings = (await this.ctx.storage.get("alerts")) || {};
    if (kind === "pc_offline" && settings.pc_offline === false) return "off";
    const gap = kind === "needs" ? NEEDS_GAP_MS : settings.again_s ? settings.again_s * 1000 : ALERT_GAP_MS;
    if (Date.now() - last < gap) return "too_soon";
    await this.ctx.storage.put(lastKey, Date.now());
    const result = await sendPush(this.env, target, note ? { k: kind, n: note } : { k: kind });
    if (result === "gone") await this.ctx.storage.delete("push");
    return result;
  }

  async webSocketClose(socket) {
    shut(socket, 1000, "bye");
    await this.left(socket);
  }

  async webSocketError(socket) {
    await this.left(socket);
  }

  async left(socket) {
    const me = socket.deserializeAttachment() || {};
    if (me.role === "phone") return this.tellPc();
    if (me.role !== "pc" || this.pcs().some((s) => s !== socket)) return;
    for (const phone of this.phones()) send(phone, { t: "pc", on: false });
    // not "PC offline" yet: a network change brings it straight back
    await this.ctx.storage.put("pc_left", Date.now());
    await this.ctx.storage.setAlarm(Date.now() + GRACE_MS);
  }

  /** The one alarm: while the PC is on, its ping check; after it left, "PC offline" if it was live; else the end. */
  async alarm() {
    if (await this.expired()) return;
    const now = Date.now();
    for (const pc of this.pcs()) {
      const me = pc.deserializeAttachment() || {};
      const pinged = this.ctx.getWebSocketAutoResponseTimestamp ? this.ctx.getWebSocketAutoResponseTimestamp(pc) : null;
      const last = Math.max(me.at || 0, pinged ? pinged.getTime() : 0);
      if (now - last > STALE_MS) {
        shut(pc, 4002, "no pings");
        continue;
      }
      await this.ctx.storage.setAlarm(now + CHECK_MS);
      return;
    }
    const leftAt = (await this.ctx.storage.get("pc_left")) || 0;
    if (!leftAt) {
      // it just went silent (the check above closed it): tell the phone, then give it the same grace
      for (const phone of this.phones()) send(phone, { t: "pc", on: false });
      await this.ctx.storage.put("pc_left", now);
      await this.ctx.storage.setAlarm(now + GRACE_MS);
      return;
    }
    if (now - leftAt >= GRACE_MS - 1000 && (await this.ctx.storage.get("live")) === true) {
      await this.ctx.storage.put("live", false); // one "PC offline" for this stream
      await this.alert("pc_offline");
    }
    await this.ctx.storage.delete("pc_left");
    await this.ctx.storage.setAlarm((await this.ctx.storage.get("until")) || now + ROOM_LIFE_MS);
  }
}
