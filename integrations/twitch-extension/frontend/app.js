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

// A titled card, as every area in SprigCast V1 groups its parts (never one flat surface)
function section(title, ...children) {
  return el("section", { class: "section" }, el("h2", {}, title), ...children);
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
  const tabs = [["home", "Home"]];
  // Most wanted first: what's happening on stream now, then what a viewer can do, then what they've collected
  if (on.has("break_guard") && state.snapshot.stream) tabs.push(["stream", "Stream"]);
  if (on.has("punishments") && state.snapshot.punish) tabs.push(["punish", "Punish"]);
  if (on.has("chat_walkers")) tabs.push(["walker", "Walker"]);
  if (on.has("critter_catch")) tabs.push(["dex", "Dex"]);
  if (BOARDS.some(([id]) => on.has(id))) tabs.push(["boards", "Boards"]);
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
  view.append(dexHero(journal));
  const grid = el("ul", { class: "grid" });
  for (const critter of state.village) {
    const mine = has(journal.v, critter.num);
    const shiny = has(journal.g, critter.num);
    grid.append(el("li", { class: `cell ${mine ? "caught" : "unknown"} ${critter.rarity}`,
                           title: mine ? `#${critter.num} ${critter.name}` : `#${critter.num} ???` },
      el("img", { src: art(critter, shiny), alt: mine ? critter.name : "Not caught yet", loading: "lazy" }),
      el("span", {}, mine ? critter.name : `#${critter.num}`)));
  }
  view.append(section("Field Journal", grid));
}

function dexHero(journal) {
  const caught = state.village.filter((c) => has(journal.v, c.num));
  const share = state.village.length ? caught.length / state.village.length : 0;
  return el("div", { class: "card hero" },
    el("b", { class: "big" }, `${caught.length}`, el("small", {}, ` of ${state.village.length} caught`)),
    el("div", { class: "bar" }, el("i", { style: `width:${Math.round(share * 100)}%` })),
    el("div", { class: "chips" }, RARITIES.map((r) => {
      const all = state.village.filter((c) => c.rarity === r);
      return el("span", { class: `chip ${r}` }, `${all.filter((c) => has(journal.v, c.num)).length}/${all.length} ${r}`);
    })));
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
  view.append(walkerHero());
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
  view.append(section("Pick Your Walker", grid));
}

function walkerHero() {
  const now = state.walker && state.village.find((c) => c.num === state.walker.num);
  return el("div", { class: "card hero" }, now
    ? el("div", { class: "walking" }, el("img", { src: art(now, state.walker.glimmer), alt: "" }),
         el("div", {}, el("small", { class: "quiet" }, "You walk as"),
            el("b", { class: "big" }, `${now.name}${state.walker.glimmer ? " ✦" : ""}`)))
    : el("b", {}, "Chat while the stream is live and you'll walk in."));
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
  view.append(section(title, boardList(rows, unit, 10),
    board.resets ? el("p", { class: "quiet small" }, `Starts again ${board.resets}`) : ""));
}

function boardList(rows, unit, most) {
  if (!rows.length) return el("p", { class: "quiet" }, "Nobody yet this month.");
  return el("ol", { class: "board" }, rows.slice(0, most).map(([name, value], i) => el("li", { class: i < 3 ? `top${i + 1}` : "" },
    el("i", { class: "rank" }, `${i + 1}`), el("span", {}, name),
    el("b", {}, `${Number(value).toLocaleString()}`, el("small", {}, ` ${unit}`)))));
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
  return el("div", { class: `card clock ${extra}` }, el("b", { class: "big" }, big),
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
  view.append(section("Spend Your Points", menu.length
    ? el("ul", { class: "menu" }, menu.map(([name, cost, kind]) => el("li", {},
        el("span", { class: "two" }, name, el("small", { class: "quiet" }, kind === "effect" ? "Screen effect" : "Exercise")),
        el("b", { class: "points" }, `${cost.toLocaleString()}`))))
    : el("p", { class: "quiet" }, "Nothing to buy yet."),
    menu.length ? el("p", { class: "quiet small" }, "Redeem with channel points under the chat.") : ""));
  const owed = p.owed || [];
  view.append(section(`Owed · ${owed.length}`, owed.length
    ? el("ul", { class: "menu" }, owed.map(([reps, name, viewer]) => el("li", {}, el("span", {}, `${reps} ${name}`),
                                                                       el("small", { class: "quiet" }, viewer))))
    : el("p", { class: "quiet" }, "All paid up.")));
  const month = p.month || [];
  if (month.length) {
    view.append(section("This Month", el("ul", { class: "menu" }, month.map(([name, reps]) => el("li", {},
      el("span", {}, name), el("b", {}, `${reps}`))))));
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
    view.append(section(`Raid Suggestions · ${picks.length}`,
      picks.length ? el("ul", { class: "menu" }, picks.map((name) => el("li", {}, el("span", {}, name)))) : "",
      el("p", { class: "quiet small" }, "Redeem ", el("b", {}, "Suggest a raid"), " ",
         el("b", { class: "points" }, `${st.pick_cost.toLocaleString()}`),
         " under the chat and type a channel. At the end, the stream raids whoever's live with the fewest viewers.")));
  }
}

// Home: a snippet from each tab; tapping one opens that tab
function snippet(tab, title, ...children) {
  return el("button", { type: "button", class: "section snippet", onclick: () => { state.tab = tab; draw(); } },
    el("h2", {}, title, el("span", { class: "more" }, "›")), ...children);
}

function drawHome(view, tabs) {
  const has_ = new Set(tabs.map(([id]) => id));
  const st = state.snapshot.stream || {};
  const p = state.snapshot.punish || {};
  if (has_.has("stream")) {
    const parts = [];
    if (st.break_until) parts.push(el("b", { class: "big" }, ticking("Back in ", st.break_until)));
    else if (st.next_break) parts.push(el("b", { class: "big" }, ticking("Break in ", st.next_break)));
    if (st.step) parts.push(el("b", { class: "big" }, st.raid ? `Next stop: ${st.raid}` : STEPS[st.step] || "Wrapping up"));
    else if (st.end_at) parts.push(el("span", { class: "quiet" }, ticking("Ending in ", st.end_at)));
    if (parts.length) view.append(snippet("stream", "Stream", ...parts));
  }
  if (has_.has("punish") && (p.now || (p.owed || []).length)) {
    view.append(snippet("punish", "Punishments",
      p.now ? el("b", { class: "big" }, p.now.phase === "grace" && p.now.at
        ? ticking(`${p.now.reps} ${p.now.name} in `, p.now.at) : `${p.now.reps} ${p.now.name} now!`) : "",
      el("span", { class: "quiet" }, `${(p.owed || []).length} owed`)));
  }
  if (has_.has("walker") && state.walker) {
    const now = state.village.find((c) => c.num === state.walker.num);
    if (now) {
      view.append(snippet("walker", "Your Walker", el("div", { class: "walking" },
        el("img", { src: art(now, state.walker.glimmer), alt: "" }),
        el("b", { class: "big" }, `${now.name}${state.walker.glimmer ? " ✦" : ""}`))));
    }
  }
  if (has_.has("dex") && state.linked && state.journal) {
    const caught = state.village.filter((c) => has(state.journal.v, c.num)).length;
    view.append(snippet("dex", "Your Dex", el("b", { class: "big" }, `${caught}`,
      el("small", {}, ` of ${state.village.length} caught`)),
      el("div", { class: "bar" }, el("i", { style: `width:${Math.round(100 * caught / Math.max(1, state.village.length))}%` }))));
  }
  if (has_.has("boards")) {
    const on = new Set(state.snapshot.on || []);
    const boards = state.snapshot.boards || {};
    for (const [id, title, unit] of BOARDS) {
      const rows = (boards[id] || {}).rows || [];
      if (!on.has(id) || !rows.length) continue;
      view.append(el("button", { type: "button", class: "section snippet",
                                 onclick: () => { state.tab = "boards"; state.board = id; draw(); } },
        el("h2", {}, title, el("span", { class: "more" }, "›")), boardList(rows, unit, 3)));
    }
  }
  if (!state.linked && (has_.has("dex") || has_.has("walker"))) {
    view.append(shareButton("Share your Twitch ID to see your Dex and pick your walker."));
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
  if (tabs.length === 1) {
    view.append(el("p", { class: "quiet" }, "Nothing to show yet. It fills in while the stream is live."));
  } else if (state.tab === "home") drawHome(view, tabs);
  else if (state.tab === "dex") drawDex(view);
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
