// SprigCast's phone page: chat from every place you stream to, and answering it. Plain script, no build step.
// It talks to SprigCast's own API (ws://<this PC>:<port>/sprigcast, API 1) with its own paired key: the QR code in
// Tools → Phone Chat opens /phone#pair=123456, the page trades the code for a key once and keeps it here.
"use strict";

const KEY = "sprigcast.phone.key";
const PLATFORMS = { twitch: "Twitch", youtube: "YouTube", kick: "Kick" };
const KEEP = 200; // lines on screen
const $ = (id) => document.getElementById(id);
// Each platform's official logo (Simple Icons, CC0; app/platform_logos.py), drawn in its own colour.
const LOGOS = {
  twitch: "M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z",
  youtube: "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z",
  kick: "M1.333 0h8v5.333H12V2.667h2.667V0h8v8H20v2.667h-2.667v2.666H20V16h2.667v8h-8v-2.667H12v-2.666H9.333V24h-8Z",
};
function mark(platform) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "mark " + platform);
  svg.setAttribute("aria-hidden", "true");
  if (LOGOS[platform]) {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", LOGOS[platform]);
    svg.append(path);
  }
  return svg;
}

let socket = null;
let retry = 0;
let asked = 0;
let reading = {};
let sendTo = "all";
const waiting = new Map(); // request id -> what to do with its answer

// SHA-256 (a page on the home network isn't a "secure" one, so the browser's own isn't there) ------------------
function sha256(bytes) {
  const k = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98,
    0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
    0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8,
    0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
    0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819,
    0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
    0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
    0xc67178f2]);
  const h = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab,
    0x5be0cd19]);
  const length = bytes.length;
  const padded = new Uint8Array(((length + 9 + 63) >> 6) << 6);
  padded.set(bytes);
  padded[length] = 0x80;
  const bits = length * 8;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 8, Math.floor(bits / 0x100000000));
  view.setUint32(padded.length - 4, bits >>> 0);
  const w = new Uint32Array(64);
  const rotr = (x, n) => (x >>> n) | (x << (32 - n));
  for (let at = 0; at < padded.length; at += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(at + i * 4);
    for (let i = 16; i < 64; i++) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, hh] = h;
    for (let i = 0; i < 64; i++) {
      const t1 = (hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + k[i] + w[i]) >>> 0;
      const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
      hh = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
  }
  const out = new Uint8Array(32);
  const outView = new DataView(out.buffer);
  for (let i = 0; i < 8; i++) outView.setUint32(i * 4, h[i]);
  return out;
}

const utf8 = (text) => new TextEncoder().encode(text);
const b64 = (bytes) => btoa(String.fromCharCode(...bytes));
// The same answer obs-websocket asks for: base64(sha256(base64(sha256(key + salt)) + challenge)).
const answer = (key, salt, challenge) => b64(sha256(utf8(b64(sha256(utf8(key + salt))) + challenge)));

// Keeping the key (a private window may refuse) -------------------------------------------------------------
function savedKey() { try { return localStorage.getItem(KEY) || ""; } catch { return ""; } }
function keepKey(key) { try { key ? localStorage.setItem(KEY, key) : localStorage.removeItem(KEY); } catch { /* kept for this visit only */ } }
let key = savedKey();

let typedCode = "";

function pairCode() {
  const found = /(?:^|[#&])pair=(\d{6})/.exec(location.hash);
  return found ? found[1] : typedCode;
}

// The connection ------------------------------------------------------------------------------------------
function status(text, kind) {
  const el = $("status");
  el.textContent = text;
  el.className = "status" + (kind ? " " + kind : "");
}

function showPair(on) {
  $("pair").hidden = !on;
  $("say").hidden = on;
  $("chips").hidden = on;
  $("lines").hidden = on;
  if (on) $("live").hidden = true;
}

function connect() {
  const code = pairCode();
  if (!code && !key) {
    showPair(true);
    status("Not Paired", "bad");
    return;
  }
  status("Connecting");
  socket = new WebSocket(`ws://${location.host}/sprigcast`);
  socket.onmessage = (event) => receive(JSON.parse(event.data), code);
  socket.onclose = (event) => {
    socket = null;
    if (event.code === 4009 || event.code === 4011) { // the key was removed in Settings, or a wrong/old code
      keepKey(key = "");
      typedCode = "";
      history.replaceState(null, "", location.pathname);
      showPair(true);
      status(event.code === 4011 ? "Code Expired" : "Not Paired", "bad");
      return;
    }
    status("Reconnecting", "bad");
    setTimeout(connect, Math.min(15000, 1000 * 2 ** retry++));
  };
}

function ask(action, data, then) {
  if (!socket || socket.readyState !== WebSocket.OPEN) return false;
  const id = String(++asked);
  if (then) waiting.set(id, then);
  socket.send(JSON.stringify({ id, do: action, data: data || {} }));
  return true;
}

function receive(message, code) {
  if (message.hello) {
    const first = { api: 1, name: "Phone chat", events: ["chat", "stream.changed", "record.changed"] };
    if (code) first.pair = code;
    else if (message.hello.auth) first.auth = answer(key, message.hello.auth.salt, message.hello.auth.challenge);
    socket.send(JSON.stringify(first));
  } else if (message.paired) {
    keepKey(key = message.paired.key);
    typedCode = "";
    history.replaceState(null, "", location.pathname); // the code is used up: don't pair again on a reload
  } else if (message.welcome) {
    retry = 0;
    showPair(false);
    status("Connected", "ok");
    ask("chat.recent", {}, (result) => {
      clearLines();
      reading = result.reading || {};
      (result.lines || []).forEach(addLine);
      if (!(result.lines || []).length) emptyNote();
      fillMenu();
      fillChips();
      scrollDown(true);
    });
    ask("stream.status", {}, (result) => { onAir.live = result.on ? Date.now() - 1000 * (result.seconds || 0) : 0; showOnAir(); });
    ask("record.status", {}, (result) => { onAir.rec = !!result.on; showOnAir(); });
  } else if (message.event) {
    const data = message.data || {};
    if (message.event === "chat.received") addLine(data);
    else if (message.event === "chat.deleted") markGone((el) => el.dataset.platform === data.platform && el.dataset.id === data.id);
    else if (message.event === "chat.cleared") markGone((el) => el.dataset.platform === data.platform && (!data.userId || el.dataset.user === data.userId));
    else if (message.event === "stream.changed") { onAir.live = data.on ? Date.now() : 0; showOnAir(); }
    else if (message.event === "record.changed") { onAir.rec = !!data.on; showOnAir(); }
    else if (message.event === "app.closing") status("SprigCast Closed", "bad");
  } else if (message.id && waiting.has(message.id)) {
    const then = waiting.get(message.id);
    waiting.delete(message.id);
    if (message.ok) then(message.result || {});
    else then({ error: message.error || {} });
  }
}

// Live and recording (pink only for those) ------------------------------------------------------------------
const onAir = { live: 0, rec: false };
let clock = 0;

function showOnAir() {
  const pill = $("live");
  clearInterval(clock);
  if (onAir.live) {
    const tick = () => {
      const s = Math.max(0, Math.floor((Date.now() - onAir.live) / 1000));
      const two = (n) => String(n).padStart(2, "0");
      pill.textContent = `LIVE ${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
    };
    tick();
    clock = setInterval(tick, 1000);
    pill.className = "pill live";
  } else if (onAir.rec) {
    pill.textContent = "REC";
    pill.className = "pill rec";
  }
  pill.hidden = !onAir.live && !onAir.rec;
  $("status").hidden = !pill.hidden && $("status").classList.contains("ok");
}

// Showing one place's chat ------------------------------------------------------------------------------------
let only = "all";

function fillChips() {
  const chips = $("chips");
  chips.replaceChildren();
  for (const [id, name] of [["all", "All"], ...Object.entries(PLATFORMS)]) {
    if (id !== "all" && !reading[id]) continue;
    const b = document.createElement("button");
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", String(id === only));
    if (id !== "all") b.append(mark(id));
    b.append(document.createTextNode(name));
    b.onclick = () => {
      only = id;
      $("lines").className = "lines" + (id === "all" ? "" : " only-" + id);
      fillChips();
      scrollDown(true);
    };
    chips.append(b);
  }
}

// The lines --------------------------------------------------------------------------------------------------
function atBottom() {
  const list = $("lines");
  return list.scrollHeight - list.scrollTop - list.clientHeight < 40;
}

function scrollDown(force) {
  const list = $("lines");
  if (force || atBottom()) {
    list.scrollTop = list.scrollHeight;
    $("newer").hidden = true;
  } else {
    $("newer").hidden = false;
  }
}

function clearLines() { $("lines").replaceChildren(); }

function emptyNote() {
  const li = document.createElement("li");
  li.className = "empty";
  li.id = "empty";
  li.textContent = "Chat shows here as it comes in.";
  $("lines").append(li);
}

function addLine(line) {
  const list = $("lines");
  const stay = atBottom();
  $("empty")?.remove();
  const li = document.createElement("li");
  li.className = "line" + (line.notice ? " notice" : "") + (line.action ? " action" : "");
  li.dataset.platform = line.platform || "";
  li.dataset.id = line.id || "";
  li.dataset.user = line.userId || "";
  const logo = mark(PLATFORMS[line.platform] ? line.platform : "");
  const label = document.createElementNS("http://www.w3.org/2000/svg", "title");
  label.textContent = PLATFORMS[line.platform] || "";
  logo.append(label);
  const body = document.createElement("div");
  body.className = "body";
  if (line.notice && line.kind) {
    const kind = document.createElement("span");
    kind.className = "kind";
    kind.textContent = line.kind + (line.amountText ? " · " + line.amountText : "");
    body.append(kind);
  }
  for (const badge of line.badges || []) {
    const label = { broadcaster: "Host", moderator: "Mod", vip: "VIP" }[badge];
    if (!label) continue;
    const b = document.createElement("span");
    b.className = "badge";
    b.textContent = label;
    body.append(b);
  }
  if (line.user) {
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = line.user;
    if (/^#[0-9a-fA-F]{6}$/.test(line.color || "")) who.style.color = nameColor(line.color);
    body.append(who);
  }
  const text = document.createElement("span");
  text.className = "text";
  text.textContent = line.text || "";
  body.append(text);
  li.append(logo, body);
  list.append(li);
  while (list.children.length > KEEP) list.firstElementChild.remove();
  if (stay) scrollDown(true);
  else $("newer").hidden = false;
}

// A chatter's own name colour, deepened in Light until it reads on the pale card (faded text is never left faded)
const light = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : { matches: false };
function nameColor(hex) {
  if (!light.matches) return hex;
  let rgb = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const lum = (c) => c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; })
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  while (lum(rgb) > 0.16) rgb = rgb.map((v) => Math.round(v * 0.88)); // about 4.8:1 on the card
  return "#" + rgb.map((v) => v.toString(16).padStart(2, "0")).join("");
}

function markGone(match) {
  for (const el of $("lines").querySelectorAll(".line")) if (match(el)) el.classList.add("gone");
}

// Sending ----------------------------------------------------------------------------------------------------
function readable(platform) {
  const state = reading[platform] || "";
  return state && !state.startsWith("offline");
}

function fillMenu() {
  const menu = $("to-menu");
  menu.replaceChildren();
  const heading = document.createElement("div");
  heading.className = "heading";
  heading.textContent = "Send To";
  menu.append(heading);
  const choices = [["all", "All"], ...Object.entries(PLATFORMS)];
  for (const [id, name] of choices) {
    const b = document.createElement("button");
    b.type = "button";
    b.setAttribute("role", "menuitemradio");
    b.setAttribute("aria-checked", String(id === sendTo));
    b.className = id === sendTo ? "on" : "";
    b.append(mark(id), document.createTextNode(name));
    if (id !== "all" && !reading[id]) {
      b.disabled = true;
      const why = document.createElement("small");
      why.textContent = "Not Read";
      b.append(why);
    } else if (id !== "all" && !readable(id)) {
      const why = document.createElement("small");
      why.textContent = "Offline";
      b.append(why);
    }
    b.onclick = () => { pick(id, name); menu.hidden = true; };
    menu.append(b);
  }
}

function pick(id, name) {
  sendTo = id;
  $("to-mark").replaceChildren(...(id === "all" ? [] : [mark(id)]));
  $("to-name").textContent = name;
  fillMenu();
}

function setUp() {
  $("to").onclick = () => { fillMenu(); $("to-menu").hidden = !$("to-menu").hidden; };
  document.addEventListener("click", (event) => {
    if (!$("say").contains(event.target)) $("to-menu").hidden = true;
  });
  $("newer").onclick = () => scrollDown(true);
  $("lines").addEventListener("scroll", () => { if (atBottom()) $("newer").hidden = true; });
  $("say").onsubmit = (event) => {
    event.preventDefault();
    const text = $("text").value.trim();
    if (!text) return;
    $("send").disabled = true;
    const sent = ask("chat.send", { text, platform: sendTo }, (result) => {
      $("send").disabled = false;
      if (result.error) {
        status(result.error.message || "Not Sent", "bad");
        setTimeout(() => status("Connected", "ok"), 4000);
        return;
      }
      $("text").value = "";
    });
    if (!sent) $("send").disabled = false;
  };
  $("code-form").onsubmit = (event) => {
    event.preventDefault();
    const code = $("code").value.replace(/\D/g, "");
    if (code.length !== 6) { $("code").focus(); return; }
    typedCode = code;
    $("code").value = "";
    if (socket) socket.close();
    else connect();
  };
  connect();
}

setUp();
