"use strict";
// The SprigCast extension: Critter Dex, Walker and Leaderboards tabs, in the panel and behind the video button.
// Data comes from SprigCast through the SprigCast extension helper (worker/worker.js): once when it opens, then as
// Twitch's extension messages while the streamer is live. A tab shows only while its plugin is on in SprigCast.

const EBS = "https://extension.slothbloom.com";
const RARITIES = ["common", "uncommon", "rare", "guardian"];
const BOARDS = [
  ["critter_catch", "Critter Keepers", "caught"],
  ["fan_crown", "Fan Crown", "points"],
  ["roll_call", "Roll Call", "check-ins"],
  ["first_five", "First Five", "points"],
];

const state = { token: "", linked: false, snapshot: {}, journal: null, walker: null, village: [], tab: "", note: "" };

const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== false && value !== null && value !== undefined) node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
}

function has(mask, num) {
  try {
    return ((BigInt(`0x${mask || "0"}`) >> BigInt(num)) & 1n) === 1n;
  } catch {
    return false;
  }
}

function art(critter, glimmer = false) {
  return `critters/${critter.name.toLowerCase()}${glimmer ? "-glimmer" : ""}.webp`;
}

function tabsOn() {
  const on = new Set(state.snapshot.on || []);
  const tabs = [];
  if (on.has("critter_catch")) tabs.push(["dex", "Critter Dex"]);
  if (on.has("chat_walkers")) tabs.push(["walker", "Walker"]);
  if (BOARDS.some(([id]) => on.has(id))) tabs.push(["boards", "Leaderboards"]);
  return tabs;
}

async function ask(path, options = {}) {
  const response = await fetch(`${EBS}${path}`, {
    ...options, headers: { authorization: `Bearer ${state.token}`, "content-type": "application/json" },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || "Something went wrong. Try again in a minute.");
  return body;
}

async function load() {
  try {
    const body = await ask("/v1/state");
    state.snapshot = body.snapshot || {};
    state.journal = body.journal || null;
    state.walker = body.walker || null;
    state.note = "";
  } catch (error) {
    state.note = error.message;
  }
  draw();
}

function shareButton(why) {
  return el("div", { class: "share" },
    el("p", {}, why),
    el("button", { type: "button", class: "primary", onclick: () => window.Twitch.ext.actions.requestIdShare() },
       "Share My Twitch ID"));
}

function drawDex(view) {
  if (!state.linked) return view.append(shareButton("Share your Twitch ID to see the critters you caught."));
  const journal = state.journal || { v: "", g: "" };
  const caught = state.village.filter((c) => has(journal.v, c.num));
  view.append(el("p", { class: "lead" }, `${caught.length} of ${state.village.length} caught`,
    el("span", { class: "quiet" }, ` · ${RARITIES.map((r) => {
      const all = state.village.filter((c) => c.rarity === r);
      return `${all.filter((c) => has(journal.v, c.num)).length}/${all.length} ${r}`;
    }).join(" · ")}`)));
  const grid = el("ul", { class: "grid" });
  for (const critter of state.village) {
    const mine = has(journal.v, critter.num);
    const shiny = has(journal.g, critter.num);
    grid.append(el("li", { class: `cell ${mine ? "caught" : "unknown"} ${critter.rarity}`,
                           title: mine ? `#${critter.num} ${critter.name}` : `#${critter.num} ???` },
      el("img", { src: art(critter, shiny), alt: mine ? critter.name : "Not caught yet", loading: "lazy" }),
      el("span", {}, mine ? critter.name : `#${critter.num}`)));
  }
  view.append(grid);
}

async function pick(critter, glimmer) {
  state.note = "…";
  draw();
  try {
    await ask("/v1/pick", { method: "POST", body: JSON.stringify({ num: critter.num, glimmer }) });
    state.walker = { num: critter.num, glimmer };
    state.note = `You'll walk as ${critter.name}${glimmer ? " Glimmer" : ""} in a few seconds.`;
  } catch (error) {
    state.note = error.message;
  }
  draw();
}

function drawWalker(view) {
  if (!state.linked) return view.append(shareButton("Share your Twitch ID to pick the critter you walk as."));
  const journal = state.journal || { v: "", g: "" };
  const now = state.walker && state.village.find((c) => c.num === state.walker.num);
  view.append(el("p", { class: "lead" }, now ? `You walk as ${now.name}${state.walker.glimmer ? " Glimmer" : ""}.`
                                              : "Chat while the stream is live and you'll walk in."));
  const mine = state.village.filter((c) => has(journal.v, c.num));
  if (!mine.length) {
    view.append(el("p", { class: "quiet" }, "Catch critters in Critter Catch (!catch) to walk as them."));
    return;
  }
  const grid = el("ul", { class: "grid" });
  for (const critter of mine) {
    for (const glimmer of has(journal.g, critter.num) ? [false, true] : [false]) {
      const chosen = state.walker && state.walker.num === critter.num && state.walker.glimmer === glimmer;
      grid.append(el("li", { class: `cell caught ${critter.rarity}${chosen ? " chosen" : ""}` },
        el("button", { type: "button", "aria-pressed": chosen ? "true" : "false", onclick: () => pick(critter, glimmer) },
          el("img", { src: art(critter, glimmer), alt: "" }),
          el("span", {}, glimmer ? `${critter.name} ✦` : critter.name))));
    }
  }
  view.append(grid);
}

function drawBoards(view) {
  const on = new Set(state.snapshot.on || []);
  const boards = state.snapshot.boards || {};
  for (const [id, title, unit] of BOARDS) {
    if (!on.has(id)) continue;
    const board = boards[id] || {};
    const rows = board.rows || [];
    view.append(el("h2", {}, title, board.resets ? el("span", { class: "quiet" }, ` · starts again ${board.resets}`) : ""));
    if (!rows.length) {
      view.append(el("p", { class: "quiet" }, "Nobody yet this month."));
      continue;
    }
    view.append(el("ol", { class: "board" },
      rows.slice(0, 10).map(([name, value]) => el("li", {}, el("span", {}, name), el("b", {}, `${value} ${unit}`)))));
  }
}

function draw() {
  const tabs = tabsOn();
  if (!tabs.some(([id]) => id === state.tab)) state.tab = tabs.length ? tabs[0][0] : "";
  const nav = $("tabs");
  nav.replaceChildren(...tabs.map(([id, label]) => el("button", {
    type: "button", role: "tab", "aria-selected": id === state.tab ? "true" : "false",
    onclick: () => { state.tab = id; draw(); },
  }, label)));
  const view = $("view");
  view.replaceChildren();
  if (state.note) view.append(el("p", { class: "note" }, state.note));
  if (!tabs.length) {
    view.append(el("p", { class: "quiet" }, "Nothing to show yet. It fills in while the stream is live."));
  } else if (state.tab === "dex") drawDex(view);
  else if (state.tab === "walker") drawWalker(view);
  else drawBoards(view);
}

async function start() {
  try {
    state.village = await (await fetch("village.json")).json();
  } catch {
    state.village = [];
  }
  const open = $("open");
  if (open) {
    open.addEventListener("click", () => {
      const app = $("app");
      app.hidden = !app.hidden;
      open.setAttribute("aria-expanded", String(!app.hidden));
    });
  }
  window.Twitch.ext.onAuthorized((auth) => {
    const first = !state.token;
    state.token = auth.token;
    state.linked = Boolean(window.Twitch.ext.viewer.isLinked);
    if (first) load();
  });
  window.Twitch.ext.viewer.onChanged(() => {
    const linked = Boolean(window.Twitch.ext.viewer.isLinked);
    if (linked !== state.linked) {
      state.linked = linked;
      load();
    }
  });
  window.Twitch.ext.listen("broadcast", (_target, _type, message) => {
    try {
      state.snapshot = JSON.parse(message);
      draw();
    } catch {
      /* not one of ours */
    }
  });
}

start();
