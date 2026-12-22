// SprigCast guest link: brings one guest's camera and mic into a stream, free, with no relay.
//
// The picture and sound go straight between the guest's browser and the streamer's SprigCast (WebRTC,
// peer to peer). This Worker only passes the few short messages the two need to find each other:
//
//   SprigCast  --POST /v1/rooms-->  Worker: a new room and its host key (the guest link is made from the room)
//   Guest page  --wss /v1/room/<room>?role=guest-->  Room object  <--wss ...?role=host--  SprigCast's host page
//   offer / answer / ice  pass between the two, nothing else
//
// Free on purpose (user 2026-12-09 "if its not free then we will hold off on this"): there is NO TURN relay, so
// on a network that blocks direct calls (some work, school and phone networks) the call can't connect, and both
// sides say so plainly with tips. The only outside help is Cloudflare's free public STUN server, which tells
// each side its own public address.
//
// Light: a room is one small object that sleeps between messages (hibernation) and forgets itself after
// ROOM_LIFE_MS or when the streamer ends it. It keeps no pictures, sound or call content. The IP is read only
// for the rate limit. The host key never leaves the streamer's PC except to this Worker.
//
// Asked to join (user 2026-12-14 "a better gate on the link that is shared"): a room made with ?ask=1 (SprigCast
// from Beta 0.6 on) lets a guest who opens the link only knock. The streamer sees "<name> wants to join" in SprigCast
// and lets them in (POST /v1/rooms/<room>/admit) or turns them away (.../refuse), both with the host key. The guest
// let in gets a pass for this link, so a reload or a dropped connection comes straight back in; anyone else still
// knocks. Such a room also turns itself off when nobody is on it for IDLE_MS (from when it's made, or since the
// guest left), so a link the streamer forgot to end doesn't stay open. Rooms made without ask=1 (older SprigCast)
// work as before.
//
// Phone rooms (user 2026-12-20 "lets use guest link to send the camera"): the paired SprigCast phone app sends its
// camera to SprigCast from anywhere, not only on home Wi-Fi. SprigCast makes the room itself (POST /v1/phone-rooms)
// from ids it derives from the phone's pairing secret, so the same room comes back after a restart. While SprigCast's
// "from anywhere" switch is on it keeps one small watch socket on the room (asleep almost all the time). The phone
// joins as the guest with its pass (no knock, no admit), the watch socket hears "knock", and SprigCast opens its
// host page as usual. No idle-off; the room forgets itself PHONE_LIFE_MS after SprigCast was last on it, and a new
// pairing makes a new room. Only a hash of the pass is kept.

const ROOM_LIFE_MS = 12 * 60 * 60 * 1000; // a link works for 12 hours at most
const PHONE_LIFE_MS = 14 * 24 * 60 * 60 * 1000; // a phone room lasts this long after SprigCast was last on it
const PHONE_GUESTS = 3; // sockets at once on a phone room: the phone, and old ones from before a network change
const RENEW_MS = 60 * 60 * 1000; // renew a phone room's time at most once an hour (each renewal is a storage write)
const IDLE_MS = 60 * 1000; // an asking room with nobody on it this long turns off (SprigCast's guest.IDLE_S)
const GONE_MS = 10 * 60 * 1000; // how long a room that turned off remembers why, for SprigCast and the guest page
const STUN = "stun:stun.cloudflare.com:3478";
const MAX_MESSAGE = 16 * 1024; // an offer with every candidate is ~5 KB
const ROOM = /^[A-Za-z0-9_-]{16}$/;
const HOST_KEY = /^[A-Za-z0-9_-]{32,128}$/;
const PASS_HASH = /^[0-9a-f]{64}$/; // lowercase hex SHA-256 of the pass (as text)
const PHONE_GONE_WHY = "this phone isn't paired with this SprigCast any more: pair it again";
const RELAYED = new Set(["offer", "answer", "ice"]);
const STATES = new Set(["waiting", "connecting", "connected", "failed", "left"]);
// What the two pages may tell the room about a call, for SprigCast's log (user 2026-12-15 "update logs to track these
// much better"): which way it went (candidate types and protocol, never an address) or why it didn't, and the guest's
// kind of device and browser. Anything else is dropped, and each is kept short.
const DETAIL = /[^A-Za-z0-9 ,.:;/+-]/g;
function plain(text, most) {
  return String(text || "").replace(DETAIL, "").trim().slice(0, most);
}
const IDLE_WHY = "this guest link turned off because nobody joined: ask the streamer for a new one";
const REFUSED_WHY = "the streamer didn't let you in this time";

function json(body, status = 200, more = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "no-store", ...more },
  });
}

export function randomId(bytes) {
  const raw = crypto.getRandomValues(new Uint8Array(bytes));
  return btoa(String.fromCharCode(...raw)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

/** Constant-time compare, so the key can't be guessed a letter at a time. */
export function sameKey(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length || !a.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

/** Lowercase hex SHA-256 of some text: how a phone room keeps its pass. */
export async function sha256hex(text) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(text)));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function limited(env, request) {
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  return env.LIMITER ? !(await env.LIMITER.limit({ key: ip })).success : false;
}

function roleOf(url) {
  const role = url.searchParams.get("role");
  return role === "host" || role === "watch" ? role : "guest";
}

function roomStub(env, room) {
  return env.ROOMS.get(env.ROOMS.idFromName(room));
}

async function newRoom(request, env, url) {
  if (request.method !== "POST") return json({ error: "method_not_allowed" }, 405);
  if (await limited(env, request)) return json({ error: "too_many", why: "too many tries, wait a minute" }, 429);
  const room = randomId(12); // 16 letters
  const key = randomId(24); // 32 letters
  const ask = url.searchParams.get("ask") === "1";
  const made = await roomStub(env, room).fetch(new Request("https://room/make", {
    method: "POST", body: JSON.stringify({ key, ask }),
  }));
  if (!made.ok) return json({ error: "not_made" }, 500);
  const base = `${url.protocol}//${url.host}`;
  return json({
    room, key, stun: STUN, life_s: ROOM_LIFE_MS / 1000, ask, idle_s: ask ? IDLE_MS / 1000 : 0,
    guest_url: `${base}/g/${room}`,
    host_url: `${base}/h#${room}.${key}`,
  });
}

/** SprigCast makes (or renews) the room for one paired phone. Its ids come from the phone's pairing secret. */
async function phoneRoom(request, env) {
  if (request.method !== "POST") return json({ error: "method_not_allowed" }, 405);
  if (Number(request.headers.get("content-length") || 0) > 1024) return json({ error: "too_big" }, 413);
  if (await limited(env, request)) return json({ error: "too_many", why: "too many tries, wait a minute" }, 429);
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ error: "bad_request" }, 400);
  }
  const { id, hostKey, passHash } = body || {};
  if (!ROOM.test(String(id)) || !HOST_KEY.test(String(hostKey)) || !PASS_HASH.test(String(passHash))) {
    return json({ error: "bad_request" }, 400);
  }
  const made = await roomStub(env, id).fetch(new Request("https://room/phone", {
    method: "POST", body: JSON.stringify({ key: hostKey, passHash }),
  }));
  if (!made.ok) return made;
  return json({ room: id, stun: STUN, life_s: PHONE_LIFE_MS / 1000, ...(await made.json()) });
}

async function roomCall(request, env, room, path) {
  if (!ROOM.test(room)) return json({ error: "not_found" }, 404);
  if (request.method === "POST" && !["admit", "refuse"].includes(path)) return json({ error: "not_found" }, 404);
  const inner = new Request(`https://room/${path}`, {
    method: request.method, headers: request.headers,
  });
  return roomStub(env, room).fetch(inner);
}

async function openSocket(request, env, room, url) {
  if (request.headers.get("upgrade")?.toLowerCase() !== "websocket") return json({ error: "websocket_only" }, 426);
  if (!ROOM.test(room)) return refuse("this guest link isn't right: ask the streamer for it again", 4004);
  const role = roleOf(url);
  if (role !== "host" && (await limited(env, request))) return refuse("too many tries, wait a minute", 4029);
  return roomStub(env, room).fetch(new Request(`https://room/connect?role=${role}`, { headers: request.headers }));
}

/** Accept a WebSocket only to say why there's no call, then close it (the page shows the reason). */
function refuse(why, code = 4000) {
  const [client, server] = Object.values(new WebSocketPair());
  server.accept();
  server.send(JSON.stringify({ type: "error", why }));
  server.close(code, why.slice(0, 120));
  return new Response(null, { status: 101, webSocket: client });
}

function page(html) {
  return new Response(html, {
    headers: {
      "content-type": "text/html; charset=utf-8",
      "cache-control": "no-store",
      "referrer-policy": "no-referrer",
      "permissions-policy": "camera=(self), microphone=(self), display-capture=(self)",
      "content-security-policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        + "img-src 'self' data:; media-src 'self' blob:; connect-src 'self'",
    },
  });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const parts = url.pathname.split("/").filter(Boolean);
    if (url.pathname === "/v1/health") return json({ ok: true });
    if (url.pathname === "/v1/rooms") return newRoom(request, env, url);
    if (url.pathname === "/v1/phone-rooms") return phoneRoom(request, env);
    if (parts[0] === "v1" && parts[1] === "rooms" && parts.length === 3) {
      if (request.method === "GET") return roomCall(request, env, parts[2], "state");
      if (request.method === "DELETE") return roomCall(request, env, parts[2], "end");
      return json({ error: "method_not_allowed" }, 405);
    }
    if (parts[0] === "v1" && parts[1] === "rooms" && parts.length === 4) {
      if (request.method !== "POST") return json({ error: "method_not_allowed" }, 405);
      return roomCall(request, env, parts[2], parts[3]);
    }
    if (parts[0] === "v1" && parts[1] === "room" && parts.length === 3) return openSocket(request, env, parts[2], url);
    if (parts[0] === "g" && parts.length === 2 && request.method === "GET") return page(GUEST_PAGE);
    if (url.pathname === "/h" && request.method === "GET") return page(HOST_PAGE);
    return json({ error: "not_found" }, 404);
  },
};

// One guest link --------------------------------------------------------------------------------------------

export class Room {
  constructor(ctx, env) {
    this.ctx = ctx;
    this.env = env;
    if (typeof WebSocketRequestResponsePair !== "undefined") {
      ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong")); // keep-alive, no wake
    }
  }

  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname === "/make") return this.make(request);
    if (url.pathname === "/phone") return this.phone(request);
    const key = await this.ctx.storage.get("key");
    if (url.pathname === "/connect") return this.connect(url, key);
    if (!key) {
      const gone = await this.ctx.storage.get("gone"); // "idle": it turned off with nobody on it (not secret)
      return json(gone ? { error: "ended", why: gone } : { error: "ended" }, 404);
    }
    if (!sameKey(request.headers.get("x-host-key") || "", key)) return json({ error: "wrong_key" }, 403);
    if (url.pathname === "/state") return this.state();
    if (url.pathname === "/end") return this.end();
    if (url.pathname === "/admit") return this.admit();
    if (url.pathname === "/refuse") return this.refuse();
    return json({ error: "not_found" }, 404);
  }

  async make(request) {
    if (await this.ctx.storage.get("key")) return json({ error: "taken" }, 409);
    const { key, ask } = await request.json();
    const made = Date.now();
    await this.ctx.storage.put({ key, made, state: "waiting", guest: "", ask: !!ask,
                                 idle_at: ask ? made + IDLE_MS : 0 });
    await this.ctx.storage.setAlarm(ask ? made + IDLE_MS : made + ROOM_LIFE_MS);
    return json({ ok: true });
  }

  /** A phone room: made the first time, renewed (with this pairing's pass) when SprigCast asks again with its key. */
  async phone(request) {
    const { key, passHash } = await request.json();
    const now = Date.now();
    const have = await this.ctx.storage.get("key");
    if (have) {
      if ((await this.ctx.storage.get("kind")) !== "phone" || !sameKey(key, have)) return json({ error: "taken" }, 409);
      const until = now + PHONE_LIFE_MS;
      await this.ctx.storage.put({ pass_hash: passHash, until });
      await this.ctx.storage.setAlarm(until);
      return json({ ok: true, renewed: true });
    }
    const until = now + PHONE_LIFE_MS;
    await this.ctx.storage.deleteAll(); // a note left from an older room on this name
    await this.ctx.storage.put({ key, kind: "phone", made: now, until, pass_hash: passHash, state: "waiting",
                                 guest: "", ask: false, idle_at: 0 });
    await this.ctx.storage.setAlarm(until);
    return json({ ok: true, renewed: false });
  }

  /** SprigCast is on its phone room: it lasts PHONE_LIFE_MS from now (written at most once an hour). */
  async touch() {
    if ((await this.ctx.storage.get("kind")) !== "phone") return;
    const now = Date.now();
    const until = (await this.ctx.storage.get("until")) || 0;
    if (until - now > PHONE_LIFE_MS - RENEW_MS) return;
    await this.ctx.storage.put("until", now + PHONE_LIFE_MS);
    await this.ctx.storage.setAlarm(now + PHONE_LIFE_MS);
  }

  /** The next thing the room has to do by itself: turn off when idle, or run out of time. */
  async schedule() {
    const [made, idleAt] = await Promise.all([this.ctx.storage.get("made"), this.ctx.storage.get("idle_at")]);
    const end = (made || Date.now()) + ROOM_LIFE_MS;
    await this.ctx.storage.setAlarm(idleAt ? Math.min(idleAt, end) : end);
  }

  /** An asking room: somebody is on it now (no idle clock), or nobody is (the clock starts). */
  async idle(nobody) {
    if (!(await this.ctx.storage.get("ask"))) return;
    await this.ctx.storage.put("idle_at", nobody ? Date.now() + IDLE_MS : 0);
    await this.schedule();
  }

  sockets(role) {
    return this.ctx.getWebSockets(role);
  }

  async connect(url, key) {
    const role = roleOf(url);
    const phone = (await this.ctx.storage.get("kind")) === "phone";
    if (!key) {
      // SprigCast's watch on a room that's gone: the phone was paired again, or the room ran out of time
      if (role === "watch") return refuse(PHONE_GONE_WHY, 4404);
      const idle = (await this.ctx.storage.get("gone")) === "idle";
      return refuse(idle ? IDLE_WHY : "this guest link has ended: ask the streamer for a new one", 4404);
    }
    if (role === "watch" && !phone) return refuse("this isn't a phone room", 4004);
    // A phone room lets the paired phone in again while its old socket lingers (Wi-Fi to mobile data leaves a dead
    // one open for a while): the pass decides, and the one with it replaces the rest. A few at most.
    const guests = this.sockets("guest").length;
    if (role === "guest" && guests && (!phone || guests >= PHONE_GUESTS)) {
      return refuse("someone is already on this guest link", 4409);
    }
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server, [role]);
    // The host proves itself with the key first. A guest on an asking room knocks until the streamer lets them in
    // (or they bring this link's pass); on an older room they're in at once.
    // A phone room's guest (the phone) brings its pass in its first message instead of knocking.
    const ask = role === "guest" && (phone || !!(await this.ctx.storage.get("ask")));
    server.serializeAttachment({ role, ok: role === "guest" && !ask });
    if (role === "guest") {
      server.send(JSON.stringify(phone ? { type: "hello", stun: STUN, ask: false, phone: true }
        : { type: "hello", stun: STUN, ask }));
      await this.idle(false);
      if (!ask) await this.ready();
    }
    return new Response(null, { status: 101, webSocket: client });
  }

  guests(ok = true) {
    return this.sockets("guest").filter((s) => !!(s.deserializeAttachment() || {}).ok === ok);
  }

  /** The streamer let the knocking guest in: they get this link's pass, and the call can start. */
  async admit() {
    const knocking = this.guests(false);
    if (!knocking.length) return json({ error: "nobody_asking" }, 409);
    let pass = await this.ctx.storage.get("pass");
    if (!pass) {
      pass = randomId(18);
      await this.ctx.storage.put("pass", pass);
    }
    for (const socket of knocking) {
      socket.serializeAttachment({ role: "guest", ok: true });
      send(socket, { type: "admitted", pass });
    }
    await this.ready();
    return json({ ok: true });
  }

  /** The streamer turned the knocking guest away: they're told, and the link waits for someone else. */
  async refuse() {
    const knocking = this.guests(false);
    for (const socket of knocking) {
      send(socket, { type: "error", why: REFUSED_WHY });
      try {
        socket.close(4403, "not let in");
      } catch {
        // already closed
      }
    }
    if (knocking.length) await this.ctx.storage.put("guest", "");
    if (!this.guests(true).length) await this.idle(true);
    return json({ ok: true, refused: knocking.length });
  }

  hosts() {
    return this.sockets("host").filter((s) => (s.deserializeAttachment() || {}).ok);
  }

  watchers() {
    return this.sockets("watch").filter((s) => (s.deserializeAttachment() || {}).ok);
  }

  /** Both are here: the guest makes the offer. */
  async ready() {
    const guests = this.guests(true);
    const hosts = this.hosts();
    if (!guests.length || !hosts.length) return;
    const name = (await this.ctx.storage.get("guest")) || "";
    await this.ctx.storage.put("detail", ""); // a new call: how the last one went no longer applies
    for (const socket of [...guests, ...hosts]) send(socket, { type: "ready", stun: STUN, name });
  }

  async webSocketMessage(socket, text) {
    if (typeof text !== "string" || text.length > MAX_MESSAGE) return;
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      return;
    }
    const me = socket.deserializeAttachment() || {};
    if (me.role === "watch") {
      if (me.ok) return; // a watch socket only listens (its keep-alive pings are answered without waking the room)
      if (data.type === "key" && sameKey(String(data.key || ""), (await this.ctx.storage.get("key")) || "")) {
        for (const old of this.watchers()) { // SprigCast came back (restart, new network): the old socket goes
          try {
            old.close(4409, "replaced");
          } catch {
            // already closed
          }
        }
        socket.serializeAttachment({ role: "watch", ok: true });
        send(socket, { type: "hello" });
        await this.touch();
        const waiting = this.guests(true);
        if (waiting.length && !this.hosts().length) {
          send(socket, { type: "knock", name: (await this.ctx.storage.get("guest")) || "" });
        }
      } else {
        send(socket, { type: "error", why: "this isn't this SprigCast's phone room" });
        socket.close(4403, "wrong key");
      }
      return;
    }
    if (me.role === "host" && !me.ok) {
      if (data.type === "key" && sameKey(String(data.key || ""), (await this.ctx.storage.get("key")) || "")) {
        socket.serializeAttachment({ role: "host", ok: true });
        send(socket, { type: "hello", stun: STUN });
        await this.touch();
        await this.ready();
      } else {
        send(socket, { type: "error", why: "this isn't the streamer's link" });
        socket.close(4403, "wrong key");
      }
      return;
    }
    if (me.role === "guest" && data.type === "name" && (await this.ctx.storage.get("kind")) === "phone") {
      if (me.ok) return;
      const want = (await this.ctx.storage.get("pass_hash")) || "";
      if (!sameKey(await sha256hex(String(data.pass || "").slice(0, 256)), want)) {
        send(socket, { type: "error", why: PHONE_GONE_WHY });
        socket.close(4403, "wrong pass");
        return;
      }
      const name = String(data.name || "").replace(/[\u0000-\u001f<>]/g, "").trim().slice(0, 40);
      await this.ctx.storage.put({ guest: name, device: plain(data.device, 40) });
      for (const old of this.sockets("guest")) { // the phone again: its older socket (or a stranger's) goes
        if (old === socket) continue;
        old.serializeAttachment({ role: "guest", ok: false, replaced: true });
        try {
          old.close(4409, "replaced");
        } catch {
          // already closed
        }
      }
      socket.serializeAttachment({ role: "guest", ok: true });
      send(socket, { type: "admitted" });
      for (const host of this.hosts()) send(host, { type: "name", name });
      if (!this.hosts().length) for (const watcher of this.watchers()) send(watcher, { type: "knock", name });
      await this.ready();
      return;
    }
    if (me.role === "guest" && data.type === "name") {
      const name = String(data.name || "").replace(/[\u0000-\u001f<>]/g, "").trim().slice(0, 40);
      await this.ctx.storage.put({ guest: name, device: plain(data.device, 40) });
      for (const host of this.hosts()) send(host, { type: "name", name });
      const pass = await this.ctx.storage.get("pass");
      if (!me.ok && pass && sameKey(String(data.pass || ""), pass)) { // the guest let in before, back again
        socket.serializeAttachment({ role: "guest", ok: true });
        send(socket, { type: "admitted", pass });
        await this.ready();
      } else if (!me.ok) {
        send(socket, { type: "asking" });
      }
      return;
    }
    if (me.role === "guest" && data.type === "shares") {
      // What the guest is sending (camera, mic, screen), for the streamer's status line. Co-Stream 2026-12-11.
      await this.ctx.storage.put({ camera: !!data.camera, mic: !!data.mic, screen: !!data.screen });
      return;
    }
    if (me.role === "host" && data.type === "state" && STATES.has(data.state)) {
      await this.ctx.storage.put("state", data.state);
      return;
    }
    if (me.role === "host" && data.type === "detail") {
      await this.ctx.storage.put("detail", plain(data.detail, 120));
      return;
    }
    if (!RELAYED.has(data.type) || (me.role === "guest" && !me.ok)) return; // a knocking guest can't call yet
    const others = me.role === "guest" ? this.hosts() : this.guests(true);
    for (const other of others) send(other, data);
  }

  async webSocketClose(socket) {
    try {
      socket.close(1000, "bye");
    } catch {
      // already closed
    }
    const me = socket.deserializeAttachment() || {};
    if (me.role === "watch") return; // SprigCast's switch went off (or it dropped): the room stays for the phone
    if (me.replaced) return; // the phone came back on a new socket: the call goes on there
    if (me.role === "guest" && !me.ok) { // a knock nobody answered: the link waits for someone again
      if (await this.ctx.storage.get("key")) {
        await this.ctx.storage.put({ guest: "", camera: false, mic: false, screen: false });
        if (!this.sockets("guest").some((s) => s !== socket)) await this.idle(true);
      }
      return;
    }
    const others = me.role === "guest" ? this.hosts() : this.guests(true);
    for (const other of others) if (other !== socket) send(other, { type: "left", who: me.role });
    if (me.role === "guest" && (await this.ctx.storage.get("key"))) {
      await this.ctx.storage.put({ state: "left", camera: false, mic: false, screen: false });
      if (!this.sockets("guest").some((s) => s !== socket)) await this.idle(true);
    }
  }

  async webSocketError(socket) {
    await this.webSocketClose(socket);
  }

  async state() {
    const [made, state, guest, camera, mic, screen, ask, idleAt, detail, device, kind, until] = await Promise.all(
      ["made", "state", "guest", "camera", "mic", "screen", "ask", "idle_at", "detail", "device", "kind", "until"].map(
        (k) => this.ctx.storage.get(k)));
    const phone = kind === "phone";
    const asking = this.guests(false).length > 0;
    return json({ state: asking ? "asking" : state || "waiting", guest: guest || "",
                  // a phone room counts the phone that's in (a dead or unproven socket isn't anyone)
                  here: (phone ? this.guests(true) : this.sockets("guest")).length > 0, asking, ask: !!ask,
                  // host: SprigCast's guest leaf has its page on the link (a call can't start without it)
                  host: this.hosts().length > 0, detail: detail || "", device: device || "",
                  camera: !!camera, mic: !!mic, screen: !!screen,
                  ...(phone ? { kind: "phone", watch: this.watchers().length > 0 } : {}),
                  ends_in_s: Math.max(0, Math.round(((phone ? until || 0 : (made || 0) + ROOM_LIFE_MS) - Date.now())
                    / 1000)),
                  ...(ask ? { idle_ends_in_s: idleAt ? Math.max(0, Math.round((idleAt - Date.now()) / 1000)) : 0 }
                    : {}) });
  }

  async end() {
    await this.close("the streamer ended this guest link");
    return json({ ok: true });
  }

  async close(why) {
    for (const socket of this.ctx.getWebSockets()) {
      send(socket, { type: "ended", why });
      try {
        socket.close(4410, "ended");
      } catch {
        // already closed
      }
    }
    await this.ctx.storage.deleteAlarm();
    await this.ctx.storage.deleteAll();
  }

  async alarm() {
    if (await this.ctx.storage.get("gone")) { // the note on why it turned off has been kept long enough
      await this.ctx.storage.deleteAll();
      return;
    }
    const [made, idleAt, ask, kind, until] = await Promise.all(
      ["made", "idle_at", "ask", "kind", "until"].map((k) => this.ctx.storage.get(k)));
    const now = Date.now();
    if (kind === "phone") { // no idle-off: it only runs out PHONE_LIFE_MS after SprigCast was last on it
      // SprigCast on it now (a watch that never had to reconnect, or a call): it's in use, so it lasts on
      if (now >= (until || 0) && (this.watchers().length || this.hosts().length)) {
        await this.ctx.storage.put("until", now + PHONE_LIFE_MS);
        await this.ctx.storage.setAlarm(now + PHONE_LIFE_MS);
      } else if (now >= (until || 0)) await this.close("this phone link ran out of time: turn it on in SprigCast again");
      else await this.ctx.storage.setAlarm(until);
      return;
    }
    if (!ask || now >= (made || 0) + ROOM_LIFE_MS) {
      await this.close("this guest link ran out of time: ask the streamer for a new one");
    } else if (idleAt && now >= idleAt && !this.sockets("guest").length) {
      await this.close(IDLE_WHY);
      await this.ctx.storage.put("gone", "idle"); // SprigCast's card and a late guest are told why
      await this.ctx.storage.setAlarm(now + GONE_MS);
    } else {
      // Someone came along meanwhile: no idle clock while they're here (it starts again when they go).
      if (idleAt && now >= idleAt) await this.ctx.storage.put("idle_at", 0);
      await this.schedule();
    }
  }
}

function send(socket, data) {
  try {
    socket.send(JSON.stringify(data));
  } catch {
    // one that just went away
  }
}

// The two pages ---------------------------------------------------------------------------------------------
// Plain HTML and a little script, no outside files: quick to load on a phone.

const FAILED = "Couldn't connect: this network blocks direct calls.";
const TIPS = [
  "Try another network, like home Wi-Fi instead of work or school.",
  "Turn off any VPN.",
  "Use your phone's hotspot.",
];

// Shared by both pages: one peer connection, the guest offers, the host answers. A call that hasn't connected
// CONNECT_S after both are here, or whose ICE says failed, can't go direct on this network.
const CALL = `
const STUN_URL = ${JSON.stringify(STUN)};
const CONNECT_S = 20;
function socketUrl(room, role) {
  return (location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/v1/room/" + room + "?role=" + role;
}
function call(ws, role, onState, onTrack) {
  const pc = new RTCPeerConnection({ iceServers: [{ urls: STUN_URL }] });
  let timer = setTimeout(() => onState("failed"), CONNECT_S * 1000);
  const said = (s) => { if (s === "connected") { clearTimeout(timer); } onState(s); };
  const mine = {}, theirs = {};
  pc.onicecandidate = (e) => {
    if (!e.candidate) return;
    count(mine, e.candidate);
    ws.send(JSON.stringify({ type: "ice", candidate: e.candidate }));
  };
  pc.oniceconnectionstatechange = () => {
    const s = pc.iceConnectionState;
    if (s === "connected" || s === "completed") said("connected");
    else if (s === "failed") said("failed");
    else if (s === "disconnected") said("connecting");
  };
  if (onTrack) pc.ontrack = (e) => onTrack(e.streams[0]);
  return { pc, mine, theirs, stop() { clearTimeout(timer); try { pc.close(); } catch (e) {} } };
}
// Ways to reach each side, by kind only (host = same network, srflx = through the router, relay), never addresses.
function count(into, candidate) {
  const kind = candidate.type || ((/ typ ([a-z]+)/.exec(candidate.candidate || "") || [])[1]) || "other";
  into[kind] = (into[kind] || 0) + 1;
}
function counts(of) {
  const kinds = Object.keys(of);
  return kinds.length ? kinds.sort().map((k) => k + " " + of[k]).join(" ") : "none";
}
// How a call went, in a few plain words for SprigCast's log: the way it connected, or what each side could offer.
async function howItWent(peer, state) {
  const offered = "pc " + counts(peer.mine) + "; guest " + counts(peer.theirs);
  if (state !== "connected") return state + ": " + offered;
  try {
    const stats = await peer.pc.getStats();
    let pair = null;
    stats.forEach((r) => {
      if (r.type === "transport" && r.selectedCandidatePairId) pair = stats.get(r.selectedCandidatePairId) || pair;
    });
    if (!pair) stats.forEach((r) => { if (!pair && r.type === "candidate-pair" && r.nominated && r.state === "succeeded") pair = r; });
    if (!pair) return "connected: " + offered;
    const local = stats.get(pair.localCandidateId) || {}, remote = stats.get(pair.remoteCandidateId) || {};
    const rtt = typeof pair.currentRoundTripTime === "number" ? ", " + Math.round(pair.currentRoundTripTime * 1000) + " ms" : "";
    return "connected: " + (local.candidateType || "?") + "/" + (remote.candidateType || "?") + " "
      + (local.protocol || "?") + rtt + "; " + offered;
  } catch (e) { return "connected: " + offered; }
}
async function handle(peer, ws, data) {
  const pc = peer.pc;
  if (data.type === "offer") {
    await pc.setRemoteDescription(data.sdp);
    await pc.setLocalDescription(await pc.createAnswer());
    ws.send(JSON.stringify({ type: "answer", sdp: pc.localDescription }));
  } else if (data.type === "answer") {
    await pc.setRemoteDescription(data.sdp);
  } else if (data.type === "ice" && data.candidate) {
    count(peer.theirs, data.candidate);
    try { await pc.addIceCandidate(data.candidate); } catch (e) {}
  }
}
`;

const TIPS_HTML = TIPS.map((t) => `<li>${t}</li>`).join("");

const GUEST_PAGE = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Join the stream</title>
<style>
:root { color-scheme: light dark; --bg: #f6f7f2; --fg: #1f2a1f; --soft: #5b6b5b; --accent: #3e8e5a; --bad: #b3402f; }
@media (prefers-color-scheme: dark) { :root { --bg: #151a15; --fg: #e8eee6; --soft: #a3b1a1; --accent: #6cc58a; --bad: #ff8a78; } }
* { box-sizing: border-box; }
body { margin: 0; padding: 16px; background: var(--bg); color: var(--fg); font: 16px/1.45 system-ui, sans-serif; }
main { max-width: 520px; margin: 0 auto; }
h1 { font-size: 1.4rem; margin: 8px 0 4px; }
p { margin: 6px 0; color: var(--soft); }
video { width: 100%; aspect-ratio: 16 / 9; background: #000; border-radius: 10px; object-fit: contain; margin: 12px 0; }
input, button { font: inherit; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--soft); width: 100%; }
button { background: var(--accent); color: #fff; border: 0; margin-top: 10px; cursor: pointer; }
button:disabled { opacity: .55; cursor: default; }
#status { font-weight: 600; color: var(--fg); }
.bad #status { color: var(--bad); }
ul { margin: 6px 0; padding-left: 20px; color: var(--soft); }
#tips[hidden], #join[hidden], #screenRow[hidden] { display: none; }
#screenRow { display: flex; gap: 8px; align-items: center; margin-top: 10px; color: var(--fg); }
#screenRow input { width: auto; }
</style></head>
<body><main>
<h1>Join the stream</h1>
<p>The streamer will see and hear you once you join. Your picture and sound go straight to them.</p>
<video id="me" autoplay muted playsinline></video>
<div id="join"><input id="name" maxlength="40" placeholder="Your name" autocomplete="nickname">
<label id="screenRow" hidden><input type="checkbox" id="share"> Also share my screen (your game or a window)</label>
<button id="go">Join with camera and mic</button></div>
<p id="status">Not joined yet.</p>
<div id="tips" hidden><ul>${TIPS_HTML}</ul></div>
<button id="leave" hidden>Leave</button>
</main>
<script>
${CALL}
const room = location.pathname.split("/").pop();
const $ = (id) => document.getElementById(id);
// This link's pass, once the streamer let you in: a reload or a dropped connection comes straight back in.
const PASS_KEY = "sprigcast-pass-" + room;
function pass() { try { return sessionStorage.getItem(PASS_KEY) || ""; } catch (e) { return ""; } }
function keepPass(value) { try { sessionStorage.setItem(PASS_KEY, value); } catch (e) {} }
let ws = null, peer = null, media = null, screen = null, done = false;
// Screen sharing: computer browsers only (phones share their camera). Capped at 720p30 to keep the call light.
const CAN_SHARE = !!(navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia)
  && !/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent);
$("screenRow").hidden = !CAN_SHARE;
function shares() {
  const live = (s, kind) => !!s && s.getTracks().some((t) => t.kind === kind && t.readyState === "live");
  return { type: "shares", camera: live(media, "video"), mic: live(media, "audio"), screen: live(screen, "video") };
}
// The kind of device and browser only (for SprigCast's log: some browsers call differently), never the full name.
function device() {
  const ua = navigator.userAgent;
  const kind = /iPhone|iPad|iPod/.test(ua) ? "iPhone or iPad" : /Android/.test(ua) ? "Android"
    : /Mobile/.test(ua) ? "phone" : /Mac OS X/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows"
    : /Linux|CrOS/.test(ua) ? "Linux" : "computer";
  const browser = /Edg[^a-z]/.test(ua) ? "Edge" : /OPR[^a-z]/.test(ua) ? "Opera" : /Firefox|FxiOS/.test(ua) ? "Firefox"
    : /Chrome|CriOS/.test(ua) ? "Chrome" : /Safari/.test(ua) ? "Safari" : "another browser";
  return kind + ", " + browser;
}
function tellShares() { if (ws && ws.readyState === 1) ws.send(JSON.stringify(shares())); }
function say(text, bad) { $("status").textContent = text; document.body.classList.toggle("bad", !!bad); $("tips").hidden = !bad; }
function onState(s) {
  if (s === "connected") say("You're on. The streamer can see and hear you.");
  else if (s === "connecting") say("Connecting…");
  else if (s === "failed") { say(${JSON.stringify(FAILED)}, true); end(); again("Try again"); }
}
function again(label) {
  if (media) media.getTracks().forEach((t) => t.stop());
  if (screen) screen.getTracks().forEach((t) => t.stop());
  screen = null;
  $("me").srcObject = null;
  $("leave").hidden = true;
  $("join").hidden = false;
  $("go").disabled = false;
  $("go").textContent = label;
}
function end() { done = true; if (peer) peer.stop(); peer = null; if (ws) try { ws.close(); } catch (e) {} }
$("go").onclick = async () => {
  $("go").disabled = true;
  try {
    media = await navigator.mediaDevices.getUserMedia({ video: { width: 1280, height: 720 }, audio: true });
  } catch (e) {
    say("Your browser didn't share the camera or mic. Allow them and try again.", false);
    $("go").disabled = false;
    return;
  }
  screen = null;
  if (CAN_SHARE && $("share").checked) {
    try {
      screen = await navigator.mediaDevices.getDisplayMedia({
        video: { width: { max: 1280 }, height: { max: 720 }, frameRate: { max: 30 } }, audio: true });
      screen.getVideoTracks().forEach((t) => { t.contentHint = "detail"; t.onended = tellShares; });
    } catch (e) {
      screen = null; // not shared (cancelled): the camera and mic still go
    }
  }
  $("me").srcObject = media;
  $("join").hidden = true;
  $("leave").hidden = false;
  say("Waiting for the streamer…");
  done = false;
  ws = new WebSocket(socketUrl(room, "guest"));
  const ping = setInterval(() => { if (ws.readyState === 1) ws.send("ping"); }, 30000);
  ws.onopen = () => {
    ws.send(JSON.stringify({ type: "name", name: $("name").value, pass: pass(), device: device() }));
    tellShares();
  };
  ws.onmessage = async (m) => {
    if (m.data === "pong") return;
    const data = JSON.parse(m.data);
    if (data.type === "error" && data.why === ${JSON.stringify(REFUSED_WHY)}) {
      say(data.why, false); end(); again("Ask again"); return;
    }
    if (data.type === "error" || data.type === "ended") { say(data.why, false); done = true; return; }
    if ((data.type === "hello" && data.ask) || data.type === "asking") {
      say("Asking the streamer to let you in…");
      return;
    }
    if (data.type === "admitted") {
      keepPass(String(data.pass || ""));
      say("You're in. Waiting for the streamer…");
      return;
    }
    if (data.type === "left") { if (peer) peer.stop(); peer = null; say("The streamer stepped away. Waiting for them…"); return; }
    if (data.type === "ready") {
      if (peer) peer.stop();
      say("Connecting…");
      peer = call(ws, "guest", onState, null);
      media.getTracks().forEach((t) => peer.pc.addTrack(t, media));
      if (screen) screen.getTracks().forEach((t) => peer.pc.addTrack(t, screen));
      await peer.pc.setLocalDescription(await peer.pc.createOffer());
      ws.send(JSON.stringify({ type: "offer", sdp: peer.pc.localDescription, camera: media.id,
                               screen: screen ? screen.id : "" }));
      return;
    }
    if (peer) await handle(peer, ws, data);
  };
  ws.onclose = () => { clearInterval(ping); if (!done) say("Lost the link to the streamer. Reload to join again.", false); };
};
$("leave").onclick = () => { end(); say("You left."); again("Join again"); };
</script></body></html>`;

// The host page is what SprigCast's leaf shows on stream: just the guest's picture, nothing else, so a failed
// call never puts words on stream. SprigCast reads the call's state from GET /v1/rooms/<room> and says it there.
const HOST_PAGE = `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Guest</title>
<style>html, body { margin: 0; height: 100%; background: transparent; overflow: hidden; }
video { width: 100%; height: 100%; object-fit: contain; display: block; } /* the whole camera, never cropped (user 2026-12-15) */
body.two video { height: 50%; position: absolute; left: 0; }
body.two #guest { top: 0; }
body.two #screen { top: 50%; object-fit: contain; }
video[hidden] { visibility: hidden; display: block; }
body:not(.two) #screen { display: none; }</style></head>
<body><video id="guest" autoplay playsinline hidden></video><video id="screen" autoplay playsinline hidden></video>
<script>
${CALL}
const [room, key, parts] = location.hash.slice(1).split(".");
// ".2": Co-Stream's page, the guest's camera on the top half and their shared screen on the bottom half; SprigCast
// cuts two leaves from it. Otherwise the camera only (a shared screen is left out).
const two = parts === "2";
document.body.classList.toggle("two", two);
const video = document.getElementById("guest");
const screenVideo = document.getElementById("screen");
let peer = null, wait = 1000, screenId = "";
function hideAll() { video.hidden = true; screenVideo.hidden = true; }
function shown(stream) {
  const isScreen = !!screenId && stream.id === screenId;
  if (isScreen && !two) return;
  const where = isScreen ? screenVideo : video;
  if (where.srcObject !== stream) where.srcObject = stream;
  where.hidden = false;
  if (isScreen) {
    stream.getVideoTracks().forEach((t) => {
      t.onmute = () => { screenVideo.hidden = true; };
      t.onunmute = () => { screenVideo.hidden = false; };
      t.onended = () => { screenVideo.hidden = true; };
    });
  }
}
function tell(ws, state) { try { ws.send(JSON.stringify({ type: "state", state })); } catch (e) {} }
function open() {
  const ws = new WebSocket(socketUrl(room, "host"));
  const ping = setInterval(() => { if (ws.readyState === 1) ws.send("ping"); }, 30000);
  let over = false;
  ws.onopen = () => { wait = 1000; ws.send(JSON.stringify({ type: "key", key })); };
  ws.onmessage = async (m) => {
    if (m.data === "pong") return;
    const data = JSON.parse(m.data);
    if (data.type === "error" || data.type === "ended") { over = true; hideAll(); return; }
    if (data.type === "left") { if (peer) peer.stop(); peer = null; hideAll(); tell(ws, "left"); return; }
    if (data.type === "offer") screenId = String(data.screen || "");
    if (data.type === "ready") {
      if (peer) peer.stop();
      tell(ws, "connecting");
      const mine = call(ws, "host", (s) => {
        tell(ws, s);
        if (s === "failed") hideAll();
        if (s === "connected" || s === "failed") {
          // once the way has settled (connected) or at once (failed): what SprigCast's log says about this call
          setTimeout(async () => {
            if (peer === mine) try { ws.send(JSON.stringify({ type: "detail", detail: await howItWent(mine, s) })); } catch (e) {}
          }, s === "connected" ? 2000 : 0);
        }
      }, shown);
      peer = mine;
      return;
    }
    if (peer) await handle(peer, ws, data);
  };
  ws.onclose = () => { clearInterval(ping); if (!over) { setTimeout(open, wait); wait = Math.min(wait * 2, 30000); } };
}
open();
</script></body></html>`;

// Tests read these; Workers only allow handlers and classes as the module's own exports.
export function shared() {
  return { ROOM_LIFE_MS, PHONE_LIFE_MS, RENEW_MS, PHONE_GONE_WHY, IDLE_MS, GONE_MS, IDLE_WHY, REFUSED_WHY, STUN, MAX_MESSAGE, FAILED, TIPS, GUEST_PAGE,
           HOST_PAGE };
}
