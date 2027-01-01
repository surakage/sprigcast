var __defProp = Object.defineProperty;
var __name = (target, value) => __defProp(target, "name", { value, configurable: true });

// push.js
var TOKEN_LIFE_MS = 50 * 60 * 1e3;
var FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging";
var GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token";
var PLAIN_TITLE = "SprigCast";
var PLAIN_BODY = "SprigCast alert";
var cache = { fcm: null, apns: null };
function b64url(bytes) {
  let text = "";
  for (const b of bytes) text += String.fromCharCode(b);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
__name(b64url, "b64url");
var b64urlText = /* @__PURE__ */ __name((text) => b64url(new TextEncoder().encode(text)), "b64urlText");
function pemBytes(pem) {
  const body = String(pem).replace(/-----[^-]+-----/g, "").replace(/\s+/g, "");
  return Uint8Array.from(atob(body), (c) => c.charCodeAt(0));
}
__name(pemBytes, "pemBytes");
async function signJwt(header, claims, key, algorithm) {
  const unsigned = `${b64urlText(JSON.stringify(header))}.${b64urlText(JSON.stringify(claims))}`;
  const signature = await crypto.subtle.sign(algorithm, key, new TextEncoder().encode(unsigned));
  return `${unsigned}.${b64url(new Uint8Array(signature))}`;
}
__name(signJwt, "signJwt");
function serviceAccount(env) {
  try {
    const account = JSON.parse(env.FCM_SERVICE_ACCOUNT || "");
    return account.client_email && account.private_key && account.project_id ? account : null;
  } catch {
    return null;
  }
}
__name(serviceAccount, "serviceAccount");
function pushReady(env) {
  return { fcm: !!serviceAccount(env), apns: !!(env.APNS_KEY && env.APNS_KEY_ID && env.APNS_TEAM_ID && env.APNS_TOPIC) };
}
__name(pushReady, "pushReady");
async function fcmToken(env, account) {
  if (cache.fcm && cache.fcm.until > Date.now()) return cache.fcm.token;
  const key = await crypto.subtle.importKey(
    "pkcs8",
    pemBytes(account.private_key),
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const iat = Math.floor(Date.now() / 1e3);
  const jwt = await signJwt(
    { alg: "RS256", typ: "JWT" },
    { iss: account.client_email, scope: FCM_SCOPE, aud: GOOGLE_TOKEN_URL, iat, exp: iat + 3600 },
    key,
    "RSASSA-PKCS1-v1_5"
  );
  const reply = await fetch(GOOGLE_TOKEN_URL, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: `grant_type=${encodeURIComponent("urn:ietf:params:oauth:grant-type:jwt-bearer")}&assertion=${jwt}`
  });
  if (!reply.ok) return "";
  const { access_token: token } = await reply.json();
  if (!token) return "";
  cache.fcm = { token, until: Date.now() + TOKEN_LIFE_MS };
  return token;
}
__name(fcmToken, "fcmToken");
async function apnsToken(env) {
  if (cache.apns && cache.apns.until > Date.now()) return cache.apns.token;
  const key = await crypto.subtle.importKey(
    "pkcs8",
    pemBytes(env.APNS_KEY),
    { name: "ECDSA", namedCurve: "P-256" },
    false,
    ["sign"]
  );
  const token = await signJwt(
    { alg: "ES256", kid: env.APNS_KEY_ID },
    { iss: env.APNS_TEAM_ID, iat: Math.floor(Date.now() / 1e3) },
    key,
    { name: "ECDSA", hash: "SHA-256" }
  );
  cache.apns = { token, until: Date.now() + TOKEN_LIFE_MS };
  return token;
}
__name(apnsToken, "apnsToken");
async function sendPush(env, target, data) {
  try {
    if (target.fcm) {
      const account = serviceAccount(env);
      if (!account) return "off";
      const token = await fcmToken(env, account);
      if (!token) return "failed";
      const message = { token: target.fcm, data, android: { priority: "high", ttl: "300s" } };
      if (target.ios) {
        message.apns = {
          headers: { "apns-priority": "10", "apns-expiration": String(Math.floor(Date.now() / 1e3) + 300) },
          payload: { aps: { alert: { title: PLAIN_TITLE, body: PLAIN_BODY }, "mutable-content": 1 } }
        };
      }
      const reply = await fetch(`https://fcm.googleapis.com/v1/projects/${account.project_id}/messages:send`, {
        method: "POST",
        headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
        body: JSON.stringify({ message })
      });
      if (reply.ok) return "sent";
      if (reply.status === 404 || reply.status === 400) return "gone";
      if (reply.status === 401) cache.fcm = null;
      return "failed";
    }
    if (target.apns) {
      if (!pushReady(env).apns) return "off";
      const host = target.sandbox ? "api.sandbox.push.apple.com" : "api.push.apple.com";
      const reply = await fetch(`https://${host}/3/device/${target.apns}`, {
        method: "POST",
        headers: {
          authorization: `bearer ${await apnsToken(env)}`,
          "apns-topic": env.APNS_TOPIC,
          "apns-push-type": "alert",
          "apns-priority": "10",
          "apns-expiration": String(Math.floor(Date.now() / 1e3) + 300),
          "content-type": "application/json"
        },
        body: JSON.stringify({ aps: { alert: { title: PLAIN_TITLE, body: PLAIN_BODY }, "mutable-content": 1 }, ...data })
      });
      if (reply.ok) return "sent";
      if (reply.status === 410 || reply.status === 400) return "gone";
      if (reply.status === 403) cache.apns = null;
      return "failed";
    }
    return "off";
  } catch {
    return "failed";
  }
}
__name(sendPush, "sendPush");

// worker.js
var ROOM_LIFE_MS = 14 * 24 * 60 * 60 * 1e3;
var RENEW_MS = 60 * 60 * 1e3;
var MAX_PHONES = 2;
var MAX_BINARY = 128 * 1024;
var MAX_TEXT = 4096;
var CHECK_MS = 90 * 1e3;
var STALE_MS = 150 * 1e3;
var GRACE_MS = 60 * 1e3;
var ALERT_GAP_MS = 5 * 60 * 1e3;
var ALERT_KINDS = ["frames", "platform", "mic_away", "ends_soon", "pc_offline", "recording"];
var PC_RATE = { frames: 30, bytes: 256 * 1024 };
var PHONE_RATE = { frames: 10, bytes: 64 * 1024 };
var OVER_LIMIT_CLOSE = 300;
var ROOM_ID = /^[0-9a-f]{64}$/;
var HASH = /^[0-9a-f]{64}$/;
var FCM_TOKEN = /^[A-Za-z0-9_:-]{20,512}$/;
var APNS_TOKEN = /^[0-9a-fA-F]{64,200}$/;
var NOTE = /^[A-Za-z0-9_-]{1,2048}$/;
function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store" }
  });
}
__name(json, "json");
function sameKey(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length || !a.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
__name(sameKey, "sameKey");
async function sha256hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(text)));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}
__name(sha256hex, "sha256hex");
function bearer(request) {
  const header = request.headers.get("authorization") || "";
  const token = header.startsWith("Bearer ") ? header.slice(7) : "";
  return token.length >= 32 && token.length <= 128 ? token : "";
}
__name(bearer, "bearer");
function send(socket, body) {
  try {
    socket.send(typeof body === "string" || body instanceof ArrayBuffer ? body : JSON.stringify(body));
  } catch {
  }
}
__name(send, "send");
function shut(socket, code, why) {
  try {
    socket.close(code, why);
  } catch {
  }
}
__name(shut, "shut");
function passOn(request) {
  const headers = new Headers();
  for (const name of ["authorization", "upgrade"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  return headers;
}
__name(passOn, "passOn");
var worker_default = {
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
        method: "POST",
        headers: passOn(request),
        body: request.method === "PUT" ? await request.text() : ""
      }));
    }
    return json({ error: "method_not_allowed" }, 405);
  }
};
var AwayRoom = class {
  static {
    __name(this, "AwayRoom");
  }
  constructor(ctx, env) {
    this.ctx = ctx;
    this.env = env;
    this.speed = /* @__PURE__ */ new WeakMap();
    if (typeof WebSocketRequestResponsePair !== "undefined") {
      ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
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
    return json({ ok: true, life_s: ROOM_LIFE_MS / 1e3, push: pushReady(this.env) }, have ? 200 : 201);
  }
  /** DELETE /v1/rooms/<id> with the PC's token: the phone was removed or signed out. Everything goes now. */
  async drop(request) {
    if (!await this.proven(request, "pc")) return json({ error: "forbidden" }, 403);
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
    if (!await this.proven(request, role)) return json({ error: "forbidden" }, 403);
    const pair = new WebSocketPair();
    const client = pair[0];
    const server = pair[1];
    if (role === "pc") {
      for (const old of this.pcs()) shut(old, 4001, "replaced");
    } else {
      const phones = this.phones();
      for (const old of phones.slice(0, Math.max(0, phones.length - MAX_PHONES + 1))) shut(old, 4001, "replaced");
    }
    this.ctx.acceptWebSocket(server, [role]);
    server.serializeAttachment({ role, at: Date.now() });
    if (role === "pc") {
      await this.renew();
      if (await this.ctx.storage.get("pc_left")) await this.ctx.storage.delete("pc_left");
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
    const renewed = await this.ctx.storage.get("renewed") || 0;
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
    const gone = (now - s.at) / 1e3;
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
    if (role === "phone" && data.t === "push") return this.setPush(data);
  }
  async setLive(on) {
    if (await this.ctx.storage.get("live") === on) return;
    await this.ctx.storage.put("live", on);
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
    if (note !== void 0 && (typeof note !== "string" || !NOTE.test(note))) return "bad_note";
    if (this.phones().length) return "phone_open";
    const target = await this.ctx.storage.get("push");
    if (!target) return "no_phone_token";
    const lastKey = `sent:${kind}`;
    const last = await this.ctx.storage.get(lastKey) || 0;
    if (Date.now() - last < ALERT_GAP_MS) return "too_soon";
    await this.ctx.storage.put(lastKey, Date.now());
    const result = await sendPush(this.env, target, note ? { k: kind, n: note } : { k: kind });
    if (result === "gone") await this.ctx.storage.delete("push");
    return result;
  }
  async webSocketClose(socket) {
    shut(socket, 1e3, "bye");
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
    const leftAt = await this.ctx.storage.get("pc_left") || 0;
    if (!leftAt) {
      for (const phone of this.phones()) send(phone, { t: "pc", on: false });
      await this.ctx.storage.put("pc_left", now);
      await this.ctx.storage.setAlarm(now + GRACE_MS);
      return;
    }
    if (now - leftAt >= GRACE_MS - 1e3 && await this.ctx.storage.get("live") === true) {
      await this.ctx.storage.put("live", false);
      await this.alert("pc_offline");
    }
    await this.ctx.storage.delete("pc_left");
    await this.ctx.storage.setAlarm(await this.ctx.storage.get("until") || now + ROOM_LIFE_MS);
  }
};

// ../../../../../root/.npm/_npx/c943b712072b77c4/node_modules/wrangler/templates/middleware/middleware-ensure-req-body-drained.ts
var drainBody = /* @__PURE__ */ __name(async (request, env, _ctx, middlewareCtx) => {
  try {
    return await middlewareCtx.next(request, env);
  } finally {
    try {
      if (request.body !== null && !request.bodyUsed) {
        const reader = request.body.getReader();
        while (!(await reader.read()).done) {
        }
      }
    } catch (e) {
      console.error("Failed to drain the unused request body.", e);
    }
  }
}, "drainBody");
var middleware_ensure_req_body_drained_default = drainBody;

// ../../../../../root/.npm/_npx/c943b712072b77c4/node_modules/wrangler/templates/middleware/middleware-miniflare3-json-error.ts
function reduceError(e) {
  return {
    name: e?.name,
    message: e?.message ?? String(e),
    stack: e?.stack,
    cause: e?.cause === void 0 ? void 0 : reduceError(e.cause)
  };
}
__name(reduceError, "reduceError");
var jsonError = /* @__PURE__ */ __name(async (request, env, _ctx, middlewareCtx) => {
  try {
    return await middlewareCtx.next(request, env);
  } catch (e) {
    const error = reduceError(e);
    const body = JSON.stringify(error);
    const headers = {
      "Content-Type": "application/json",
      "MF-Experimental-Error-Stack": "true"
    };
    const encoded = encodeURIComponent(body);
    if (encoded.length <= 8192) {
      headers["MF-Experimental-Error-Stack-Payload"] = encoded;
    }
    return new Response(body, { status: 500, headers });
  }
}, "jsonError");
var middleware_miniflare3_json_error_default = jsonError;

// .wrangler/tmp/bundle-hGXojv/middleware-insertion-facade.js
var __INTERNAL_WRANGLER_MIDDLEWARE__ = [
  middleware_ensure_req_body_drained_default,
  middleware_miniflare3_json_error_default
];
var middleware_insertion_facade_default = worker_default;

// ../../../../../root/.npm/_npx/c943b712072b77c4/node_modules/wrangler/templates/middleware/common.ts
var __facade_middleware__ = [];
function __facade_register__(...args) {
  __facade_middleware__.push(...args.flat());
}
__name(__facade_register__, "__facade_register__");
function __facade_invokeChain__(request, env, ctx, dispatch, middlewareChain) {
  const [head, ...tail] = middlewareChain;
  const middlewareCtx = {
    dispatch,
    next(newRequest, newEnv) {
      return __facade_invokeChain__(newRequest, newEnv, ctx, dispatch, tail);
    }
  };
  return head(request, env, ctx, middlewareCtx);
}
__name(__facade_invokeChain__, "__facade_invokeChain__");
function __facade_invoke__(request, env, ctx, dispatch, finalMiddleware) {
  return __facade_invokeChain__(request, env, ctx, dispatch, [
    ...__facade_middleware__,
    finalMiddleware
  ]);
}
__name(__facade_invoke__, "__facade_invoke__");

// .wrangler/tmp/bundle-hGXojv/middleware-loader.entry.ts
var __Facade_ScheduledController__ = class ___Facade_ScheduledController__ {
  constructor(scheduledTime, cron, noRetry) {
    this.scheduledTime = scheduledTime;
    this.cron = cron;
    this.#noRetry = noRetry;
  }
  scheduledTime;
  cron;
  static {
    __name(this, "__Facade_ScheduledController__");
  }
  #noRetry;
  noRetry() {
    if (!(this instanceof ___Facade_ScheduledController__)) {
      throw new TypeError("Illegal invocation");
    }
    this.#noRetry();
  }
};
function wrapExportedHandler(worker) {
  if (__INTERNAL_WRANGLER_MIDDLEWARE__ === void 0 || __INTERNAL_WRANGLER_MIDDLEWARE__.length === 0) {
    return worker;
  }
  for (const middleware of __INTERNAL_WRANGLER_MIDDLEWARE__) {
    __facade_register__(middleware);
  }
  const fetchDispatcher = /* @__PURE__ */ __name(function(request, env, ctx) {
    if (worker.fetch === void 0) {
      throw new Error("Handler does not export a fetch() function.");
    }
    return worker.fetch(request, env, ctx);
  }, "fetchDispatcher");
  return {
    ...worker,
    fetch(request, env, ctx) {
      const dispatcher = /* @__PURE__ */ __name(function(type, init) {
        if (type === "scheduled" && worker.scheduled !== void 0) {
          const controller = new __Facade_ScheduledController__(
            Date.now(),
            init.cron ?? "",
            () => {
            }
          );
          return worker.scheduled(controller, env, ctx);
        }
      }, "dispatcher");
      return __facade_invoke__(request, env, ctx, dispatcher, fetchDispatcher);
    }
  };
}
__name(wrapExportedHandler, "wrapExportedHandler");
function wrapWorkerEntrypoint(klass) {
  if (__INTERNAL_WRANGLER_MIDDLEWARE__ === void 0 || __INTERNAL_WRANGLER_MIDDLEWARE__.length === 0) {
    return klass;
  }
  for (const middleware of __INTERNAL_WRANGLER_MIDDLEWARE__) {
    __facade_register__(middleware);
  }
  return class extends klass {
    #fetchDispatcher = /* @__PURE__ */ __name((request, env, ctx) => {
      this.env = env;
      this.ctx = ctx;
      if (super.fetch === void 0) {
        throw new Error("Entrypoint class does not define a fetch() function.");
      }
      return super.fetch(request);
    }, "#fetchDispatcher");
    #dispatcher = /* @__PURE__ */ __name((type, init) => {
      if (type === "scheduled" && super.scheduled !== void 0) {
        const controller = new __Facade_ScheduledController__(
          Date.now(),
          init.cron ?? "",
          () => {
          }
        );
        return super.scheduled(controller);
      }
    }, "#dispatcher");
    fetch(request) {
      return __facade_invoke__(
        request,
        this.env,
        this.ctx,
        this.#dispatcher,
        this.#fetchDispatcher
      );
    }
  };
}
__name(wrapWorkerEntrypoint, "wrapWorkerEntrypoint");
var WRAPPED_ENTRY;
if (typeof middleware_insertion_facade_default === "object") {
  WRAPPED_ENTRY = wrapExportedHandler(middleware_insertion_facade_default);
} else if (typeof middleware_insertion_facade_default === "function") {
  WRAPPED_ENTRY = wrapWorkerEntrypoint(middleware_insertion_facade_default);
}
var middleware_loader_entry_default = WRAPPED_ENTRY;
export {
  AwayRoom,
  __INTERNAL_WRANGLER_MIDDLEWARE__,
  middleware_loader_entry_default as default
};
//# sourceMappingURL=entry.js.map
