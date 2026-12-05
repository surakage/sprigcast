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

const state = { token: "", linked: false, snapshot: {}, journal: null, walker: null, village: [], tab: "", board: "",
                note: "" };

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
  if (on.has("critter_catch")) tabs.push(["dex", "Dex"]);
  if (on.has("chat_walkers")) tabs.push(["walker", "Walker"]);
  if (BOARDS.some(([id]) => on.has(id))) tabs.push(["boards", "Boards"]);
  if (on.has("punishments") && state.snapshot.punish) tabs.push(["punish", "Punish"]);
  if (on.has("break_guard") && state.snapshot.stream) tabs.push(["stream", "Stream"]);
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
  const shown = BOARDS.filter(([id]) => on.has(id));
  if (!shown.some(([id]) => id === state.board)) state.board = shown.length ? shown[0][0] : "";
  view.append(el("nav", { class: "subtabs", role: "tablist" }, shown.map(([id, title]) => el("button", {
    type: "button", role: "tab", "aria-selected": id === state.board ? "true" : "false",
    onclick: () => { state.board = id; draw(); },
  }, title))));
  const [, title, unit] = shown.find(([id]) => id === state.board) || [];
  if (!title) return;
  const board = boards[state.board] || {};
  const rows = board.rows || [];
  view.append(el("h2", {}, title, board.resets ? el("span", { class: "quiet" }, ` · starts again ${board.resets}`) : ""));
  if (!rows.length) {
    view.append(el("p", { class: "quiet" }, "Nobody yet this month."));
    return;
  }
  view.append(el("ol", { class: "board" },
    rows.slice(0, 10).map(([name, value]) => el("li", {}, el("span", {}, name), el("b", {}, `${Number(value).toLocaleString()} ${unit}`)))));
}

// "4:05" or "1:02:03": seconds until a Unix time (seconds), never below 0
function until(at) {
  const left = Math.max(0, Math.round(at - Date.now() / 1000));
  const h = Math.floor(left / 3600), m = Math.floor((left % 3600) / 60), s = left % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}

// A countdown that ticks by itself: "Break in 4:05" (only its own text changes, so taps are never lost)
function ticking(before, at, after = "") {
  return el("span", { "data-at": at, "data-before": before, "data-after": after }, `${before}${until(at)}${after}`);
}

function card(big, small, extra = "") {
  return el("div", { class: `card ${extra}` }, el("b", { class: "big" }, big),
            small ? el("span", { class: "quiet" }, small) : "");
}

function drawPunish(view) {
  const p = state.snapshot.punish || {};
  if (p.now) {
    const what = `${p.now.reps} ${p.now.name}`;
    view.append(p.now.phase === "grace" && p.now.at
      ? card(ticking(`${what} in `, p.now.at), `from ${p.now.viewer}`, "live")
      : card(`${what} now!`, `from ${p.now.viewer}`, "live"));
  }
  const menu = p.menu || [];
  view.append(el("h2", {}, "Spend Your Points"));
  if (!menu.length) view.append(el("p", { class: "quiet" }, "Nothing to buy yet."));
  else {
    view.append(el("ul", { class: "menu" }, menu.map(([name, cost, kind]) => el("li", {},
      el("span", {}, name, el("small", { class: "quiet" }, kind === "effect" ? " · screen effect" : " · exercise")),
      el("b", {}, `${cost.toLocaleString()} pts`)))));
    view.append(el("p", { class: "quiet small" }, "Redeem them with channel points under the chat."));
  }
  const owed = p.owed || [];
  view.append(el("h2", {}, "Owed", el("span", { class: "quiet" }, ` · ${owed.length}`)));
  view.append(owed.length
    ? el("ol", { class: "board" }, owed.map(([reps, name, viewer]) => el("li", {}, el("span", {}, `${reps} ${name}`),
                                                                         el("small", { class: "quiet" }, viewer))))
    : el("p", { class: "quiet" }, "All paid up."));
  const month = p.month || [];
  if (month.length) {
    view.append(el("h2", {}, "This Month"));
    view.append(el("ul", { class: "menu" }, month.map(([name, reps]) => el("li", {}, el("span", {}, name),
                                                                            el("b", {}, `${reps}`)))));
  }
}

const STEPS = { starting: "Wrapping up", ad: "One last ad, then the raid", wait: "Wrapping up", raid: "Raiding soon",
                offline: "Signing off" };

function drawStream(view) {
  const st = state.snapshot.stream || {};
  if (st.break_until) view.append(card(ticking("Back in ", st.break_until), "On a break. Grab a snack!", "live"));
  else if (st.next_break) view.append(card(ticking("Break in ", st.next_break), "The next break"));
  if (st.step) view.append(card(STEPS[st.step] || "Wrapping up", st.raid ? `Next stop: ${st.raid}` : "", "live"));
  else if (st.end_at) view.append(card(ticking("Ending in ", st.end_at), "Thanks for hanging out"));
  if (!st.break_until && !st.next_break && !st.end_at && !st.step) {
    view.append(el("p", { class: "quiet" }, "No breaks or end time set for this stream."));
  }
  if (st.pick_cost) {
    const picks = st.picks || [];
    view.append(el("h2", {}, "Raid Suggestions", el("span", { class: "quiet" }, ` · ${picks.length}`)));
    view.append(el("p", { class: "quiet small" },
      `Redeem "Suggest a raid" (${st.pick_cost.toLocaleString()} pts) under the chat and type a channel. ` +
      "At the end, the stream raids whoever's live with the fewest viewers."));
    if (picks.length) view.append(el("ul", { class: "menu" }, picks.map((name) => el("li", {}, el("span", {}, name)))));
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
  else if (state.tab === "punish") drawPunish(view);
  else if (state.tab === "stream") drawStream(view);
  else drawBoards(view);
}

// The countdowns tick on their own between SprigCast's updates.
setInterval(() => {
  for (const node of document.querySelectorAll("[data-at]")) {
    node.textContent = `${node.dataset.before}${until(Number(node.dataset.at))}${node.dataset.after}`;
  }
}, 1000);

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
