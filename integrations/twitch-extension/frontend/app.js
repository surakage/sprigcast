"use strict";
// The SprigCast extension: Play (the Catch button, Acorn Toss, Word Bloom, Critter Bingo, Canopy Quiz), Spend (Requests, Critter
// Memes), Critter Dex, Walker, Commands, Leaderboards and Quotes tabs, and Next Stream on Home (offline too), in the panel, the component, the Twitch app (mobile.html) and behind the video
// button. Data comes from SprigCast through the SprigCast extension helper (worker/worker.js): once when it opens,
// then as Twitch's extension messages while the streamer is live. A tab shows only while its plugin is on in
// SprigCast (Commands: while the streamer's Chat Bot has commands viewers can use; the Chat Bot's points board:
// while its points are on; its levels: while they are). The viewer's own points, level and the commands come with the first load,
// and again when the viewer opens them a minute or more later.

const EBS = "https://extension.slothbloom.com";
const RARITIES = ["common", "uncommon", "rare", "guardian"];
const POINT_BOARDS = new Set(["picture_peek", "letter_race", "pond_cast"]);  // counted in the streamer's own points
const BOARDS = [
  ["critter_catch", "Critter Keepers", "caught"],
  ["fan_crown", "Fan Crown", "points"],
  ["roll_call", "Roll Call", "check-ins"],
  ["first_five", "First Five", "points"],
  ["word_bloom", "Word Bloom", "letters"],
  ["canopy_quiz", "Canopy Quiz", "points"],
  ["picture_peek", "Picture Peek", "points"],
  ["letter_race", "Letter Race", "points"],
  ["pond_cast", "Pond Cast", "points"],
  ["tier_vote", "Tier Vote", "matches"],
  ["chat_walkers", "Walker Wins", "wins"],  // Chat Walkers: duels, royales, team battles and cups won this month
  ["chat_games", "Biggest Wins", "points"],  // the points games' biggest win this month, in the streamer's points
  ["chat_points", "Chat Points", "points"],  // the Chat Bot's: its title and unit are the streamer's own name for them
  ["levels", "Levels", "level"],  // the Chat Bot's: [name, level], and the titles with the level that gives each
];
const STALE_MS = 60 * 1000;  // the viewer's own points and the commands are asked for again after this, when opened

const state = { token: "", linked: false, snapshot: {}, journal: null, walker: null, village: [], tab: "", board: "",
                note: "", commands: [], points: null, level: null, loadedAt: 0, schedule: null, requests: [], throws: [],
                memes: null, quotes: [], play: "", spend: "", item: "", meme: "", bitsOn: false, products: {},
                productsAsked: false, pending: null, pay: "", saved: false, acorn: null, many: 1, fromPouch: "",
                pictures: {}, picturesAsked: "", opened: {}, nav: "play", page: "", throwOpen: "", payWith: "", throwGroup: "", basket: "", memePictures: {}, memeMood: "random", memeFind: "",
                memeCredit: true,
                message: "" };

const $ = (id) => document.getElementById(id);

// A choice kept between visits (points or Bits), where the browser allows it
// Big numbers show short (user 2026-12-27): 98,765,432 shows as 98.7M; the exact number is still what is charged and kept.
const SHORT = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1, roundingMode: "trunc" });
function num(n) { n = Number(n) || 0; return Math.abs(n) >= 100000 ? SHORT.format(n) : n.toLocaleString(); }
function keep(key, value) {
  try { window.localStorage.setItem(`sprigcast-${key}`, value); } catch (error) { /* (blocked: kept for this visit only) */ }
}
function kept(key) {
  try { return window.localStorage.getItem(`sprigcast-${key}`) || ""; } catch (error) { return ""; }
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "html") node.innerHTML = value;  // (only ever our own fixed drawings, never anything typed)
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

// A critter's picture. Pointed at, touched or reached with the keyboard it comes alive (a small moving picture, only
// loaded then); `always` for the one you walk as. Still for anyone who asked their device for less motion.
const CALM = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function portrait(critter, glimmer, attrs = {}, always = false) {
  const still = art(critter, glimmer);
  const image = el("img", { src: still, ...attrs });
  if (always) image.dataset.always = "1";  // moves while shown (not only under the pointer)
  if (!CALM && always && (document.hidden || panelHidden)) image.classList.add("resting");
  else if (!CALM && always) comeAlive(image, true);
  return image;
}

function comeAlive(image, on) {
  const src = image.getAttribute("src").replace(/(-alive)?\.webp$/, on && !CALM ? "-alive.webp" : ".webp");
  if (src !== image.getAttribute("src")) image.setAttribute("src", src);
  image.classList.toggle("alive", on && !CALM);
  image.onerror = on ? () => comeAlive(image, false) : null;
}

// A hidden panel (tab in the background, panel closed) loads no moving pictures: those showing go still, and wake
// again when it's back (user 2026-12-23 "make sure its light weight")
function restAll(hidden) {
  for (const image of document.querySelectorAll(hidden ? "img.alive" : "img.resting")) {
    const always = image.dataset.always === "1";  // a hover cell just goes still and waits for the pointer
    image.classList.toggle("resting", hidden && always);
    comeAlive(image, !hidden && always);
  }
}
let panelHidden = false;
document.addEventListener("visibilitychange", () => restAll(document.hidden || panelHidden));

function wakes(cell) {
  const image = cell.querySelector("img");
  for (const [event, on] of [["pointerenter", true], ["focusin", true], ["pointerleave", false], ["focusout", false]]) {
    cell.addEventListener(event, () => comeAlive(image, on));
  }
  return cell;
}

async function ask(path, options = {}) {
  const response = await fetch(`${EBS}${path}`, {
    ...options, headers: { authorization: `Bearer ${state.token}`, "content-type": "application/json" },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || "Something went wrong. Try again in a minute.");
  return body;
}

async function load(keepNote = false) {
  try {
    const body = await ask("/v1/state");
    state.snapshot = body.snapshot || {};
    state.journal = body.journal || null;
    state.walker = body.walker || null;
    state.partner = body.partner || null;  // Starter Critters: the critter that walks with them, and its level
    state.commands = Array.isArray(body.commands) ? body.commands : [];
    state.points = body.points || null;
    state.level = body.level || null;
    state.quiz = body.quiz || null;  // Canopy Quiz: the viewer's own place this game and this month
    state.schedule = body.schedule || null;
    state.requests = Array.isArray(body.requests) ? body.requests : [];
    state.throws = Array.isArray(body.throws) ? body.throws : [];
    state.memes = body.memes && Array.isArray(body.memes.pics) ? body.memes : null;  // pics: the streamer's own; critters: all of ours
    state.quotes = Array.isArray(body.quotes) ? body.quotes : [];
    state.acorn = body.acorn || null;
    state.pond = body.pond || null;  // the viewer's own fish Dex (Pond Cast)
    state.saved = pouchOf("basket") > 0;
    state.away = body.away === true;  // the streamer's SprigCast isn't reaching the helper: nothing sent would play
    watchFight();
    loadPictures();
    state.loadedAt = Date.now();
    if (!keepNote) state.note = "";
  } catch (error) {
    state.note = error.message;
  }
  draw();
}

// (user 2026-12-23 "why is there nothing for tomato") small pictures of the streamer's own throwables, asked for
// once, and again only when one shows up that isn't here yet
async function loadPictures() {
  // (Critter Memes) the streamer's own meme pictures come in the same answer, under "memes"
  const wanted = state.throws.map(([id]) => id).filter((id) => id.startsWith("my:"));
  const memesWanted = ((state.memes && state.memes.pics) || []).map(([id]) => id).filter((id) => id.startsWith("my:"));
  const missing = [...wanted.filter((id) => !(id in state.pictures)).map((id) => `t${id}`),
                   ...memesWanted.filter((id) => !(id in state.memePictures)).map((id) => `m${id}`)].sort().join("|");
  if (!missing || missing === state.picturesAsked) return;
  state.picturesAsked = missing;
  try {
    const body = await ask("/v1/pictures");
    for (const id of wanted) state.pictures[id] = "";
    for (const id of memesWanted) state.memePictures[id] = "";
    for (const [key, into] of [["throws", state.pictures], ["memes", state.memePictures]]) {
      for (const [id, url] of Object.entries((body && body[key]) || {})) {
        if (/^data:image\/(webp|png|jpeg);base64,/.test(url)) into[id] = url;
      }
    }
    draw();
  } catch {
    // the stand-in picture stays
  }
}

// The viewer's own points and the commands change while they watch: asked for again when opened, at most once a
// minute (the boards themselves come with every update)
function freshen() {
  if (state.token && Date.now() - state.loadedAt >= STALE_MS) {
    state.loadedAt = Date.now();
    load();
  }
}

function openTab(tab, board) {
  if (board) state.board = board;
  if (tab !== "throw") state.throwOpen = "";  // (a thing's own page closes with Acorn Toss)
  state.shopOpen = "";
  state.bagOpen = "";
  state.faceOpen = "";
  state.voiceOpen = "";
  if (tab === "spend") tab = "play";  // (the old Shop group is inside Play now)
  if (tab === "boards") tab = "rank";  // (the boards are the Ranks tab itself)
  if (NAVS.some(([id]) => id === tab)) {
    state.nav = tab;
    state.page = "";
  } else {
    state.nav = navOf(tab) || state.nav;
    state.page = tab;
  }
  state.tab = state.page || state.nav;
  if (["commands", "quotes", "throw", "requests", "memes", "bag", "pouch"].includes(state.page) || ["play", "me"].includes(state.nav)
      || (state.page === "boards" && ["chat_points", "levels"].includes(state.board))) freshen();
  const view = $("view");
  if (view) view.scrollTop = 0;
  draw();
}

// Asks Twitch for the viewer's ID, and says so: where Twitch opens nothing (some phones), the tap still answers
function askShare() {
  state.note = "This needs your Twitch ID shared with the extension. Twitch should ask you now. If nothing opens, manage the extension's permissions from its menu on Twitch.";
  draw();
  window.Twitch.ext.actions.requestIdShare();
}

function shareButton(why) {
  return el("div", { class: "share" },
    el("p", {}, why),
    el("button", { type: "button", class: "primary", onclick: askShare }, "Share My Twitch ID"));
}

// The Field Journal's pages (journal.json, packed from SprigCast's own critter data): read the first time the Dex opens
function loadJournal() {
  if (state.pages || state.pagesAsked) return;
  state.pagesAsked = true;
  fetch("journal.json").then((r) => r.json()).then((pages) => { state.pages = pages || {}; if (state.dexOpen) draw(); })
    .catch(() => { state.pages = {}; });
}

function typeBadge(name) {
  return el("span", { class: "type" }, el("img", { src: `types/${name.toLowerCase()}.svg`, alt: "" }), name);
}

const MOVE_KINDS = { strike: "Strike", guard: "Guard", boost: "Power Up", swift: "Speed Up", heal: "Heal", weaken: "Weaken" };
const STAT_NAMES = ["Health", "Power", "Guard", "Speed"];
const STAT_MOST = 150;  // a stat bar is full here (the strongest Guardian's best is 140)

// One caught critter's page: its entry, types and matchups, facts, base stats and the moves it learns
function critterPage(critter, shiny) {
  const page = ((state.pages || {}).critters || {})[critter.num];
  const head = el("div", { class: "fish-card" }, portrait(critter, shiny, { alt: critter.name }, true),
    el("div", {}, el("div", { class: "chips" }, el("span", { class: "chip" }, `No. ${critter.num}`),
        el("span", { class: `chip ${critter.rarity}` }, critter.rarity), shiny ? el("span", { class: "chip" }, "Glimmer ✦") : ""),
      page ? el("div", { class: "types" }, page.t.map(typeBadge)) : "",
      page && page.facts.length ? el("p", { class: "small species" }, page.facts[0]) : ""));
  if (!page) return section(critter.name, head);
  const facts = page.facts.length ? [["Height", `${page.facts[1]} cm`], ["Weight", `${page.facts[2]} kg`], ["Home", page.facts[3]],
                                     ["Favorite Snack", page.facts[4]]] : [];
  const matchups = [["Strong Against", page.strong], ["Weak To", page.weak], ["Even With", page.even]].filter(([, list]) => list.length);
  const moves = (state.pages.moves || {});
  return [section(critter.name, head, el("p", { class: "entry" }, page.entry),
      facts.length ? el("ul", { class: "menu facts two" }, facts.map(([label, text]) =>
        el("li", {}, el("small", { class: "quiet" }, label), el("span", {}, text)))) : ""),
    section("Types", el("ul", { class: "menu facts" }, matchups.map(([label, list]) =>
      el("li", {}, el("small", { class: "quiet" }, label), el("div", { class: "types" }, list.map(typeBadge)))))),
    page.stats.length ? section("Stats", el("ul", { class: "stats" }, page.stats.map((value, i) =>
      el("li", {}, el("span", {}, STAT_NAMES[i]), el("div", { class: "bar" },
        el("i", { style: `width:${Math.min(100, Math.round((value / STAT_MOST) * 100))}%` })), el("b", {}, `${value}`)))),
      el("p", { class: "quiet small" }, "At its start. They grow with its level.")) : "",
    page.moves.length ? section("Moves", el("ul", { class: "menu moves" }, page.moves.map(([level, name]) => {
      const [type, kind, power, about] = moves[name] || ["Plain", "strike", 0, ""];
      return el("li", {}, el("small", { class: "level" }, `Lv ${level}`),
        el("span", {}, name, el("small", { class: "quiet" }, about)),
        el("span", { class: "move-kind" }, type === "Plain" ? el("i", {}) : el("img", { src: `types/${type.toLowerCase()}.svg`, alt: type, title: type }),
          el("small", {}, kind === "strike" ? `${MOVE_KINDS.strike} ${power}` : MOVE_KINDS[kind] || kind)));
    })), el("p", { class: "quiet small" }, "A partner uses four of these at a time. Swap them on its card under You, Walker.")) : "",
    /^[a-z]+$/i.test(critter.name) ? guideLink(`/${critter.name.toLowerCase()}`, `More About ${critter.name}`) : ""];
}

function drawDex(view) {
  if (!state.linked) return view.append(shareButton("Share your Twitch ID to see the critters you caught."));
  loadJournal();
  const journal = state.journal || { v: "", g: "" };
  view.append(dexHero(journal));
  const open = state.dexOpen && state.village.find((c) => c.num === state.dexOpen && has(journal.v, c.num));
  if (open) view.append(...[critterPage(open, has(journal.g, open.num))].flat().filter(Boolean));
  const grid = el("ul", { class: "grid" });
  for (const critter of state.village) {
    const mine = has(journal.v, critter.num);
    const shiny = has(journal.g, critter.num);
    const cell = el("li", { class: `cell ${mine ? "caught" : "unknown"} ${critter.rarity}${open === critter ? " chosen" : ""}`,
                            title: mine ? `#${critter.num} ${critter.name}` : `#${critter.num} ???` });
    if (mine) {
      cell.append(el("button", { type: "button", "aria-pressed": open === critter ? "true" : "false",
        onclick: () => { state.dexOpen = state.dexOpen === critter.num ? 0 : critter.num; draw(); document.getElementById("view").scrollTop = 0; } },
        portrait(critter, shiny, { alt: critter.name, loading: "lazy" }), el("span", {}, critter.name)));
      wakes(cell);
    } else {
      cell.append(portrait(critter, shiny, { alt: "Not caught yet", loading: "lazy" }), el("span", {}, `#${critter.num}`));
    }
    grid.append(cell);
  }
  view.append(section("Field Journal", GUIDE_URL ? guideLink() : "", grid,
    el("p", { class: "quiet small" }, "Tap a critter you caught to read its page.")));
}

// The Critter Guide on our website (user 2026-12-25: "link the site to a command and extension"). Twitch's rules for
// a link that leaves Twitch: it says so (4.6.2), and opens in a new tab (in the phone app, Twitch's own browser).
const GUIDE_URL = "https://sprigcast.slothbloom.com/critters";
const GUIDE_HOST = GUIDE_URL ? new URL(GUIDE_URL).host : "";

function guideLink(path = "", words = "Open The Critter Guide") {
  return el("div", { class: "off-site" },
    el("a", { class: "pill", href: GUIDE_URL + path, target: "_blank", rel: "noopener noreferrer" }, `${words} ↗`),
    el("small", { class: "quiet" }, `Leaves Twitch: opens ${GUIDE_HOST} in a new tab.`));
}

// Pond Cast's Dex (user 2026-12-24: "allow viewers to view there dex in the twitch extension"): the viewer's own
// catches. The list of fish and their small pictures come with the extension (fish.json, fish/<number>.webp), read
// the first time this page opens; a picture loads only when its row is on screen. Other viewers' are by chat command.
const FISH_TYPES = { fish: "Fish", crustacean: "Crustacean", shellfish: "Shellfish", ray: "Ray", shark: "Shark", squid: "Squid" };
const FISH_GRADES = [[1.25, "Trophy"], [1.1, "Memorable"], [0.95, "Quality"], [0.8, "Keeper"], [0, "Small"]];

function loadFish() {
  if (state.fish || state.fishAsked) return;
  state.fishAsked = true;
  fetch("fish.json").then((r) => r.json()).then((rows) => { state.fish = Array.isArray(rows) ? rows : []; draw(); })
    .catch(() => { state.fish = []; draw(); });
  fetch("fish-facts.json").then((r) => r.json()).then((facts) => { state.fishFacts = facts || {}; if (state.fishOpen) draw(); })
    .catch(() => {});
}

function fishPicture(number, name, mine) {
  const image = el("img", { src: `fish/${number}.webp`, alt: mine ? name : "Not caught yet", loading: "lazy" });
  image.addEventListener("error", () => image.replaceWith(el("b", { class: "no-picture" }, `#${number}`)));
  return image;
}

function fishGrade(row, cm) {
  const share = cm / (row[5] || 1);
  return FISH_GRADES.find(([least]) => share >= least)[1];
}

function drawFish(view) {
  // (only the cast here: bait and the Bits for the whole pond have their own page under Shop)
  drawBoosts(view, "pond_cast", ((state.snapshot.pond || {}).boosts || []).filter((row) => Number.isInteger(row[3])));
  if (!state.linked) return view.append(shareButton("Share your Twitch ID to see the fish you caught."));
  loadFish();
  if (!state.fish) return view.append(el("p", { class: "quiet" }, "Opening your Dex…"));
  const mine = state.pond || { v: "", n: 0, best: [] };
  const all = state.fish.length;
  const caught = state.fish.filter(([n]) => has(mine.v, n - 1));
  const best = mine.best && mine.best.length === 2 && state.fish.find(([n]) => n === mine.best[0]);
  view.append(el("div", { class: "card hero" },
    el("div", { class: "walking" }, best ? fishPicture(best[0], best[1], true) : "",
      el("div", {}, el("b", { class: "big" }, `${caught.length}`, el("small", {}, ` of ${all} caught`)),
        best ? el("small", { class: "title" }, `Longest: ${best[1]}, ${mine.best[1]} cm · ${fishGrade(best, mine.best[1])}`) : "")),
    el("div", { class: "bar" }, el("i", { style: `width:${all ? Math.round((caught.length / all) * 100) : 0}%` }))));
  const open = state.fishOpen && state.fish.find(([n]) => n === state.fishOpen && has(mine.v, n - 1));
  if (open) {
    const [n, name, type, rarity, real] = open;
    const facts = (state.fishFacts || {})[n] || [];
    view.append(section(name, el("div", { class: "fish-card" }, fishPicture(n, name, true),
      el("div", {}, el("div", { class: "chips" }, el("span", { class: "chip" }, `No. ${n}`),
          el("span", { class: `chip ${rarity}` }, rarity), el("span", { class: "chip" }, FISH_TYPES[type] || "Fish")),
        facts[0] ? el("p", { class: "small species" }, facts[0]) : "",
        real ? "" : el("p", { class: "quiet small" }, "A Pond Cast original."))),
      facts.length ? el("ul", { class: "menu facts" },
        [["Lives", facts[1]], ["Eats", facts[2]], ["Did You Know", facts[3]]].filter(([, text]) => text).map(([label, text]) =>
          el("li", {}, el("small", { class: "quiet" }, label), el("span", {}, text)))) : ""));
  }
  const grid = el("ul", { class: "grid" });
  for (const [n, name, , rarity] of state.fish) {
    const have = has(mine.v, n - 1);
    const cell = el("li", { class: `cell ${have ? "caught" : "unknown"} ${rarity}${state.fishOpen === n && have ? " chosen" : ""}`,
                            title: have ? `No. ${n} ${name}` : `No. ${n} ???` });
    if (have) {
      cell.append(el("button", { type: "button", "aria-pressed": state.fishOpen === n ? "true" : "false",
        onclick: () => { state.fishOpen = state.fishOpen === n ? 0 : n; draw(); document.getElementById("view").scrollTop = 0; } },
        fishPicture(n, name, true), el("span", {}, name)));
    } else {
      cell.append(fishPicture(n, name, false), el("span", {}, `#${n}`));
    }
    grid.append(cell);
  }
  view.append(section("Fishing Book", grid, el("p", { class: "quiet small" }, "Tap a fish you caught to read about it. See someone else's with !dex @name in chat.")));
}

// The Field Journal's star: the rarest critter the viewer has (a Glimmer first), moving while the panel shows
function dexStar(caught, journal) {
  const order = { guardian: 0, rare: 1, uncommon: 2, common: 3 };
  const best = [...caught].sort((a, b) => (has(journal.g, b.num) - has(journal.g, a.num))
    || (order[a.rarity] ?? 9) - (order[b.rarity] ?? 9) || a.num - b.num)[0];
  return best ? portrait(best, has(journal.g, best.num), { alt: best.name, class: "star" }, true) : "";
}

function dexHero(journal) {
  const caught = state.village.filter((c) => has(journal.v, c.num));
  const share = state.village.length ? caught.length / state.village.length : 0;
  return el("div", { class: "card hero" },
    el("div", { class: "walking" }, dexStar(caught, journal),
       el("div", {}, el("b", { class: "big" }, `${caught.length}`, el("small", {}, ` of ${state.village.length} caught`)),
          journal.title ? el("small", { class: "title" }, journal.title) : "")),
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
  // Starter Critters (user 2026-12-24): nobody walks until they pick one of the three starters; then their partner
  // critter shows with its level, and the grid below switches among the critters they caught
  const starters = state.snapshot.starters;
  const starting = Array.isArray(starters) && starters.length > 0;
  if (starting && !state.partner) return drawStarters(view, starters);
  const teams = starting && state.partner && Array.isArray(state.partner.team);
  if (teams && Array.isArray(state.teamPick)) return teamCard(view, journal);  // (picking a team: only that grid shows)
  view.append(starting ? partnerCard() : walkerHero());
  // (with teams the lead is the critter that walks: the team card takes the place of the Pick Your Walker grid)
  if (teams) return teamCard(view, journal);
  const mine = state.village.filter((c) => has(journal.v, c.num));
  if (!mine.length) {
    view.append(el("p", { class: "quiet" }, "Catch critters in Critter Catch (!catch) to walk as them."));
    return;
  }
  const grid = el("ul", { class: "grid" });
  for (const critter of mine) {
    for (const glimmer of has(journal.g, critter.num) ? [false, true] : [false]) {
      const chosen = state.walker && state.walker.num === critter.num && state.walker.glimmer === glimmer;
      grid.append(wakes(el("li", { class: `cell caught ${critter.rarity}${chosen ? " chosen" : ""}` },
        el("button", { type: "button", "aria-pressed": chosen ? "true" : "false", onclick: () => pick(critter, glimmer) },
          portrait(critter, glimmer, { alt: "" }),
          el("span", {}, glimmer ? `${critter.name} ✦` : critter.name)))));
    }
  }
  view.append(section("Pick Your Walker", grid));
}

function drawStarters(view, starters) {
  const three = starters.map((num) => state.village.find((c) => c.num === num)).filter(Boolean);
  const chosen = three.find((c) => c.num === state.starter);
  if (state.starterSent) {
    const sent = three.find((c) => c.num === state.starterSent);
    view.append(el("div", { class: "card hero" }, el("div", { class: "walking" }, sent ? portrait(sent, false, { alt: "" }, true) : "",
      el("div", {}, el("b", { class: "big" }, sent ? `You picked ${sent.name}!` : "Picked!"),
        el("small", { class: "quiet" }, "It shows up here in a few seconds.")))));
    return;
  }
  const grid = el("ul", { class: "grid starters" }, three.map((critter) => wakes(el("li", {
    class: `cell caught ${critter.rarity}${chosen === critter ? " chosen" : ""}` },
    el("button", { type: "button", "aria-pressed": chosen === critter ? "true" : "false",
                   onclick: () => { state.starter = critter.num; draw(); } },
      portrait(critter, false, { alt: "" }), el("span", {}, critter.name))))));
  view.append(section("Pick Your Starter",
    el("p", { class: "quiet small" }, "Your first critter walks with you on stream and grows as you chat. You pick once."),
    grid,
    el("button", { type: "button", class: "primary wide", ...(chosen ? {} : { disabled: "" }), onclick: () => pickStarter(chosen) },
      chosen ? `Pick ${chosen.name}` : "Pick One Above")));
}

async function pickStarter(critter) {
  if (!critter) return;
  state.note = "…";
  draw();
  try {
    await ask("/v1/pick", { method: "POST", body: JSON.stringify({ num: critter.num, starter: true }) });
    state.starterSent = critter.num;
    state.note = "";
  } catch (error) {
    state.note = error.message;
  }
  draw();
}

function partnerCard() {
  const p = state.partner;
  const critter = state.village.find((c) => c.num === p.num) || { num: p.num, name: p.key, rarity: "common" };
  const next = p.next && state.village.find((c) => c.name.toLowerCase() === p.next);
  const [have, need] = p.xp || [0, 0];
  return el("div", { class: "card hero" },
    el("div", { class: "walking" }, portrait(critter, p.glimmer, { alt: "" }, true),
      el("div", {}, el("small", { class: "quiet" }, "Your Partner"),
        el("b", { class: "big" }, ...named(critter.name, p.glimmer)),
        el("small", { class: "chip level" }, `Lv ${p.level}`))),
    el("div", { class: "bar" }, el("i", { style: `width:${need ? Math.min(100, Math.round((have / need) * 100)) : 100}%` })),
    el("small", { class: "quiet" }, next && p.at ? `Grows into ${next.name} at Lv ${p.at}` : "Fully grown"),
    partnerSide(p));
}

// Your Team (user 2026-12-26, team battles: three critters a side): the partner leads, two more come along. The
// card shows who comes out; Change Team opens every critter they caught, tapped in order, and one Save button.
// SprigCast checks the team (partners.set_team) and the lead becomes their partner. True while picking.
function teamCard(view, journal) {
  const team = state.partner && Array.isArray(state.partner.team) ? state.partner.team.slice(0, 3) : null;
  if (!team) return false;  // (a SprigCast from before teams)
  const critterOf = (num) => state.village.find((c) => c.num === num) || { num, name: `#${num}`, rarity: "common" };
  if (!Array.isArray(state.teamPick)) {
    const cells = [0, 1, 2].map((i) => {
      if (!team[i]) return el("li", {}, el("div", { class: "throw-cell team-open" }, el("b", {}, "Open")));
      const [num, glimmer, level] = team[i];
      const critter = critterOf(num);
      return el("li", {}, el("div", { class: "throw-cell team-cell", "aria-label": glimmer ? `${critter.name} Glimmer` : critter.name },
        glimmer ? el("i", { class: "glim team-glim", title: "Glimmer" }, "✦") : "", portrait(critter, glimmer, { alt: "" }),
        el("b", {}, critter.name), el("small", { class: "quiet" }, i ? `Lv ${level}` : `Leads · Lv ${level}`)));
    });
    view.append(el("div", { class: "rows" }, el("h2", { class: "rows-title" }, "Your Team"),
      el("ul", { class: "throw-grid team" }, cells),
      el("div", { class: "team-foot" },
        el("small", { class: "quiet" }, "Three come out in a team battle. The first one leads and walks with you."),
        el("button", { type: "button", class: "pill", onclick: () => {
          state.teamPick = team.map(([num, glimmer]) => `${num}:${glimmer ? 1 : 0}`);
          draw();
          $("view").scrollTop = 0;
        } }, "Change Team"))));
    return false;
  }
  const picked = state.teamPick;
  const cells = [];
  // (the picked ones first, in team order: the whole team and its place marks are in sight without scrolling)
  const all = picked.map((id) => [critterOf(Number(id.split(":")[0])), id.endsWith(":1")]);
  for (const critter of state.village) {
    for (const glimmer of [false, true]) {
      if ((glimmer ? has(journal.g, critter.num) : has(journal.v, critter.num)) && !picked.includes(`${critter.num}:${glimmer ? 1 : 0}`)) all.push([critter, glimmer]);
    }
  }
  for (const [critter, glimmer] of all) {
    {
      const id = `${critter.num}:${glimmer ? 1 : 0}`;
      const place = picked.indexOf(id);
      cells.push(el("li", {}, el("button", { type: "button", class: "throw-cell", "aria-pressed": place >= 0 ? "true" : "false",
                                             "aria-label": `${critter.name}${glimmer ? " Glimmer" : ""}${place >= 0 ? `, number ${place + 1} on your team` : ""}`,
                                             onclick: () => {
                                               if (place >= 0) picked.splice(place, 1);
                                               else if (picked.length < 3) picked.push(id);
                                               else return say("A team is three. Tap one of the three to take it off first.");
                                               draw();
                                             } },
        glimmer ? el("i", { class: "glim team-glim", title: "Glimmer" }, "✦") : "",
        portrait(critter, glimmer, { alt: "", loading: "lazy" }), el("b", {}, critter.name),
        place >= 0 ? el("i", { class: "throw-count team-place" }, place ? `${place + 1}` : "Leads") : "")));
    }
  }
  view.append(el("div", { class: "rows" }, el("h2", { class: "rows-title" }, "Pick Your Team"),
    el("p", { class: "quiet small throw-about" }, "Tap up to three critters. The first one you tap leads."),
    el("ul", { class: "throw-grid team" }, cells)),
    el("div", { class: "throw-dock" },
      el("div", { class: "dock-buttons" },
        el("button", { type: "button", class: "pill quiet-pill", onclick: () => { state.teamPick = null; draw(); } }, "Cancel"),
        el("button", { type: "button", class: "primary", disabled: picked.length ? null : "", onclick: () => {
          const sent = picked.map((id) => [Number(id.split(":")[0]), id.endsWith(":1")]);
          state.teamPick = null;
          act({ kind: "team", team: sent }, "Setting your team…");
        } }, picked.length ? `Save Team Of ${picked.length}` : "Save Team"))));
  return true;
}

const BOND_TOUCHES = { sparkle: "A Sparkle by Its Name", trail: "A Little Trail of Leaves", glow: "A Soft Glow", crown: "A Flower Crown" };

// A partner's battle side (Critter Battles): its types, bond, the four stats at its level and the moves it knows now
function partnerSide(p) {
  const types = typeof p.type === "string" ? p.type.split(" / ") : [];
  const stats = Array.isArray(p.stats) ? p.stats : [];
  const moves = Array.isArray(p.moves) ? p.moves : [];
  if (!types.length && !stats.length && !moves.length) return "";
  const using = new Set(moves.map(([name]) => name));
  const spare = (Array.isArray(p.learned) ? p.learned : []).filter(([name]) => !using.has(name));  // unlocked, not in its four
  const swapIn = spare.some(([name]) => name === state.swapIn) ? state.swapIn : "";
  const moveKind = (type, kind, power) => el("span", { class: "move-kind" },
    type === "Plain" ? el("i", {}) : el("img", { src: `types/${String(type).toLowerCase()}.svg`, alt: type, title: type }),
    el("small", {}, kind === "strike" ? `${MOVE_KINDS.strike} ${power}` : MOVE_KINDS[kind] || kind));
  return el("div", { class: "partner-side" },
    el("div", { class: "types" }, types.map(typeBadge),
      Number.isInteger(p.bond) ? el("small", { class: "chip bond", title: BOND_TOUCHES[p.touch] || "" }, `Bond ${p.bond}`) : ""),
    BOND_TOUCHES[p.touch] ? el("small", { class: "quiet" }, `Bond gift: ${BOND_TOUCHES[p.touch]}`) : "",
    stats.length ? el("ul", { class: "stat-row" }, stats.map((value, i) =>
      el("li", {}, el("small", { class: "quiet" }, STAT_NAMES[i]), el("b", {}, `${value}`)))) : "",
    moves.length ? el("ul", { class: "menu moves" }, moves.map(([name, type, kind, power]) => el("li", {},
      el("span", {}, name), moveKind(type, kind, power)))) : "",
    // Swap Moves (user 2026-12-25): a move it has unlocked can take the place of one of its four, for free
    spare.length && !swapIn ? el("div", { class: "swap" }, el("small", { class: "quiet" }, "Learned, Not In Its Four"),
      el("ul", { class: "menu moves" }, spare.map(([name, type, kind, power]) => el("li", {},
        el("span", {}, name), moveKind(type, kind, power),
        el("button", { type: "button", class: "pill swap-in", onclick: () => { state.swapIn = name; draw(); } }, "Swap In"))))) : "",
    swapIn ? el("div", { class: "swap" }, el("b", {}, `Swap ${swapIn} in for which move?`),
      el("div", { class: "move-buttons" }, moves.map(([name]) => el("button", { type: "button", class: "primary move", onclick: () => {
        state.swapIn = "";
        act({ kind: "swap", out: name, in: swapIn }, `Swapping ${swapIn} in…`);
      } }, el("b", {}, name)))),
      inFight() ? el("small", { class: "quiet" }, "Your critter is fighting now: the swap counts from its next fight.") : "",
      el("button", { type: "button", class: "pill quiet-pill", onclick: () => { state.swapIn = ""; draw(); } }, "Cancel")) : "");
}

// The Critters tab's top: the partner at a glance (its whole card, with moves, is one row down)
function partnerHero() {
  const p = state.partner;
  const critter = state.village.find((c) => c.num === p.num) || { num: p.num, name: p.key, rarity: "common" };
  const next = p.next && state.village.find((c) => c.name.toLowerCase() === p.next);
  const [have, need] = p.xp || [0, 0];
  const stats = Array.isArray(p.stats) ? p.stats : [];
  return el("div", { class: "card hero partner-hero" },
    el("div", { class: "walking" }, portrait(critter, p.glimmer, { alt: "" }, true),
      el("div", {}, el("small", { class: "quiet" }, "Your Partner"),
        el("b", { class: "big" }, ...named(critter.name, p.glimmer)),
        el("small", { class: "chip level" }, `Lv ${p.level}`))),
    el("div", { class: "bar" }, el("i", { style: `width:${need ? Math.min(100, Math.round((have / need) * 100)) : 100}%` })),
    el("small", { class: "quiet" }, next && p.at ? `Grows into ${next.name} at Lv ${p.at}` : "Fully grown"),
    stats.length ? el("ul", { class: "stat-row" }, stats.map((value, i) =>
      el("li", {}, el("small", { class: "quiet" }, STAT_NAMES[i]), el("b", {}, `${value}`)))) : "");
}

// A name with its Glimmer mark in gold (as on the PC and the phone)
function named(name, glimmer) {
  return glimmer ? [name, el("span", { class: "glim", title: "Glimmer" }, "\u00a0✦")] : [name];
}

function walkerHero() {
  const now = state.walker && state.village.find((c) => c.num === state.walker.num);
  return el("div", { class: "card hero" }, now
    ? el("div", { class: "walking" }, portrait(now, state.walker.glimmer, { alt: "" }, true),
         el("div", {}, el("small", { class: "quiet" }, "You walk as"),
            el("b", { class: "big" }, ...named(now.name, state.walker.glimmer))))
    : el("b", {}, "Chat while the stream is live and you'll walk in."));
}

// The boards shown, as [id, title, unit]: the Chat Bot's is called what the streamer calls their points ("Leaves")
function boardsOn() {
  const on = new Set(state.snapshot.on || []);
  const boards = state.snapshot.boards || {};
  return BOARDS.filter(([id]) => on.has(id)).map(([id, title, unit]) => {
    const named = id === "chat_points" && (boards[id] || {}).unit;
    if (id === "chat_games" && (boards[id] || {}).unit) return [id, title, boards[id].unit.toLowerCase()];
    if (named) return [id, named, named.toLowerCase()];
    return [id, title, POINT_BOARDS.has(id) ? pointsUnit().toLowerCase() : unit];
  });
}

function pointsUnit() {
  return ((state.snapshot.boards || {}).chat_points || {}).unit || "points";
}

function drawBoards(view) {
  const boards = state.snapshot.boards || {};
  const shown = boardsOn();
  if (!shown.some(([id]) => id === state.board)) state.board = shown.length ? shown[0][0] : "";
  // (user 2026-12-26: "any other page that might be cluttered") ten boards' names filled a third of the page, so
  // one line names the board that's showing, and the names open from it
  const [, picked] = shown.find(([id]) => id === state.board) || [];
  if (shown.length > 1) {
    view.append(el("button", { type: "button", class: "board-pick", "aria-expanded": state.boardOpen ? "true" : "false",
                               onclick: () => { state.boardOpen = !state.boardOpen; draw(); } },
      el("small", { class: "quiet" }, "Board"), el("b", {}, picked || ""), el("span", { class: "pill" }, state.boardOpen ? "Close" : "Change")));
    if (state.boardOpen) view.append(el("nav", { class: "subtabs wrap", role: "tablist" }, shown.map(([id, title]) => el("button", {
      type: "button", role: "tab", "aria-selected": id === state.board ? "true" : "false",
      onclick: () => { state.boardOpen = false; openTab("boards", id); },
    }, title))));
  }
  const [, title, unit] = shown.find(([id]) => id === state.board) || [];
  if (!title) return;
  const board = boards[state.board] || {};
  const rows = board.rows || [];
  if (state.board === "levels") return drawLevels(view, board);
  const mine = state.board === "chat_points" && state.linked && state.points ? state.points.rank : 0;
  // (the line above already names the board, so the list starts straight under it)
  const list = boardList(rows, unit, state.board === "chat_points" ? rows.length : 10, mine);
  const again = board.resets ? el("p", { class: "quiet small" }, `Starts again ${board.resets}`) : "";
  view.append(shown.length > 1 ? el("section", { class: "section" }, list, again) : section(title, list, again));
  if (state.board === "chat_points") view.append(myPoints(rows, title, unit));
}

// The viewer's own place on the Chat Bot's board: their row even when it's past the top shown, and what they have
// to spend; or how to see it
function myPoints(rows, title, unit) {
  if (!state.linked) return shareButton("Share your Twitch ID to see where you rank.");
  const mine = state.points;
  if (!mine || (!mine.rank && !mine.points)) {
    return el("p", { class: "quiet" }, `Chat while the stream is live to earn ${title}.`);
  }
  const left = Number(mine.points).toLocaleString();
  const spend = el("p", { class: "quiet small" }, `You have ${left} ${title} to spend.`);
  if (!mine.rank) return section("You", el("p", { class: "quiet" }, `No ${unit} earned this month yet.`), spend);
  const row = el("ol", { class: "board" }, el("li", { class: "me" }, el("i", { class: "rank" }, `${mine.rank}`),
    el("span", {}, "You"), el("b", {}, `${Number(mine.score).toLocaleString()}`, el("small", {}, ` ${unit}`))));
  return section("You", mine.rank > rows.length ? row : el("p", { class: "quiet" }, `You're #${mine.rank} this month.`),
    spend);
}

// The Chat Bot's levels: the viewer's own, the leaderboard, and every title with the level that gives it
function titles() {
  return ((state.snapshot.boards || {}).levels || {}).titles || [];
}

function titleFor(level) {
  return titles().filter(([at]) => level >= at).map(([, title]) => title).pop() || "";
}

function drawLevels(view, board) {
  const mine = state.linked && state.level;
  if (!state.linked) view.append(shareButton("Share your Twitch ID to see your level, XP and title."));
  else if (mine) view.append(section("You", ...myLevel(mine)));
  else view.append(section("You", el("p", { class: "quiet" }, "Chat while the stream is live to earn XP.")));
  const rows = board.rows || [];
  view.append(section("Levels", rows.length
    ? el("ol", { class: "board" }, rows.map(([name, level], i) => el("li", {
        class: `${i < 3 ? `top${i + 1}` : ""}${mine && mine.rank === i + 1 ? " me" : ""}` },
        el("i", { class: "rank" }, `${i + 1}`),
        el("span", { class: "two" }, name, titleFor(level) ? el("small", { class: "quiet" }, titleFor(level)) : ""),
        el("b", {}, el("small", {}, "Level "), `${level}`))))
    : el("p", { class: "quiet" }, "Nobody yet.")));
  if (titles().length) {
    view.append(section("Titles", el("ul", { class: "menu" }, titles().map(([at, title]) => {
      const earned = mine && mine.level >= at;
      return el("li", { class: earned ? "earned" : "" }, el("span", {}, title),
                el("small", { class: "quiet tag" }, earned ? `✓ Level ${at}` : `Level ${at}`));
    }))));
  }
}

// "Level 7 · Seedling", the XP bar to the next level, and the next title
function myLevel(mine) {
  const title = titleFor(mine.level);
  const next = titles().find(([at]) => at > mine.level);
  const share = Math.min(100, Math.round((100 * mine.into) / Math.max(1, mine.next)));
  return [
    el("b", { class: "big" }, `Level ${mine.level}`, title ? el("small", {}, ` ${title}`) : ""),
    el("div", { class: "bar" }, el("i", { style: `width:${share}%` })),
    el("p", { class: "quiet small" }, `${Number(mine.into).toLocaleString()} of ${Number(mine.next).toLocaleString()} XP to level `
      + `${mine.level + 1} · ${Number(mine.xp).toLocaleString()} XP in all`),
    next ? el("p", { class: "quiet small" }, `Next title: ${next[1]} at level ${next[0]}`) : "",
  ];
}

// A long name breaks after an underscore before it breaks mid-word
function soft(name) {
  return String(name).split(/(?<=_)/).flatMap((part, i) => (i ? [document.createElement("wbr"), part] : [part]));
}

function boardList(rows, unit, most, mine = 0) {
  if (!rows.length) return el("p", { class: "quiet" }, "Nobody yet this month.");
  return el("ol", { class: "board" }, rows.slice(0, most).map(([name, value], i) => el("li", {
    class: `${i < 3 ? `top${i + 1}` : ""}${i + 1 === mine ? " me" : ""}` },
    el("i", { class: "rank" }, `${i + 1}`), el("span", {}, soft(name)),
    el("b", {}, `${Number(value).toLocaleString()}`, el("small", {}, ` ${unit}`)))));
}

const WHO = { subscribers: "Subscribers only", vips: "VIPs only" };

// The Chat Bot commands viewers can use, each with what it says (short) and who may use it or what it costs
function drawCommands(view) {
  const unit = pointsUnit();
  view.append(section(`Chat Commands · ${state.commands.length}`,
    el("ul", { class: "menu" }, state.commands.map(([name, text, who, cost]) => {
      const tag = [WHO[who] || "", cost ? `${Number(cost).toLocaleString()} ${unit}` : ""].filter(Boolean).join(" · ");
      return el("li", {}, el("span", { class: "two" }, `!${name}`, el("small", { class: "quiet" }, text)),
                tag ? el("small", { class: "quiet tag" }, tag) : "");
    })),
    el("p", { class: "quiet small" }, "Type one in chat.")));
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
  // (user 2026-12-24) a line can be triggered here for the Chat Bot's points when the streamer turned that on;
  // SprigCast's own punishments also for Bits (the Use Bits rows below)
  const unit = pointsUnit();
  const any = menu.some((row) => row[3]);  // some lines can be triggered here for points
  view.append(section(any ? `Use Your ${unit.replace(/^./, (c) => c.toUpperCase())}` : "Spend Your Points", menu.length
    ? el("ul", { class: "menu" }, menu.map(([name, cost, kind, here], id) => el("li", {},
        el("span", { class: "two" }, name, el("small", { class: "quiet" }, kind === "effect" ? "Screen Effect" : "Exercise")),
        here ? el("button", { type: "button", class: "points points-button", "aria-label": `${name}: use ${cost.toLocaleString()} ${unit}`,
                              onclick: () => act({ kind: "punish", id, cost }, "Sending…") }, `${num(cost)}`)
             : el("b", { class: "points" }, `${num(cost)}`))))
    : el("p", { class: "quiet" }, "Nothing to trigger yet."),
    menu.length ? el("p", { class: "quiet small" }, any
      ? (state.linked ? `Tap a raised price to use your ${unit}, or redeem with channel points under the chat.`
                      : `Share your Twitch ID to use your ${unit} here, or redeem with channel points under the chat.`)
      : "Redeem with channel points under the chat.") : "", any ? subLine() : ""));
  drawBoosts(view, "punishments", p.boosts);
  const owed = p.owed || [];
  view.append(section(`Owed · ${owed.length}`, owed.length
    ? el("ul", { class: "menu" }, owed.map(([reps, name, viewer]) => el("li", {}, el("span", {}, `${reps} ${name}`),
                                                                       el("small", { class: "quiet who" }, viewer))))
    : el("p", { class: "quiet" }, "All paid up.")));
  const month = p.month || [];
  if (month.length) {
    view.append(section("This Month", el("ul", { class: "menu" }, month.map(([name, reps]) => el("li", {},
      el("span", {}, name), el("b", {}, `${Number(reps).toLocaleString()}`))))));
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
         el("b", { class: "points" }, `${num(st.pick_cost)}`),
         " under the chat and type a channel. At the end, the stream raids whoever's live with the fewest viewers.")));
  }
}

// Home: a snippet from each tab; tapping one opens that tab
// What viewers can do in the extension ---------------------------------------------------------------------------
// Each act goes to SprigCast through the helper (POST /v1/act); SprigCast checks it as its chat command would and
// answers this viewer alone (GET /v1/told, asked a few times after).

const TOLD_TRIES_MS = [1200, 2500, 5000, 9000, 15000];  // (SprigCast plays an act within about a second now)

// Acorn Toss's "Free Throws Wait" (user 2026-12-26: "Some land but then nothing after", then "instant or faster"):
// only a throw that cost nothing is followed by a wait; one paid for with points or Bits never waits. A throw too
// soon is refused by SprigCast with how long is left; the Throw button shows that wait where the viewer taps.
function rested(text, sent, free) {
  const left = /again in (\d+) s/.exec(text);
  const wait = Number(((state.snapshot.acorn || {}).wait) || 0);  // (when Acorn Toss says its wait in its view)
  const until = left ? Date.now() + Number(left[1]) * 1000 : free && wait > 0 ? sent + wait * 1000 : 0;
  if (until <= Date.now()) return;
  state.restUntil = until;
  clearTimeout(state.restTimer);
  state.restTimer = setTimeout(draw, until - Date.now() + 200);
}

function resting() {
  return state.pay !== "bits" && (state.restUntil || 0) > Date.now() ? Math.ceil((state.restUntil - Date.now()) / 1000) : 0;
}

// A mouse wheel over a row of tabs slides it sideways (a row too long for the panel is still reachable without touch)
document.addEventListener("wheel", (event) => {
  const row = event.target.closest ? event.target.closest("#tabs, .subtabs") : null;
  if (!row || row.scrollWidth <= row.clientWidth || Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
  row.scrollLeft += event.deltaY;
  event.preventDefault();
}, { passive: false });

const AWAY = "The streamer's SprigCast isn't connected right now, so nothing was sent or used. Try again later.";

async function act(body, waiting = "Sent…", sure = "") {
  if (!state.linked) {
    return askShare();
  }
  if (state.away && !body.receipt) {  // (a checked purchase always goes on: the helper keeps it, Bits are never lost)
    await load(true);  // it may be back by now
    if (state.away) return say(AWAY);
  }
  state.note = waiting;
  draw();
  const sent = Date.now();
  try {
    await ask("/v1/act", { method: "POST", body: JSON.stringify(body) });
  } catch (error) {
    state.note = error.message;
    draw();
    return;
  }
  if (sure) {  // a fight move: its ring and the stream show how it went, so SprigCast's answer isn't asked for
    state.note = sure;
    draw();
    return;
  }
  for (const wait of TOLD_TRIES_MS) {
    await new Promise((done) => setTimeout(done, wait - (Date.now() - sent)));
    try {
      const told = (await ask("/v1/told")).told;
      if (told && told.at >= sent - 1000) {
        state.note = told.text;
        if (body.kind === "throw" && !body.receipt && !body.n) rested(told.text, sent, state.threwFree === true);
        if (/Basket is saved/.test(told.text)) state.saved = true;
        draw();
        setTimeout(() => load(true), 7000);  // the Pouch, medals and Stamp Card, once SprigCast has sent them
        return;
      }
    } catch {
      /* asked again next time */
    }
  }
  // (accurate: a paid act stays with the helper until SprigCast takes it, so Bits are never lost)
  state.note = body.receipt ? "The streamer's SprigCast isn't answering right now. Your Bits are safe: what you got is kept for you."
    : "The streamer's SprigCast isn't answering right now, so nothing was used. Try again in a minute.";
  draw();
}

// The streamer's Next Stream times, in this viewer's own time ("Fri 7:00 PM")
function localTime(unix) {
  return new Date(unix * 1000).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
}

function nextStreamCard() {
  const s = state.schedule;
  if (!s || !s.next) return "";
  const soon = s.next - Date.now() / 1000;
  const slots = (s.slots || []).filter((at) => at !== s.next).slice(0, 6);
  const days = Math.floor(soon / 86400);
  return section(s.label || "Next Stream",
    el("div", { class: "card clock" }, el("b", { class: "big" }, localTime(s.next)),
       soon <= 0 ? "" : el("span", { class: "quiet" }, days >= 1 ? `In ${days} day${days > 1 ? "s" : ""}`
         : ticking("Starts in ", s.next))),
    slots.length ? el("small", { class: "quiet" }, "Then") : "",
    slots.length ? el("ul", { class: "menu" }, slots.map((at) => el("li", {}, el("span", {}, localTime(at))))) : "",
    el("p", { class: "quiet small" }, "Shown in your own time."));
}

// Play: the Catch button, Acorn Toss, Word Bloom, Critter Bingo and Doodle Patch
function playParts() {
  const on = new Set(state.snapshot.on || []);
  const parts = [];
  if (inFight()) parts.push(["fight", "Fight"]);
  if (state.snapshot.catch || state.snapshot.shop) parts.push(["catch", "Catch"]);  // (the Basket shop stays open between critters)
  if (on.has("word_bloom") && state.snapshot.bloom) parts.push(["bloom", "Words"]);
  if (on.has("critter_bingo") && state.snapshot.bingo) parts.push(["bingo", "Bingo"]);
  if (on.has("doodle_patch") && state.snapshot.draw) parts.push(["draw", "Draw"]);
  if (on.has("wheel_puzzle") && state.snapshot.wheel) parts.push(["wheel", "Wheel"]);
  if (on.has("canopy_quiz") && state.snapshot.quiz) parts.push(["quiz", "Quiz"]);
  return parts;
}

// Critter fights (Chat Walkers): the snapshot names the fight and the Twitch viewers whose critters are in it ("fight":
// {"id", "in"}); only their pages ask for their own fight (GET /v1/fight), once each time the id changes (twice if the
// first ask was too early): who they face and the moves to pick from. Health and turns aren't here: the stream shows
// them, and SprigCast is a few seconds away from this page. So a move button means "my critter's next move": it's
// used on this turn if the turn is still open, or kept for the next one.

const FIGHT_TAP_MS = 5000;  // between two move taps (about a turn)
const FIGHT_RING_MS = 12000;  // about a turn: how long a tapped move keeps its ring
const FIGHT_ASK_MS = [1500, 6000];  // after the snapshot named the fight (the viewer's row follows it by a moment)

function inFight() {
  const ids = (state.snapshot.fight || {}).in;
  return Boolean(state.linked && Array.isArray(ids) && ids.includes(String(window.Twitch.ext.viewer.id || "")));
}

function watchFight() {
  const id = inFight() ? String(state.snapshot.fight.id || "") : "";
  if (!id) {
    state.fight = null;
    state.fightMove = "";
    state.fightAsked = "";
    return;
  }
  if (state.fightAsked === id) return;
  state.fightAsked = id;
  state.fight = null;
  state.fightMove = "";
  const look = async (tries) => {
    if (state.fightAsked !== id) return;  // another fight, or it's over
    try {
      const fight = (await ask("/v1/fight")).fight || null;
      if (state.fightAsked !== id) return;
      if (fight && fight.fight === id) {
        state.fight = fight;
        draw();
        return;
      }
    } catch { /* asked once more below */ }
    if (tries.length) setTimeout(() => look(tries.slice(1)), tries[0]);
  };
  setTimeout(() => look(FIGHT_ASK_MS.slice(1)), FIGHT_ASK_MS[0]);
}

// A health bar's fill: green, amber under half, red under a fifth (the numbers beside it say the same)
function healthFill(now, most) {
  const share = Math.max(0, Math.min(1, now / Math.max(1, most)));
  return el("i", { class: share < 0.2 ? "low" : share < 0.5 ? "mid" : "", style: `width:${Math.round(share * 100)}%` });
}

function fighter(side, title) {
  return el("div", { class: "fighter" },
    el("div", { class: "fighter-top" }, el("span", {}, el("small", { class: "quiet" }, title), el("b", {}, side.name || "A critter")),
      el("small", { class: "chip level" }, `Lv ${side.level}`)),
    (side.types || []).length ? el("div", { class: "types" }, side.types.map(typeBadge)) : "");
}

function drawFight(view) {
  const f = state.fight;
  if (!f) {
    view.append(el("p", { class: "quiet" }, "Your critter is in a fight. Its moves show here in a moment."));
    return;
  }
  const chosen = state.fightMove;
  const resting = Date.now() - (state.fightTapAt || 0) < FIGHT_TAP_MS;
  view.append(section("Pick Its Next Move", el("div", { class: "move-buttons" }, f.moves.map(([name, type, kind, power]) =>
    el("button", { type: "button", class: name === chosen ? "primary move picked" : "primary move", "aria-pressed": name === chosen ? "true" : "false",
      disabled: resting ? "" : null,
      onclick: () => {
        // the helper's calls are counted: a move already sent isn't sent again, and taps rest a few seconds between
        if (name === state.fightMove || Date.now() - (state.fightTapAt || 0) < FIGHT_TAP_MS) return;
        state.fightTapAt = Date.now();
        setTimeout(draw, FIGHT_TAP_MS + 50);
        state.fightMove = name;  // the ring shows the tap landed; a move is used once, so the ring goes after a turn's time
        clearTimeout(state.fightRing);
        state.fightRing = setTimeout(() => { state.fightMove = ""; draw(); }, FIGHT_RING_MS);
        act({ kind: "move", round: f.fight, move: name }, `${name}…`, `${name} is sent. Watch the stream!`);
      } },
      el("b", {}, name),
      el("span", { class: "move-kind" }, type === "Plain" ? "" : el("img", { src: `types/${String(type).toLowerCase()}.svg`, alt: type, title: type }),
        el("small", {}, kind === "strike" ? `${MOVE_KINDS.strike} ${power}` : MOVE_KINDS[kind] || kind))))),
    el("p", { class: "quiet small" }, chosen ? `${chosen} is sent for one turn. Tap another to change it.`
      : "Free. A tap is one move: this turn if there's still time, or the next. Pick none and your critter chooses.")));
  view.append(el("div", { class: "card hero live" },
    fighter(f.you, "Your Critter"), el("div", { class: "versus" }), fighter(f.foe, "Its Foe"),
    el("small", { class: "quiet watch" }, "Watch the stream to see their health and each turn.")));
}

// Lucky Leaf Wheel (store/wheel_puzzle.py extension_view): the board, and a viewer's taps played as if typed in Twitch
// chat. Everything here is free: no points and no Bits. An answer is only compared with the puzzle in SprigCast; it
// is never shown to anyone. Turn ends come as times, so the page counts down by itself.
const WHEEL_KINDS = { tossup: "Toss-Up", speed: "Speed Round", bonus: "Bonus Round" };

function wheelNow(w) {
  const turn = w.ends ? ticking("  ·  ", w.ends) : "";
  if (w.state === "paused") return ["Paused", "Back in a moment"];
  if (w.state === "joining") return ["Take a Seat", el("span", {}, `${w.joined || 0} in the draw`, turn)];
  if (w.solving) return [`${w.solving} Is Solving`, el("span", {}, "Only their answer counts", turn)];
  if (w.state === "spinning") return ["Spinning…", "Get your letter ready"];
  if (w.state === "tossup") return ["Toss-Up", "Letters are turning: the first right answer wins"];
  if (w.state === "turning") return [w.wedge || "", "The tiles are turning"];
  if (w.state === "between") return [w.solver ? `${w.solver} Solved It!` : "Nobody Solved It", w.kind === "bonus" ? "That's the game" : "Next puzzle in a moment"];
  if (w.state === "bonus_pick") return [`${w.bonus}'s Bonus Round`, el("span", {}, "They pick 3 consonants and a vowel", turn)];
  if (w.state === "bonus_solve") return [`${w.bonus}'s Bonus Round`, el("span", {}, "They type the answer", turn)];
  if (w.mover) return [`${w.mover}'s Turn`, el("span", {}, w.spun ? `${w.wedge}: they call a consonant` : "They spin, buy a vowel or solve", turn)];
  if (!w.spun && w.kind !== "speed") return ["Waiting for a Spin", "The host spins the wheel"];
  if (w.opens && w.opens > Date.now() / 1000) return [w.wedge || "", ticking("Letters open in ", w.opens)];
  return [w.wedge || "", el("span", {}, "Tap one letter", turn)];
}

function drawWheel(view) {
  const w = state.snapshot.wheel;
  const send = (doing, value, waiting) => act({ kind: "wheel", do: doing, value: value || "", round: w.id || "" }, waiting);
  const [head, line] = wheelNow(w);
  const rows = (w.board || []).filter((row) => /[^#]/.test(row));
  view.append(el("div", { class: "card wheel-head" },
    el("small", { class: "quiet" }, w.state === "joining" ? "A New Game" : WHEEL_KINDS[w.kind] || `Puzzle ${w.round} of ${w.rounds}`),
    w.cat ? el("b", { class: "wheel-cat" }, w.cat) : "",
    rows.length ? el("div", { class: "wheel-board", role: "img", "aria-label": `The puzzle: ${rows.map((row) => row.replace(/#/g, " ").replace(/_/g, "blank ").trim()).join(", ")}` },
      rows.map((row) => el("div", {}, [...row].map((ch) => el("i", { class: ch === "#" ? "none" : ch === "_" ? "blank" : "" }, ch === "#" || ch === "_" ? "" : ch))))) : "",
    el("b", { class: "wheel-now" }, head), el("small", { class: "quiet" }, line)));
  if (state.linked) {
    const used = new Set(w.used || "");
    const turns = w.mode === "contestants" && w.kind === "spin";
    const letters = (list, doing, waiting) => el("div", { class: "wheel-keys" }, [...list].map((ch) => el("button", {
      type: "button", disabled: used.has(ch) ? "" : null, "aria-label": used.has(ch) ? `${ch}, used` : ch,
      onclick: () => send(doing, ch, waiting(ch)) }, ch)));
    if (w.state === "joining") {
      view.append(section("Take a Seat", el("p", { class: "quiet small" }, "Seats go by lucky draw. It's free."),
        el("button", { type: "button", class: "primary wide", onclick: () => send("join", "", "Putting your name in…") }, "Join the Draw")));
    } else if (w.state === "bonus_pick") {
      const picks = el("input", { type: "text", maxlength: "12", autocomplete: "off", placeholder: "C D M A", "aria-label": "3 consonants and a vowel" });
      const go = () => { if (picks.value.trim()) send("pick", picks.value, "Sending your letters…"); };
      picks.addEventListener("keydown", (event) => { if (event.key === "Enter") go(); });
      view.append(section("Bonus Round Letters", el("p", { class: "quiet small" }, "Only the Bonus Round player: 3 new consonants and 1 new vowel."),
        el("div", { class: "row" }, picks, el("button", { type: "button", class: "primary", onclick: go }, "Send"))));
    } else if (w.state === "calling" && turns) {
      view.append(section("For the Contestant at the Wheel",
        w.spun ? "" : el("button", { type: "button", class: "primary wide", onclick: () => send("spin", "", "Spinning…") }, "Spin the Wheel"),
        w.spun ? letters("BCDFGHJKLMNPQRSTVWXYZ", "letter", (ch) => `Calling ${ch}…`) : "",
        w.spun ? "" : el("small", { class: "quiet wheel-buy" }, `Buy a Vowel · ${Number(w.vowel || 0).toLocaleString()} Game Points`),
        w.spun ? "" : letters("AEIOU", "buy", (ch) => `Buying ${ch}…`)));
    } else if (w.state === "calling" && (w.spun || w.kind === "speed") && !w.solving) {
      view.append(section("Tap One Letter", letters("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "letter", (ch) => `Sending ${ch}…`)));
    }
    if (["spinning", "calling", "turning", "tossup", "bonus_solve"].includes(w.state)) {
      const input = el("input", { type: "text", maxlength: "60", autocomplete: "off", placeholder: "Type the whole answer", "aria-label": "Your answer" });
      const solve = () => { if (input.value.trim()) send("solve", input.value, "Checking…"); };
      input.addEventListener("keydown", (event) => { if (event.key === "Enter") solve(); });
      view.append(section("Know It?", el("div", { class: "row" }, input,
        el("button", { type: "button", class: "primary", onclick: solve }, "Solve"))));
    }
  }
  if ((w.top || []).length) {
    view.append(section("Top Scores", el("ol", { class: "wheel-top" }, w.top.map(([name, score]) => el("li", {},
      el("span", {}, name), el("b", {}, Number(score).toLocaleString()))))));
  }
}


// Canopy Quiz: the board and the scores for everyone; the viewer's own place (from /v1/state); and a private Final
// Bloom box, which plays the wager or answer as if typed in Twitch chat. Clue words come only once answers are open
// on stream (the page never shows a clue before the video does). Wagers are game points only, never Bits or the
// streamer's points; nobody ever sees another viewer's answer here.
const QUIZ_MODES = { everyone: "Everyone Plays", contestants: "Contestants", teams: "Platform Teams" };
const QUIZ_PLACES = { twitch: "Twitch", youtube: "YouTube", kick: "Kick" };

function quizLine(q) {
  const clue = q.clue || {};
  if (q.state === "paused") return "Paused for a moment.";
  if (q.state === "joining") {
    return el("span", {}, `Contestants wanted: type !join in chat. ${q.join.n} joined · `, ticking("picked in ", q.join.ends));
  }
  if (q.state === "board") return q.picker ? `${q.picker} picks the next clue.` : "The next clue is coming up.";
  if (q.state === "reading") return "A clue is on stream now. Answers open in a moment.";
  if (q.state === "buzzed") return "Someone buzzed in!";
  if (q.state === "answering") return `${clue.who || "A contestant"} buzzed in and is answering.`;
  if (q.state === "wager") return q.final ? "Final Bloom: everyone with points wagers." : "Golden Acorn: the picker is wagering.";
  if (q.state === "between") return "Round two is next. The values double!";
  if (q.state === "over") return "The game is over.";
  if (q.state === "reveal") return "";
  return "";
}

function drawQuiz(view) {
  const q = state.snapshot.quiz;
  const clue = q.clue;
  view.append(el("div", { class: "card hero quiz-head" + (clue && !clue.answer ? " live" : "") },
    el("small", { class: "title" }, `${QUIZ_MODES[q.mode] || "Canopy Quiz"}${q.r ? ` · Round ${q.r}` : ""}`),
    clue ? el("small", { class: "quiet" }, [clue.special, clue.cat, clue.special ? "" : `${Number(clue.val).toLocaleString()}`]
      .filter(Boolean).join(" · ")) : "",
    clue && clue.text ? el("b", { class: "quiz-clue" }, clue.text) : "",
    clue && clue.answer ? el("b", { class: "big quiz-answer" }, clue.answer) : "",
    clue && clue.answer ? el("small", { class: "quiet" }, clue.got ? `${clue.got} got it` : "Nobody got it") : "",
    clue && clue.ends && !clue.answer ? el("small", { class: "quiet" },
      q.final ? "Answer in chat, or privately below · " : q.mode === "contestants" && !clue.special
        ? "Contestants buzz with !buzz in chat. Everyone else, answer in chat to play along · "
        : "Answer in chat · ", ticking("", clue.ends)) : "",
    !clue || clue.answer || !clue.ends ? el("span", { class: "quiet" }, quizLine(q)) : ""));
  if (q.final) drawFinalBloom(view, q.final);
  if (q.cats && q.cats.length) {
    // one row per category: its name, then a small tile per value (played tiles go dark), so long names never break
    view.append(section("Board", el("ul", { class: "menu quiz-board" }, q.cats.map((name, col) => el("li", {},
      el("span", { class: "quiz-cat" }, name),
      el("span", { class: "quiz-tiles" }, q.vals.map((value, row) => {
        const taken = ((q.taken || [])[col] >> row) & 1;
        return el("i", { class: taken ? "quiz-tile taken" : "quiz-tile", title: taken ? "Played" : `${value}` },
          taken ? "" : `${value}`);
      })))))));
  }
  if (q.teams) {
    const best = Math.max(1, ...q.teams.map(([, score]) => Math.abs(score)));
    view.append(section("Teams", el("ul", { class: "menu quiz-teams" }, q.teams.map(([place, score, players]) => el("li", {},
      el("span", { class: "two" }, QUIZ_PLACES[place] || place, el("small", { class: "quiet" }, `${players} playing`)),
      el("i", { class: `quiz-bar ${place}` }, el("i", { style: `width: ${Math.max(0, Math.round(100 * score / best))}%` })),
      el("b", {}, `${Number(score).toLocaleString()}`))))));
  } else if (q.seats) {
    view.append(section("Contestants", el("ul", { class: "menu" }, q.seats.map(([name, score, place, status]) => el("li", {
      class: status === "answering" ? "quiz-up" : "" },
      el("span", { class: "two" }, soft(name), el("small", { class: "quiet" }, status === "answering" ? "Answering" : QUIZ_PLACES[place] || "")),
      el("b", {}, `${Number(score).toLocaleString()}`))))));
  } else if (q.top || q.results) {
    const rows = q.results || q.top;
    view.append(section(q.results ? "Final Scores" : "Scores", rows.length
      ? el("ol", { class: "board" }, rows.map(([name, score], i) => el("li", { class: i < 3 ? `top${i + 1}` : "" },
        el("i", { class: "rank" }, `${i + 1}`), el("span", {}, soft(name)),
        el("b", {}, `${Number(score).toLocaleString()}`, el("small", {}, " points")))))
      : el("p", { class: "quiet" }, "Answer a clue in chat to get on the board.")));
  }
  const mine = state.quiz;
  if (mine && (mine.rank || mine.monthRank)) {
    view.append(section("You", el("ul", { class: "menu quiz-mine" },
      mine.rank ? el("li", {}, el("span", {}, "This game"), el("b", {}, `#${mine.rank} · ${Number(mine.score).toLocaleString()} points`)) : "",
      mine.monthRank ? el("li", {}, el("span", {}, "This month"), el("b", {}, `#${mine.monthRank} · ${Number(mine.month).toLocaleString()} points`)) : "")));
  }
  view.append(el("p", { class: "quiet small" }, "Questions: Open Trivia Database (opentdb.com), CC BY-SA 4.0"));
}

// Final Bloom, privately: a wager in game points (never Bits), then one answer. Only the viewer sees what they sent.
function drawFinalBloom(view, final) {
  if (final.step === "wager") {
    const input = el("input", { type: "text", maxlength: "10", inputmode: "numeric", autocomplete: "off", placeholder: "Points",
                                "aria-label": "Your wager in game points" });
    const send = () => {
      const wager = Number(input.value.replace(/[^0-9]/g, "") || NaN);
      if (Number.isInteger(wager) && wager >= 0) act({ kind: "answer", round: final.id, wager }, "Sending your wager…");
    };
    input.addEventListener("keydown", (event) => { if (event.key === "Enter") send(); });
    view.append(section("Final Bloom", el("p", { class: "quiet small" }, `Category: ${final.cat}. Wager some or all of this game's points · `,
      ticking("", final.ends)),
      el("div", { class: "row quiz-send" }, input,
        el("button", { type: "button", class: "primary", onclick: send }, "Wager"),
        el("button", { type: "button", class: "pill", onclick: () => act({ kind: "answer", round: final.id, all: true }, "Sending your wager…") }, "All")),
      el("p", { class: "quiet small" }, "Game points only. Only players with points this game can wager.")));
    return;
  }
  const input = el("input", { type: "text", maxlength: "60", autocomplete: "off", placeholder: "Your answer",
                              "aria-label": "Your Final Bloom answer" });
  const send = () => {
    const text = input.value.trim();
    if (text) act({ kind: "answer", round: final.id, text }, "Sending your answer…");
  };
  input.addEventListener("keydown", (event) => { if (event.key === "Enter") send(); });
  view.append(section("Final Bloom", el("p", { class: "quiet small" }, "Answer here, privately. One answer each, and nobody else sees yours."),
    el("div", { class: "row quiz-send" }, input, el("button", { type: "button", class: "primary", onclick: send }, "Send"))));
}

// Doodle Patch (user 2026-12-24): viewers draw on a small pad and pick how it shows. Small Corner is for points;
// Big Card and Spotlight are for Bits (draw-<n> products), which pay for that showing, never for the picture itself
// (Twitch's rule 6.2.8). Every drawing waits for the streamer's yes (rule 7.2); nobody else sees it before then. The
// pad is one canvas kept across redraws (an update every few seconds never wipes it); each stroke is one step, so
// Undo and Redo are exact.
const PAD_W = 480, PAD_H = 270, PAD_STEPS = 60;
const PAD_COLORS = ["#1b1b1b", "#e8467c", "#f08a24", "#ffd24a", "#3aa35a", "#3473e0", "#8a6a4a"];
const PAD_SIZES = [4, 9, 18];
const DRAWING_MOST = 32 * 1024;  // the helper's limit for one drawing
const STYLE_NAMES = { corner: ["Small Corner", "10 seconds in a corner"], card: ["Big Card", "20 seconds, bigger, with a chime"],
                      spotlight: ["Spotlight", "30 seconds in the middle of the screen"] };

function doodlePad() {
  if (state.doodle) return state.doodle;
  const canvas = el("canvas", { class: "pad", width: PAD_W, height: PAD_H, "aria-label": "Drawing pad" });
  const pad = { canvas, strokes: [], undone: [], color: PAD_COLORS[1], size: 1, eraser: false, now: null };
  const point = (event) => {
    const box = canvas.getBoundingClientRect();
    return [Math.round((event.clientX - box.left) * PAD_W / box.width), Math.round((event.clientY - box.top) * PAD_H / box.height)];
  };
  canvas.addEventListener("pointerdown", (event) => {
    if (pad.strokes.length >= PAD_STEPS) return;
    canvas.setPointerCapture(event.pointerId);
    pad.now = { color: pad.eraser ? "#ffffff" : pad.color, size: PAD_SIZES[pad.size] * (pad.eraser ? 2 : 1), points: [point(event)] };
    pad.strokes.push(pad.now);
    pad.undone = [];
    paintPad(pad);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!pad.now) return;
    const [x, y] = point(event);
    const last = pad.now.points[pad.now.points.length - 1];
    if (Math.abs(x - last[0]) + Math.abs(y - last[1]) >= 2 && pad.now.points.length < 2000) {
      pad.now.points.push([x, y]);
      paintPad(pad);
    }
  });
  const end = () => {
    if (pad.now) {
      pad.now = null;
      draw();  // the step count and Undo
    }
  };
  canvas.addEventListener("pointerup", end);
  canvas.addEventListener("pointercancel", end);
  state.doodle = pad;
  paintPad(pad);
  return pad;
}

function paintPad(pad) {
  const g = pad.canvas.getContext("2d");
  g.fillStyle = "#ffffff";
  g.fillRect(0, 0, PAD_W, PAD_H);
  g.lineCap = "round";
  g.lineJoin = "round";
  for (const stroke of pad.strokes) {
    g.strokeStyle = stroke.color;
    g.fillStyle = stroke.color;
    g.lineWidth = stroke.size;
    const [first, ...rest] = stroke.points;
    if (!rest.length) {
      g.beginPath();
      g.arc(first[0], first[1], stroke.size / 2, 0, Math.PI * 2);
      g.fill();
      continue;
    }
    g.beginPath();
    g.moveTo(first[0], first[1]);
    for (let i = 0; i < rest.length - 1; i += 1) {  // smooth: through the midpoints
      g.quadraticCurveTo(rest[i][0], rest[i][1], (rest[i][0] + rest[i + 1][0]) / 2, (rest[i][1] + rest[i + 1][1]) / 2);
    }
    const last = rest[rest.length - 1];
    g.lineTo(last[0], last[1]);
    g.stroke();
  }
}

// The drawing as a small picture for the helper: WebP where the browser makes it, else PNG; smaller until it fits
function padPicture(pad) {
  for (const [scale, kind, quality] of [[1, "image/webp", 0.85], [1, "image/webp", 0.6], [1, "image/png"], [0.67, "image/webp", 0.7],
                                         [0.67, "image/png"]]) {
    let canvas = pad.canvas;
    if (scale !== 1) {
      canvas = el("canvas", { width: Math.round(PAD_W * scale), height: Math.round(PAD_H * scale) });
      canvas.getContext("2d").drawImage(pad.canvas, 0, 0, canvas.width, canvas.height);
    }
    const url = canvas.toDataURL(kind, quality);
    if (url.startsWith(`data:${kind};`) && url.length <= DRAWING_MOST) return url;
  }
  return "";
}

function padButton(label, icon, onclick, { on = false, off = false } = {}) {
  return el("button", { type: "button", class: `pill tool${on ? " on" : ""}`, disabled: off, "aria-pressed": on ? "true" : "false",
                        onclick }, el("span", { class: "icon", "aria-hidden": "true" }, icon), label);
}

function drawDoodle(view) {
  const prices = state.snapshot.draw || {};
  const pad = doodlePad();
  const steps = pad.strokes.length;
  const swatches = el("div", { class: "swatches", role: "radiogroup", "aria-label": "Colour" }, PAD_COLORS.map((color) =>
    el("button", { type: "button", class: !pad.eraser && color === pad.color ? "on" : "", style: `background:${color}`,
                   "aria-label": color, "aria-pressed": !pad.eraser && color === pad.color ? "true" : "false",
                   onclick: () => { pad.color = color; pad.eraser = false; draw(); } })));
  const sizes = el("div", { class: "sizes", role: "radiogroup", "aria-label": "Brush size" }, PAD_SIZES.map((size, i) =>
    el("button", { type: "button", class: i === pad.size ? "on" : "", "aria-label": ["Thin", "Medium", "Thick"][i],
                   "aria-pressed": i === pad.size ? "true" : "false", onclick: () => { pad.size = i; draw(); } },
       el("i", { style: `width:${4 + i * 4}px;height:${4 + i * 4}px` }))));
  const tools = el("div", { class: "toolrow" },
    padButton("Undo", "↶", () => { if (pad.strokes.length) pad.undone.push(pad.strokes.pop()); paintPad(pad); draw(); }, { off: !steps }),
    padButton("Redo", "↷", () => { if (pad.undone.length) pad.strokes.push(pad.undone.pop()); paintPad(pad); draw(); }, { off: !pad.undone.length }),
    padButton("Eraser", "⌫", () => { pad.eraser = !pad.eraser; draw(); }, { on: pad.eraser }),
    padButton("Clear", "✕", () => { pad.undone = pad.strokes.reverse(); pad.strokes = []; paintPad(pad); draw(); }, { off: !steps }));
  view.append(el("section", { class: "section" },
    el("h2", {}, "Your Drawing", el("span", { class: "counter" }, `${steps} / ${PAD_STEPS} steps`)),
    el("div", { class: "doodle" }, el("div", { class: "pickers" }, swatches, sizes), pad.canvas, tools)));
  const send = (style, extra) => {
    if (!pad.strokes.length) {
      state.note = "Draw something first.";
      draw();
      return null;
    }
    const picture = padPicture(pad);
    if (!picture) {
      state.note = "That drawing is too detailed to send. Try fewer strokes.";
      draw();
      return null;
    }
    return { kind: "drawing", style, picture, ...extra };
  };
  const rows = [];
  if (prices.corner) {
    rows.push(el("li", {}, el("span", {}, STYLE_NAMES.corner[0], el("small", { class: "quiet" }, STYLE_NAMES.corner[1])),
      el("button", { type: "button", class: "points points-button",
                     "aria-label": `Use ${prices.corner.toLocaleString()} ${pointsUnit()} for a Small Corner`,
                     onclick: () => { const body = send("corner"); if (body) act(body, "Sending your drawing…"); } },
         num(prices.corner))));
  }
  for (const style of ["card", "spotlight"]) {
    const sku = `draw-${prices[style] || 0}`;
    const saved = pouchOf(`draw:${style}`);
    const [title, words] = STYLE_NAMES[style];
    if (saved) {
      rows.push(el("li", {}, el("span", {}, title, el("small", { class: "quiet" }, `${words} · ${saved} saved`)),
        el("button", { type: "button", class: "primary small", onclick: () => { const body = send(style, { saved: true });
          if (body) act(body, "Sending your drawing…"); } }, "Use Saved")));
    } else if (prices[style] && bitsFor(sku)) {
      rows.push(el("li", {}, el("span", {}, title, el("small", { class: "quiet" }, words)),
        el("button", { type: "button", class: "bits-button small", "aria-label": `Use ${bitsFor(sku)} Bits for a ${title}`,
                       onclick: () => { const body = send(style); if (body) buy(sku, body); } },
           el("b", { class: "bits" }, num(bitsFor(sku))))));
    }
  }
  view.append(section("Show It on Stream", rows.length ? el("ul", { class: "menu prices" }, rows)
      : el("p", { class: "quiet" }, "The streamer hasn't set a way to show drawings yet."),
    el("p", { class: "quiet small" }, "The streamer looks at every drawing first. If a Big Card or Spotlight "
      + "isn't shown, your turn is saved for your next drawing." + (prices.corner && prices.wait
      ? ` You can send a Small Corner every ${prices.wait} s.` : ""))));
}

// The Basket shop (user 2026-12-26: "when you pick a starter you start off with a set amount of starter baskets
// afterwards you got to buy with points or bits"). The bag is the viewer's Pouch rows "bag-<kind>"; the kinds, their
// prices in points and the Bits packs come from Critter Catch ("shop" in its view, or on its own between critters).
// A Bits pack is a stated number of Baskets (never odds), paid with one of the catch-<n> products.
const BASKETS = { jar: "Basket", honey: "Honey Basket", moon: "Moon Basket" };

function drawShop(view, shop, out, pickFirst, dock) {
  if (!shop || !shop.open || !shop.prices || !state.linked) return;
  if (!state.partner) {
    if (!pickFirst && !state.starterSent) view.append(section("Basket Shop",
      el("p", { class: "quiet small" }, "Pick your starter critter and you get your first Baskets free."),
      el("button", { type: "button", class: "primary wide", onclick: () => openTab("walker") }, "Pick Your Starter")));
    return;
  }
  const title = (kind) => (shop.names || {})[kind] || BASKETS[kind] || `${kind[0].toUpperCase()}${kind.slice(1)} Basket`;
  const unit = pointsUnit();
  // (the prices may list other items too, for the phone app: this card is the Baskets, named in "baskets" then)
  const baskets = Array.isArray(shop.baskets) ? shop.baskets : null;
  const kinds = Object.entries(shop.prices).filter(([kind, cost]) => /^[a-z]{1,12}$/.test(kind) && cost > 0 && (!baskets || baskets.includes(kind))).slice(0, 8);
  if (!kinds.length) return;
  // (user 2026-12-26, on a row of three buttons a Basket: "fix the basket and any other page that might be
  // cluttered") the same shape as Acorn Toss: pictures to pick from, and one bar with the picked Basket, points
  // or Bits, and the price as the one button (plus Throw while a critter is out and one is in the bag)
  if (!kinds.some(([kind]) => kind === state.basket)) state.basket = kinds[0][0];
  const picture = (kind, cls) => {
    const image = el("img", { src: `baskets/${kind}.png`, alt: "", class: cls || "" });
    image.addEventListener("error", () => { if (!image.src.endsWith("/jar.png")) image.src = "baskets/jar.png"; });
    return image;
  };
  const cells = kinds.map(([kind]) => {
    const have = pouchOf(`bag-${kind}`);
    return el("li", {}, el("button", { type: "button", class: "throw-cell", "aria-pressed": kind === state.basket ? "true" : "false",
                                       "aria-label": `${title(kind)}, ${have} in your bag`, onclick: () => { state.basket = kind; draw(); } },
      picture(kind, have ? "" : "none"), el("b", {}, title(kind)), el("i", { class: "throw-count" }, `×${have.toLocaleString()}`)));
  });
  const [kind, cost] = kinds.find(([k]) => k === state.basket);
  const have = pouchOf(`bag-${kind}`);
  const pack = (shop.packs || []).find((p) => p[1] === kind && bitsFor(`catch-${p[0]}`) === p[0]);
  const now = pack && payWith() === "bits" ? "bits" : "points";
  const get = now === "bits"
    ? el("button", { type: "button", class: "bits-button", "aria-label": `Get ${pack[2]} ${title(kind)} with ${pack[0]} Bits`,
                     onclick: () => buy(`catch-${pack[0]}`, { kind: "catch", buy: kind }) },
        el("span", {}, `Get ${pack[2]}`), el("b", { class: "bits" }, num(pack[0])))
    : el("button", { type: "button", class: "primary gold", "aria-label": `Get one ${title(kind)} for ${Number(cost).toLocaleString()} ${unit}`,
                     onclick: () => act({ kind: "catch", buy: kind, n: 1 }, `Getting a ${title(kind)}…`) },
        el("span", {}, "Get 1"), el("b", { class: "mark" }, num(cost)));
  const bar = el("div", { class: `throw-dock${dock ? "" : " inline"}` },
    el("div", { class: "throw-picked" },
      el("div", { class: "throw-more" }, picture(kind), el("span", {}, el("b", {}, title(kind)),
        el("small", { class: "quiet" }, `${have.toLocaleString()} In Your Bag`))),
      pack ? switchOf({ points: true, bits: true }, now) : ""),
    el("div", { class: "dock-buttons" },
      out && have ? el("button", { type: "button", class: "primary", onclick: () =>
        act({ kind: "catch", jar: kind }, `Throwing your ${title(kind)}…`) }, "Throw") : "", get));
  view.append(el("div", { class: "rows" }, el("h2", { class: "rows-title gold" }, "Basket Shop"),
    el("ul", { class: "throw-grid bag" }, cells)), bar);
}

// The Shop and the Bag under Me (user 2026-12-27: "keep the shop unified dont switch to a list", "create simple
// icons for each with the basic style within the color background"). Critter Catch's items, by kind.
const ITEM_ICONS = {
  dewdrop: ["#a6eec6", '<path d="M12 3.500c3.200 4.200 5.500 7.300 5.500 10.300a5.500 5.500 0 0 1-11 0c0-3 2.300-6.100 5.500-10.300z"/><path d="M9.500 14.500a2.600 2.600 0 0 0 2.300 2.600"/>'],
  dewberry: ["#6fe3a4", '<circle cx="9" cy="12" r="3"/><circle cx="15" cy="12" r="3"/><circle cx="12" cy="16.500" r="3"/><path d="M12 9V5.500M12 6.500c1.500-1.500 3.500-1.500 4.500-1"/>'],
  honeyberry: ["#3fcf86", '<circle cx="12" cy="14" r="5.500"/><path d="M12 8.500V5M12 5.500c-2-1.800-4.500-1.500-5.500-.500 1.500 1.800 3.800 1.800 5.500.500z"/><path d="M9.500 13.500h.01M14.500 13.500h.01M12 16.500h.01"/>'],
  sunpetal: ["#25b46c", '<path d="M10 3.500h4M10.500 3.500v3.500L7 12.500V19a1.500 1.500 0 0 0 1.500 1.500h7A1.500 1.500 0 0 0 17 19v-6.500L13.500 7V3.500"/><circle cx="12" cy="15.500" r="2"/>'],
  zestseed: ["#f7dc8f", '<path d="M12 4c3.500 2.500 4.500 6.500 3.500 10-1 3.500-3.500 5.500-3.500 5.500S9.500 17.500 8.500 14C7.500 10.500 8.500 6.500 12 4z"/><path d="M12 8v8"/>'],
  zestsprig: ["#f2c94e", '<path d="M12 20V7"/><path d="M12 13c-3 0-5-2-5-5 3 0 5 2 5 5zM12 10c0-3 2-5 5-5 0 3-2 5-5 5z"/>'],
  zestroot: ["#e9ad2a", '<path d="M12 3v5M9 4.500c1 1.500 2 2.500 3 3.500M15 4.500c-1 1.500-2 2.500-3 3.500"/><path d="M8 9h8l-2 6-2 5.500L10 15z"/>'],
  zestbloom: ["#d98c12", '<circle cx="12" cy="12" r="2.500"/><path d="M12 9.500c-1.500-2.500-1.500-5 0-6 1.500 1 1.500 3.500 0 6zM12 14.500c-1.500 2.500-1.500 5 0 6 1.500-1 1.500-3.500 0-6zM9.500 12c-2.500-1.500-5-1.500-6 0 1 1.500 3.500 1.500 6 0zM14.500 12c2.500-1.500 5-1.500 6 0-1 1.500-3.500 1.500-6 0z"/>'],
  coolmint: ["#9fd2f5", '<path d="M5 19C5 10 10 5 19 5c0 9-5 14-14 14z"/><path d="M5 19l9-9M9.500 14.500h3M12 12v-3"/>'],
  warmstone: ["#f0a35e", '<path d="M5 17c0-3 3-5 7-5s7 2 7 5c0 1.500-2 2.500-7 2.500S5 18.500 5 17z"/><path d="M9 9c-1-1.500 1-2 0-4M12 9c-1-1.500 1-2 0-4M15 9c-1-1.500 1-2 0-4"/>'],
  drymoss: ["#8fb4d9", '<path d="M4 19h16"/><path d="M6 19c0-3 1.500-5 3-6M10 19c0-4 1-7 2.500-8.500M14 19c0-3 1.500-5 3.500-6M17.500 19c0-2 .500-3 1.500-4"/><circle cx="17" cy="6" r="2"/>'],
  shears: ["#7fcf8f", '<circle cx="7" cy="17" r="2.800"/><circle cx="17" cy="17" r="2.800"/><path d="M9 15L17 4M15 15L7 4"/>'],
  clearbell: ["#c9a0f0", '<path d="M6.500 16V11a5.500 5.500 0 0 1 11 0v5l1.500 2H5z"/><path d="M10.500 20.500a1.800 1.800 0 0 0 3 0M12 4v1.500"/>'],
  wakepepper: ["#f07f7f", '<path d="M9 8c-2 3-3 7-1 10.500 1.500 2 4 1.500 6-1 3-3.500 4-7 2.500-9.500C15 6 11 5.500 9 8z"/><path d="M12 6.500c0-1.500 1-2.500 2.500-3"/>'],
  bravenut: ["#d8a985", '<path d="M6 10h12c0 6-2.500 10-6 10s-6-4-6-10z"/><path d="M5 10c0-3 3-5 7-5s7 2 7 5zM12 5V3"/>'],
  balm: ["#f0477f", '<rect x="6" y="9" width="12" height="11" rx="3"/><path d="M8 9V6h8v3M12 12v5M9.500 14.500h5"/>'],
};
const SHOP_KINDS = [["basket", "Baskets"], ["healing", "Healing"], ["energy", "Moves"], ["cure", "Cures"]];
const BAG_MARKERS = new Set(["bag-given", "bag-day", "bait-day", "basket", "snap", "snap_bits"]);

function shopNow() {
  const shop = state.snapshot.shop || (state.snapshot.catch || {}).shop;
  return shop && shop.open && Array.isArray(shop.items) ? shop : null;
}

function itemTile(id, big = false) {
  const icon = ITEM_ICONS[id];
  if (!icon) {
    const image = el("img", { src: `baskets/${id}.png`, alt: "", class: big ? "item-big" : "" });
    image.addEventListener("error", () => { if (!image.src.endsWith("/jar.png")) image.src = "baskets/jar.png"; });
    return image;
  }
  return el("span", { class: big ? "item-tile big" : "item-tile", style: `background:${icon[0]}`, "aria-hidden": "true",
                      html: `<svg viewBox="0 0 24 24">${icon[1]}</svg>` });
}

function itemRow(id) {
  const shop = shopNow();
  return shop ? shop.items.find((row) => row.id === id) : null;
}

function drawShopPage(view) {
  const shop = shopNow();
  if (!shop || !state.linked) return view.append(el("p", { class: "quiet" }, "The Shop opens when the streamer has Critter Catch's shop on."));
  if (!state.partner && Array.isArray(state.snapshot.starters) && state.snapshot.starters.length) {
    return view.append(section("Shop", el("p", { class: "quiet small" }, "Pick your starter critter first. Your first Baskets are free."),
      el("button", { type: "button", class: "primary wide", onclick: () => openTab("walker") }, "Pick Your Starter")));
  }
  const open = shop.items.find((row) => row.id === state.shopOpen);
  if (open) return drawShopItem(view, shop, open);
  state.shopOpen = "";
  const kinds = SHOP_KINDS.filter(([kind]) => shop.items.some((row) => row.kind === kind));
  if (!kinds.some(([kind]) => kind === state.shopKind)) state.shopKind = kinds.length ? kinds[0][0] : "";
  view.append(el("p", { class: "say" }, "Stock up for later"));
  if (kinds.length > 1) {
    view.append(el("nav", { class: "chips", role: "tablist", "aria-label": "Kinds" }, kinds.map(([kind, title]) =>
      el("button", { type: "button", role: "tab", "aria-selected": kind === state.shopKind ? "true" : "false",
                     onclick: () => { state.shopKind = kind; $("view").scrollTop = 0; draw(); } }, title))));
  }
  view.append(el("div", { class: "shop-cards" }, shop.items.filter((row) => row.kind === state.shopKind).map((row) =>
    el("button", { type: "button", class: "shop-card", onclick: () => { state.shopOpen = row.id; state.many = 1; $("view").scrollTop = 0; draw(); } },
      el("b", {}, row.name), itemTile(row.id), el("b", { class: "price-mark" }, num(row.points)), el("small", {}, row.does)))));
}

function drawShopItem(view, shop, row) {
  const have = pouchOf(row.kind === "basket" ? `bag-${row.id}` : `item-${row.id}`);
  view.append(el("div", { class: "item-hero" }, itemTile(row.id, true), el("b", {}, row.name),
    el("small", {}, `${row.does}${have ? ` · You have ${have.toLocaleString()}` : ""}`)));
  if (![1, 5, 10].includes(state.many)) state.many = 1;
  const n = state.many;
  view.append(el("div", { class: "amounts", role: "radiogroup", "aria-label": "How many" }, [1, 5, 10].map((k) => el("button", {
    type: "button", role: "radio", "aria-checked": n === k ? "true" : "false", onclick: () => { state.many = k; draw(); },
  }, el("b", {}, String(k)), el("small", { class: "price-mark" }, num(row.points * k))))),
  el("button", { type: "button", class: "primary gold wide go", "aria-label": `Get ${n} ${row.name} for ${(row.points * n).toLocaleString()} ${pointsUnit()}`,
                 onclick: () => act({ kind: "catch", buy: row.id, n }, `Getting ${n} ${row.name}…`) },
    el("span", {}, `Get ${n}`), el("b", { class: "mark" }, num(row.points * n))));
  const pack = row.kind === "basket" && (shop.packs || []).find((p) => p[1] === row.id && bitsFor(`catch-${p[0]}`) === p[0]);
  if (pack) {
    view.append(el("button", { type: "button", class: "bits-button go", "aria-label": `Get ${pack[2]} ${row.name} with ${pack[0]} Bits`,
                               onclick: () => buy(`catch-${pack[0]}`, { kind: "catch", buy: row.id }) },
      el("span", {}, `Or ${pack[2]} With Bits`), el("b", { class: "bits" }, num(pack[0]))));
  }
  view.append(el("p", { class: "quiet small center" }, row.kind === "basket" ? "Goes in your Bag. Throw it from Critter Catch." : "Goes in your Bag. Use it on your partner any time."));
}

// What's saved in the Bag: [pouch id, name, picture, kind, line under it]
function bagRows() {
  const out = [];
  for (const [id, n] of (state.acorn || {}).p || []) {
    if (!n || BAG_MARKERS.has(id)) continue;
    if (id.startsWith("bag-")) {
      const kind = id.slice(4);
      const row = itemRow(kind);
      out.push([id, n, row ? row.name : BASKETS[kind] || "Basket", itemTile(kind), "catch", "Critter Catch", kind]);
    } else if (id.startsWith("item-")) {
      const item = id.slice(5);
      const row = itemRow(item);
      out.push([id, n, row ? row.name : item, itemTile(item), "battle", row ? row.does : "", item]);
    } else if (id.startsWith("bait-")) {
      out.push([id, n, `${id.slice(5)[0].toUpperCase()}${id.slice(6)} Bait`, glyph("pond", "glyph item-glyph"), "other", "Pond Cast", ""]);
    } else if (id.startsWith("draw:")) {
      const [name] = STYLE_NAMES[id.slice(5)] || ["Doodle Patch"];
      out.push([id, n, `${name} Pass`, glyph("draw", "glyph item-glyph"), "other", "Doodle Patch", ""]);
    } else if (id.startsWith("boost:")) {
      out.push([id, n, "Saved Bits", glyph("bag", "glyph item-glyph"), "other", id.split(":")[1].replace(/_/g, " "), ""]);
    } else {
      out.push([id, n, nameOf(id), el("img", { src: itemPicture(id), alt: "" }), "throws", "Acorn Toss", ""]);
    }
  }
  return out;
}

function drawBag(view) {
  const rows = bagRows();
  const open = rows.find(([id]) => id === state.bagOpen);
  if (open) return drawBagItem(view, open);
  state.bagOpen = "";
  if (!rows.length) {
    view.append(el("div", { class: "empty-bag" }, el("span", { class: "empty-icon", html: BAG_ICON }), el("b", {}, "Your Bag is empty"),
      el("small", {}, "Get more than one of anything and the rest waits here.")));
    if (shopNow()) view.append(el("button", { type: "button", class: "primary gold wide go", onclick: () => openTab("bag") }, "Go To Shop"));
    return;
  }
  const kinds = [["", "All"], ["throws", "Throws"], ["catch", "Catch"], ["battle", "Battle"], ["other", "Other"]]
    .filter(([kind]) => !kind || rows.some((row) => row[4] === kind));
  if (!kinds.some(([kind]) => kind === state.bagKind)) state.bagKind = "";
  view.append(el("p", { class: "say" }, "Everything you own, saved for later"));
  if (kinds.length > 2) {
    view.append(el("nav", { class: "chips", role: "tablist", "aria-label": "Kinds" }, kinds.map(([kind, title]) =>
      el("button", { type: "button", role: "tab", "aria-selected": kind === state.bagKind ? "true" : "false",
                     onclick: () => { state.bagKind = kind; $("view").scrollTop = 0; draw(); } }, title))));
  }
  view.append(el("div", { class: "shop-cards" }, rows.filter((row) => !state.bagKind || row[4] === state.bagKind).map(([id, n, name, pic, kind, line]) =>
    el("button", { type: "button", class: "shop-card", onclick: () => {
      if (kind === "throws") { state.item = id; state.throwOpen = id; openTab("throw"); return; }
      state.bagOpen = id; $("view").scrollTop = 0; draw();
    } }, el("b", {}, name), pic, bagMark(n), el("small", {}, line)))));
}

function drawBagItem(view, [id, n, name, pic, kind, line, item]) {
  view.append(el("div", { class: "item-hero" }, kind === "battle" || kind === "catch" ? itemTile(item, true) : pic, el("b", {}, name),
    el("small", {}, `${line ? `${line} · ` : ""}You have ${n.toLocaleString()}`)));
  if (kind === "battle") {
    const critter = state.partner && state.village.find((c) => c.num === state.partner.num);
    if (critter) view.append(el("div", { class: "row plain" }, portrait(critter, state.partner.glimmer, { alt: "", class: "row-art" }, true),
      el("span", { class: "row-words" }, el("b", {}, critter.name), el("small", {}, "Your partner"))));
    view.append(el("button", { type: "button", class: "primary wide go", onclick: () => act({ kind: "catch", use: item }, `Using a ${name}…`) },
      critter ? `Use On ${critter.name} · ${n.toLocaleString()} left` : `Use · ${n.toLocaleString()} left`),
    el("p", { class: "quiet small center" }, n > 1 ? `${(n - 1).toLocaleString()} left after this. Nothing is charged.` : "Your last one. Nothing is charged."));
  } else if (kind === "catch") {
    view.append(el("p", { class: "quiet small center" }, state.snapshot.catch ? "A critter is out now." : "Throw it from Critter Catch when a critter is out."));
    if (state.snapshot.catch) view.append(el("button", { type: "button", class: "primary wide go", onclick: () => openTab("catch") }, "Go To Critter Catch"));
  } else {
    view.append(el("div", { class: "bag-note", html: BAG_ICON }, el("span", {}, "Saved for you. Using it costs nothing again.")));
  }
}

function drawCatch(view) {
  const c = state.snapshot.catch;
  if (!c) {  // between critters: the shop alone
    view.append(el("div", { class: "card hero" }, el("b", { class: "big" }, "No Critter Is Out"),
      el("small", { class: "quiet" }, "Stock up on Baskets for the next one.")));
    drawShop(view, state.snapshot.shop, false, false);
    return;
  }
  const critter = state.village.find((v) => v.name === c.name) || { name: c.name };
  const sku = `catch-${c.bits}`;
  const jar = c.jar || "Basket";
  // while partners can help, the wild critter's health is here: a viewer's partner wears it down, for free
  const health = Array.isArray(c.health) && c.health.length === 2 && c.health.every(Number.isFinite) ? c.health : null;
  const mine = state.partner && state.village.find((v) => v.num === state.partner.num);
  // the first viewer whose partner struck throws first for a few seconds ("first": [name, until, their Twitch id]):
  // the others' Baskets wait in line and go in the order they came, when that one fails or the time is up
  const first = Array.isArray(c.first) && Number(c.first[1]) * 1000 > Date.now() ? c.first : null;
  const me = Boolean(first && state.linked && String(first[2] || "") === String(window.Twitch.ext.viewer.id || "-"));
  // No catching before a starter (user 2026-12-25; "starter": true in the view while that rule is on): a viewer the
  // page knows has no partner yet is sent to pick one, so no Bits go on a throw that can't count
  const pickFirst = Boolean(c.starter === true && state.linked && !state.partner && !state.starterSent
                            && Array.isArray(state.snapshot.starters) && state.snapshot.starters.length);
  if (first) {
    clearTimeout(state.firstTimer);
    state.firstTimer = setTimeout(draw, Math.max(250, Number(first[1]) * 1000 - Date.now() + 250));
  }
  view.append(el("div", { class: "card hero live" },
    el("div", { class: "walking" }, critter.num ? portrait(critter, c.glimmer, { alt: "" }, true) : "",
       el("div", {}, el("small", { class: "quiet" }, c.glimmer ? "A Glimmer is out!" : "A wild critter is out!"),
          el("b", { class: "big" }, ...named(c.name, c.glimmer)),
          Number.isInteger(c.level) ? el("small", { class: "chip level" }, `Lv ${c.level}`) : "",  // Critters Have Levels
          c.until ? el("small", { class: "quiet" }, ticking("Runs off in ", c.until)) : "")),
    Array.isArray(c.types) && c.types.length ? el("div", { class: "types" }, c.types.map(typeBadge)) : "",
    health ? el("div", { class: "health" }, el("small", { class: "quiet" }, "Health"),
      el("div", { class: "bar" }, healthFill(health[0], health[1])),
      el("b", {}, `${health[0]} / ${health[1]}`)) : "",
    first ? el("small", { class: "first-throw" }, me ? "Your partner struck first. "
      : `${String(first[0] || "Someone").slice(0, 25)} throws first. `, ticking(me ? "Yours goes first for " : "Throw now and yours waits in line for ", first[1])) : "",
    pickFirst ? el("button", { type: "button", class: "primary wide", onclick: () => openTab("walker") }, "Pick Your Starter First") : "",
    pickFirst ? el("small", { class: "quiet" }, "Your first critter is free. Then you can catch wild ones.") : "",
    bitsFor(sku) && !pickFirst ? el("button", { type: "button", class: "bits-button", onclick: () => buy(sku, { kind: "catch" }) },
      el("span", {}, `Throw A ${jar}`), el("b", { class: "bits" }, num(bitsFor(sku)))) : "",
    state.saved && !pickFirst ? el("button", { type: "button", class: "primary wide", onclick: () => {
      state.saved = false;
      act({ kind: "catch" }, "Throwing your saved Basket…");
    } }, "Throw My Saved Basket") : "",
    health && !pickFirst ? el("button", { type: "button", class: "primary wide", onclick: () =>
      act({ kind: "catch", partner: true }, mine ? `${mine.name} goes in…` : "Sending your partner in…") },
      mine ? `Send ${mine.name} In` : "Send Partner In") : "",
    health && !pickFirst ? el("small", { class: "quiet" }, "Free. The lower its health, the better every Basket works.") : ""));
  const rewards = c.rewards || [];
  if (rewards.length) {
    view.append(section("With Channel Points", el("ul", { class: "menu" }, rewards.map(([title, cost]) => el("li", {},
      el("span", {}, title), el("b", { class: "channel-points" }, num(cost))))),
      el("p", { class: "quiet small" }, "Redeem one under the chat.")));
  } else if (!bitsFor(sku)) {
    view.append(el("p", { class: "quiet" }, "Redeem a Basket with channel points under the chat."));
  }
  drawShop(view, c.shop, true, pickFirst);
  view.append(el("p", { class: "quiet small" }, "Caught critters go in your Dex."));
}

// Bits (user 2026-12-23): only where Twitch says this channel takes Bits in extensions, for the products set up in the
// developer console (catch-<n>, throw-<n>, snap-<n>). Twitch shows its own box to confirm; its receipt goes to the helper,
// which checks it before SprigCast plays the act.
function bitsFor(sku) {
  return state.bitsOn ? state.products[sku] || 0 : 0;
}

function buy(sku, body) {
  if (!state.linked) {
    return askShare();
  }
  if (state.away) return say(AWAY);  // before Twitch asks for any Bits
  say("Twitch is asking you to confirm the Bits…");
  state.pending = { sku, body };
  window.Twitch.ext.bits.useBits(sku);
}

function bought(tx) {
  if (!tx || tx.initiator !== "current_user" || !tx.product) return;
  let pending = state.pending;
  if (!pending || tx.product.sku !== pending.sku) {
    // Twitch says Bits were used, but the page no longer knows what for (it was reloaded meanwhile): Bits are never
    // lost, so the purchase still goes to SprigCast as the plainest thing that product buys, kept for the viewer
    const sku = String(tx.product.sku || "");
    const body = sku.startsWith("catch-") ? { kind: "catch" } : sku.startsWith("throw-") ? { kind: "throw", id: "acorn", x: 0.5, y: 0.5 }
      : sku.startsWith("snap-") ? { kind: "meme", id: "cam" } : null;
    if (!body) return say("Your Bits went through, but this page lost track of what they were for. Tell the streamer, so they can make it right.");
    pending = { sku, body };
  }
  state.pending = null;
  act({ ...pending.body, receipt: tx.transactionReceipt }, "Thanks for the Bits! Sending it…");
}

function startBits() {
  const ext = window.Twitch.ext;
  if (!ext.bits || !ext.features) return;
  const look = () => {
    state.bitsOn = Boolean(ext.features.isBitsEnabled);
    if (state.bitsOn && !state.productsAsked) {
      state.productsAsked = true;
      ext.bits.getProducts().then((products) => {
        for (const p of products || []) state.products[p.sku] = Number((p.cost || {}).amount) || 0;
        draw();
      }).catch(() => { state.productsAsked = false; });
    }
  };
  look();
  ext.features.onChanged(() => { look(); draw(); });
  ext.bits.onTransactionComplete(bought);
  ext.bits.onTransactionCancelled(() => {
    state.pending = null;
    say("No Bits were used.");
  });
}

function itemPicture(id) {
  if (id.startsWith("sp:")) return `throws/${id.slice(3)}.png`;
  if (id.startsWith("my:")) return state.pictures[id] || "throws/custom.png";
  return `throws/${id}.png`;
}

// The viewer's own Acorn Toss part (user 2026-12-23): what waits in their Pouch, their medals, their Stamp Card
function pouchOf(id) {
  const row = ((state.acorn || {}).p || []).find(([item]) => item === id);
  return row ? row[1] : 0;
}

const MEDAL = { bronze: "Bronze", silver: "Silver", gold: "Gold", platinum: "Platinum" };

function nameOf(id) {
  const row = (state.throws || []).find(([item]) => item === id);
  if (row) return row[1];
  return id === "basket" ? "Basket" : id.replace(/^(sp|my):/, "").replace(/[-_]/g, " ");
}

// Why a thing can't be thrown right now, in words (the user's Air Horn and Rain Shower, 2026-12-26: Bits-only things
// with no Bits to use showed a box to tap that did nothing and said nothing)
function noWay(row) {
  if (!state.bitsOn) return "Thrown with Bits only, and Bits can't be used on this channel right now.";
  return `Thrown with Bits only, and its ${Number(row[3]).toLocaleString()} Bits price isn't set up yet.`;
}

function payLabel(id) {
  return id === "bits" ? "Bits" : pointsUnit().length <= 10 ? pointsUnit() : "Points";
}

// What the viewer last picked to use, points or Bits (kept between visits)
function payWith() {
  if (!["points", "bits"].includes(state.payWith)) state.payWith = kept("payWith") === "bits" ? "bits" : "points";
  return state.payWith;
}

// The Points | Bits switch: the side shown picked is what the button beside it uses, and a side that can't be
// used is greyed, so the switch never says points over a Bits button
function switchOf(can, now) {
  return el("div", { class: "pay-switch", role: "tablist", "aria-label": "Use" }, ["points", "bits"].map((id) =>
    el("button", { type: "button", role: "tab", "aria-selected": id === now ? "true" : "false", ...(can[id] ? {} : { disabled: "" }),
                   onclick: () => { state.payWith = id; keep("payWith", id); draw(); } }, payLabel(id))));
}

// (the redesign, user 2026-12-27) a thing's own page: the stream's shape to tap, then one button. Saved ones are
// thrown from the Bag and it says so ("make sure it is noted that this is using inventory"); otherwise the price is
// the button, and 10 or 25 go into the Bag a little cheaper.
const BAG_ICON = '<svg viewBox="0 0 24 24"><path d="M6 9h12l1 11H5zM9 9V7a3 3 0 0 1 6 0v2"/></svg>';

function bagMark(n) {
  return el("b", { class: "bag-count", html: BAG_ICON }, el("span", {}, num(n)));
}

function priceMark(row) {
  const [id, , cost, bits] = row;
  const left = pouchOf(id);
  if (left) return bagMark(left);
  if (cost >= 0) return el("b", { class: "price-mark" }, cost ? num(cost) : "Free");
  const sku = bitsFor(`throw-${bits}`);
  return sku ? el("b", { class: "price-mark gem" }, num(sku)) : el("small", { class: "quiet" }, "Bits only");
}

function throwCard(row) {
  const [id, name] = row;
  const left = pouchOf(id);
  return el("button", { type: "button", class: "shop-card", "aria-label": left ? `${name}, ${left} in your Bag` : name,
                        onclick: () => { state.item = id; state.throwOpen = id; state.many = 1; $("view").scrollTop = 0; draw(); } },
    el("b", {}, name), el("img", { src: itemPicture(id), alt: "" }), priceMark(row));
}

function drawThrowItem(view, items, extras) {
  const row = items.find(([id]) => id === state.item);
  if (!row) return;
  const [id, name, cost, bits, tag] = row;
  const left = pouchOf(id);
  const sku = bitsFor(`throw-${bits}`);
  const at = Array.isArray(state.aimAt) ? state.aimAt : null;
  view.append(el("p", { class: "say" }, tag === "note" ? "Write the message, tap the stream, then Throw" : "Tap the stream, then Throw"));
  const mark = el("img", { class: "aim-mark", src: itemPicture(id), alt: "" });
  const place = (x, y) => { mark.style.left = `${x * 100}%`; mark.style.top = `${y * 100}%`; mark.hidden = false; };
  mark.hidden = true;
  const aim = el("div", { class: "aim big", role: "button", tabindex: "0", "aria-label": `Tap where ${name} lands on the stream` },
    el("i", { class: "aim-corner" }, "The Stream"), at ? "" : el("span", { class: "quiet" }, aimWords(tag)), mark);
  if (at) place(at[0], at[1]);
  const set = (x, y) => {
    const first = !state.aimAt;
    state.aimAt = [Math.min(1, Math.max(0, x)), Math.min(1, Math.max(0, y))];
    if (first) draw(); else place(state.aimAt[0], state.aimAt[1]);
  };
  aim.addEventListener("click", (event) => {
    const box = aim.getBoundingClientRect();
    set((event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height);
  });
  aim.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") set(0.5, 0.5); });
  view.append(el("div", { class: "throw-aim" }, aim,
    $("open") ? el("button", { type: "button", class: "pill", onclick: aimOnVideo }, "Aim On The Video") : ""));
  if (tag === "note") {
    const input = el("input", { type: "text", maxlength: "100", placeholder: "What Chimeling says", "aria-label": "Your message", value: state.message });
    input.addEventListener("input", () => { state.message = input.value; });
    view.append(section("Your Message", input, el("p", { class: "quiet small" }, "Shown on stream, and read out if the streamer has Text to Speech on.")));
  }
  const where = () => (state.aimAt ? state.aimAt : [0.2 + 0.6 * Math.random(), 0.25 + 0.5 * Math.random()]);
  const go = (way) => { state.pay = way; const [x, y] = where(); throwAt(x, y); };
  const waiting = resting();
  if (left) {  // from the Bag: nothing is charged, and it says so
    view.append(el("div", { class: "bag-note", html: BAG_ICON }, el("span", {}, `Using your Bag: ${left.toLocaleString()} saved. Nothing is charged.`)),
      waiting ? el("button", { type: "button", class: "primary wide", disabled: "" }, ticking("Again in ", Math.ceil(state.restUntil / 1000)))
        : el("button", { type: "button", class: "primary wide go", onclick: () => go("pouch") }, `Throw From Bag · ${left.toLocaleString()} left`),
      el("p", { class: "quiet small center" }, left > 1 ? `After this one: ${(left - 1).toLocaleString()} left.`
        : cost > 0 ? `This is the last one. Then it's ${Number(cost).toLocaleString()} again.` : "This is the last one in your Bag."));
    return;
  }
  const canBundle = extras.bundles && cost > 0;
  if (canBundle) {
    const [off10, off25] = extras.bundles;
    const price = (n) => (n === 1 ? cost : Math.round((cost * n * (100 - (n === 10 ? off10 : off25))) / 100));
    if (![1, 10, 25].includes(state.many)) state.many = 1;
    view.append(el("div", { class: "amounts", role: "radiogroup", "aria-label": "How many" }, [1, 10, 25].map((n) => el("button", {
      type: "button", role: "radio", "aria-checked": state.many === n ? "true" : "false", onclick: () => { state.many = n; draw(); },
    }, el("b", {}, String(n)), el("small", { class: "price-mark" }, num(price(n)))))));
    const n = state.many;
    view.append(n === 1
      ? (waiting ? el("button", { type: "button", class: "primary wide", disabled: "" }, ticking("Again in ", Math.ceil(state.restUntil / 1000)))
        : el("button", { type: "button", class: "primary gold wide go", "aria-label": `Throw ${name} for ${cost.toLocaleString()} ${pointsUnit()}`, onclick: () => go("points") },
          el("span", {}, at ? "Throw Here" : "Throw"), el("b", { class: "mark" }, num(cost))))
      : el("button", { type: "button", class: "primary gold wide go", "aria-label": `${n} into your Bag for ${price(n).toLocaleString()} ${pointsUnit()}`,
                       onclick: () => act({ kind: "throw", id, n, x: 0, y: 0 }, "Putting them in your Bag…") },
        el("span", {}, `Get ${n} For Your Bag`), el("b", { class: "mark" }, num(price(n)))),
      el("p", { class: "quiet small center" }, n === 1 ? "None in your Bag. Get 10 or 25 to save some for later."
        : "They go in your Bag, then you throw them one at a time for nothing more."));
  } else if (cost >= 0) {
    view.append(waiting ? el("button", { type: "button", class: "primary wide", disabled: "" }, ticking("Again in ", Math.ceil(state.restUntil / 1000)))
      : cost > 0 ? el("button", { type: "button", class: "primary gold wide go", onclick: () => go("points") }, el("span", {}, at ? "Throw Here" : "Throw"), el("b", { class: "mark" }, num(cost)))
        : el("button", { type: "button", class: "primary wide go", onclick: () => go("points") }, "Throw Free"));
  }
  if (sku) {  // Bits: Twitch's words are "use", never pay, buy or spend (6.5)
    view.append(el("button", { type: "button", class: "bits-button go", "aria-label": `${at ? "Throw here" : "Throw"}: use ${Number(sku).toLocaleString()} Bits`, onclick: () => go("bits") },
      el("span", {}, cost >= 0 ? "Or Use Bits" : at ? "Throw Here" : "Throw"), el("b", { class: "bits" }, num(sku))));
  }
  if (cost < 0 && !sku) view.append(el("p", { class: "away" }, noWay(row)));
}

function drawThrow(view) {
  const items = state.throws || [];
  const extras = state.snapshot.acorn || {};
  if (!items.some(([id]) => id === state.item)) state.item = items.length ? items[0][0] : "";
  // (Peony: "on" is false while the stream isn't drawing Acorn Toss; said before anyone presses)
  // (Peony, Acorn Toss v94: "paused" comes with "on": false while the streamer has Pause Throws on)
  if (extras.on === false && !state.away) view.append(el("p", { class: "away" }, extras.paused
    ? "The streamer paused throws for now. No points are taken, and anything thrown with Bits is saved in your Pouch for later."
    : "Acorn Toss isn't on stream right now. No points are taken, and anything thrown with Bits is saved in your Pouch for later."));
  const storm = state.snapshot.storm;
  if (storm && storm.until) view.append(card(ticking("Acorn Storm! Free for ", storm.until), "Every throw is free", "live"));
  else if (storm && (storm.goal || storm.bits_goal)) {
    const share = Math.max(storm.goal ? storm.spent / storm.goal : 0, storm.bits_goal ? storm.bits / storm.bits_goal : 0);
    const said = [storm.goal ? `${storm.spent.toLocaleString()} of ${storm.goal.toLocaleString()} ${pointsUnit()}` : "",
                  storm.bits_goal ? `${storm.bits.toLocaleString()} of ${storm.bits_goal.toLocaleString()} Bits` : ""]
      .filter(Boolean).join(" or ");
    view.append(section("Acorn Storm", el("div", { class: "bar gold" }, el("i", { style: `width:${Math.round(100 * share)}%` })),
      el("p", { class: "quiet small" }, `${said} thrown. At the goal, every throw is free for a little while.`)));
  }
  if (extras.golden) {
    const g = extras.golden;
    view.append(section("Golden Acorn", el("div", { class: "bar golden" }, el("i", { style: `width:${Math.round((100 * g.got) / g.goal)}%` })),
      el("p", { class: "quiet small" }, `${g.got.toLocaleString()} of ${g.goal.toLocaleString()} Bits. `
        + "Whoever's Bits reach the goal throws the Golden Acorn.")));
  }
  // (the redesign, user 2026-12-27) one board of picture cards, each with its price, or how many are in the Bag;
  // tapping one opens its page: tap the stream, then throw
  const open = items.find(([id]) => id === state.throwOpen);
  if (open) {
    state.item = open[0];
    return drawThrowItem(view, items, extras);
  }
  state.throwOpen = "";
  state.aimAt = null;
  const groupOf = (row) => (row[4] === "note" ? "special" : row[4]) || "plain";
  const kinds = [["plain", "Throwables"], ...GROUPS].filter(([g]) => items.some((row) => groupOf(row) === g));
  if (!kinds.some(([g]) => g === state.throwGroup)) state.throwGroup = "";
  view.append(el("p", { class: "say" }, "Throw something at the stream!"));
  if (kinds.length > 1) {
    view.append(el("nav", { class: "chips", role: "tablist", "aria-label": "Kinds" }, [["", "All"], ...kinds].map(([g, title]) =>
      el("button", { type: "button", role: "tab", "aria-selected": g === state.throwGroup ? "true" : "false",
                     onclick: () => { state.throwGroup = g; $("view").scrollTop = 0; draw(); } }, title))));
  }
  const about = GROUPS.find(([g]) => g === state.throwGroup);
  if (about) view.append(el("p", { class: "quiet small throw-about" }, about[2]));
  const shown = items.filter((row) => !state.throwGroup || groupOf(row) === state.throwGroup);
  view.append(el("div", { class: "shop-cards" }, shown.map(throwCard)));
  if (extras.stamps) drawStamps(view, extras.stamps);
  if (extras.medals) drawMedals(view);
}

const GROUPS = [
  ["special", "Specials", "The Village Critters take over the stream, with sound."],
  ["scare", "Scares", "Give the streamer a fright, with a loud sound."],
  ["meme", "Memes", "Stick something on the streamer, or play a meme sound."],
  ["show", "Screen Shows", "Weather and parties over the whole stream, with sound."],
  // (user 2026-12-26 "1 2 3 n 4", Peony's acorn_trouble: shown once the streamer's Acorn Toss has them)
  ["sound", "Sound Pranks", "Play a sound at the streamer. Nothing to see, plenty to hear."],
  ["trouble", "Screen Trouble", "Shake, flip, blur or ink the whole stream for a few seconds."],
  ["mess", "Sticky Messes", "A big mess that stays until the streamer wipes it off."],
];

function aimWords(tag) {
  if (tag === "meme") return "Tap The Streamer's Face";
  return tag ? "Tap Where It Happens" : "Tap Where It Lands";
}

function drawPouch(view) {
  const rows = ((state.acorn || {}).p || []).filter(([id]) => !["basket", "snap", "snap_bits"].includes(id)
    && !id.startsWith("boost:") && !id.startsWith("draw:")
    && !id.startsWith("bag-") && !id.startsWith("bait-"));  // (Critter Catch's Basket bag has its own card; Pond Cast's bait isn't thrown)  // (Doodle Patch turns show on its own page)
  if (!rows.length) return;
  view.append(section("Your Pouch", el("ul", { class: "menu" }, rows.map(([id, n]) => el("li", {},
    el("button", { type: "button", class: "link", onclick: () => { state.item = id; state.pay = "pouch"; state.throwOpen = id; openTab("throw"); } },
      el("img", { src: itemPicture(id), alt: "", class: "tiny" }), el("span", {}, nameOf(id))),
    el("b", {}, `×${n}`)))),
    el("p", { class: "quiet small" }, "Kept for you between streams. Pick one and tap where it lands.")));
}

function drawStamps(view, stamps) {
  const s = (state.acorn || {}).s || [0, stamps.goal, 0, 0];
  const [row, goal, today, missed] = s;
  const dots = el("div", { class: "stamps", role: "img", "aria-label": `${row} of ${goal} stamps` },
    Array.from({ length: goal }, (_, i) => el("i", { class: i < row ? "on" : "" })));
  const buyMissed = missed && bitsFor(`throw-${stamps.bits}`)
    ? el("button", { type: "button", class: "bits-button", onclick: () => buy(`throw-${stamps.bits}`, { kind: "stamp" }) },
        el("span", {}, "Get the Stamp You Missed"), el("b", { class: "bits" }, num(stamps.bits))) : "";
  view.append(section("Stamp Card", dots,
    today ? el("p", { class: "quiet small" }, "You have today's stamp. Come back next stream!")
      : el("button", { type: "button", class: "primary wide", onclick: () => act({ kind: "stamp" }, "Stamping…") }, "Stamp Today"),
    buyMissed,
    el("p", { class: "quiet small" }, `${goal} streams in a row fill the card and win a free special.`)));
}

function drawMedals(view) {
  const rows = ((state.acorn || {}).m || []).filter(([, medal]) => medal);
  const golden = (state.acorn || {}).g || 0;
  if (!rows.length && !golden) return;
  view.append(section("Your Medals", el("ul", { class: "menu" },
    golden ? el("li", {}, el("span", {}, "Golden Acorn"), el("b", { class: "medal golden" }, `×${golden}`)) : "",
    rows.map(([id, medal, n]) => el("li", {}, el("span", {}, `${nameOf(id)} · ${n} thrown`),
      el("b", { class: `medal ${medal}` }, MEDAL[medal] || medal))))));
}

function awayLine(view) {
  if (state.away) view.append(el("p", { class: "away" }, "The streamer's SprigCast isn't connected right now. Playing and buying are paused, and nothing can be used."));
}

// Every tap says something (user 2026-12-26: "tried buying in the twitch extension but there was no feedback")
function say(text) {
  state.note = text;
  draw();
}

function throwAt(x, y) {
  if (!state.item) return say("Pick something to throw first.");
  if (resting()) return say(`Your arm needs a rest: throw again in ${resting()} s.`);
  const body = { kind: "throw", id: state.item, x: Math.round(x * 1000) / 1000, y: Math.round(y * 1000) / 1000 };
  const item = (state.throws || []).find(([id]) => id === state.item) || [];
  if (item[4] === "note") body.note = state.message.slice(0, 100);
  state.threwFree = false;
  if (state.pay === "pouch" && pouchOf(state.item)) act({ ...body, pouch: true }, "Throwing from your Pouch…");
  else if (state.pay === "bits" && bitsFor(`throw-${item[3]}`)) buy(`throw-${item[3]}`, body);
  else if (item[2] >= 0) { state.threwFree = item[2] === 0; act(body, "Throwing…"); }
  else say(state.bitsOn ? "Pick Use Bits for this one, then tap again." : "This one is thrown with Bits, and Bits aren't on for this channel.");
}

// Behind the video: the window hides, and a tap anywhere on the video throws there
function aimOnVideo() {
  const app = $("app");
  app.hidden = true;
  const layer = el("div", { class: "aim-layer" }, el("span", {}, "Tap the video where it lands · Esc to stop"));
  const stop = () => {
    layer.remove();
    app.hidden = false;
    document.removeEventListener("keydown", esc);
  };
  const esc = (event) => { if (event.key === "Escape") stop(); };
  layer.addEventListener("click", (event) => {
    stop();
    throwAt(event.clientX / window.innerWidth, event.clientY / window.innerHeight);
  });
  document.addEventListener("keydown", esc);
  document.body.append(layer);
}

function drawBloom(view) {
  const b = state.snapshot.bloom;
  view.append(el("div", { class: "card hero" },
    el("small", { class: "quiet" }, `Level ${b.level}`),
    el("div", { class: "petals" }, [...(b.letters || "")].map((ch) => el("b", { class: ch === "?" ? "hidden" : "" }, ch))),
    b.ends ? el("small", { class: "quiet" }, ticking("Time left ", b.ends)) : ""));
  view.append(section("Words", el("ul", { class: "words" }, (b.rows || []).map(([len, word, who]) => el("li", {
    class: word ? "found" : "" }, word ? el("span", {}, word) : el("span", { class: "slots" }, "▢".repeat(len)),
    who ? el("small", { class: "quiet" }, who) : "")))));
  const input = el("input", { type: "text", maxlength: "20", autocomplete: "off", placeholder: "Type a word",
                              "aria-label": "Your word" });
  const send = () => {
    const word = input.value.trim();
    if (word) act({ kind: "guess", word }, "Checking…");
  };
  input.addEventListener("keydown", (event) => { if (event.key === "Enter") send(); });
  view.append(section("Your Guess", el("div", { class: "row" }, input,
    el("button", { type: "button", class: "primary", onclick: send }, "Send"))));
  drawBoosts(view, "word_bloom", b.boosts);
}

// Face & Voice (user 2026-12-27, approved 12-29): viewers put a filter on the streamer's webcam (Critter Faces), one
// at a time. Simple ones are free; detailed ones use Bits (a boost: one that can't go on now is saved in their Bag).
// Names, groups and pictures come in the zip (faces.json, faces/<id>.webp); the snapshot only carries each filter's
// Bits (0: free), the one on now, when the next free pick can go on, and whether the camera is on stream.
const FACE_CHIPS = [["all", "All"], ["free", "Free"], ["Critters", "Critters"], ["wear", "Wear"], ["fruit", "Fruit"], ["more", "More"]];
const FACE_GROUP = { Critters: "Critters", Wear: "wear", Holidays: "wear", Fruit: "fruit", Characters: "fruit" };

function loadFaces() {
  if (state.faceNames || state.faceAsked) return;
  state.faceAsked = true;
  fetch("faces.json").then((r) => r.json()).then((names) => { state.faceNames = names || {}; draw(); })
    .catch(() => { state.faceNames = {}; draw(); });
}

function faceName(id) {
  const known = (state.faceNames || {})[id];
  return known ? known[0] : `${String(id)[0].toUpperCase()}${String(id).slice(1)}`;
}

function facePicture(id, cls = "") {
  const image = el("img", { src: `faces/${id}.webp`, alt: "", class: cls });
  image.addEventListener("error", () => image.replaceWith(glyph("faces", cls ? "glyph face-glyph big" : "glyph face-glyph")));
  return image;
}

// Every filter a viewer can pick now: {id, name, chip, bits (Twitch's product), free, saved}
function faceRows() {
  const faces = state.snapshot.faces || {};
  const names = state.faceNames || {};
  return (faces.b || []).map(([id, bits]) => {
    const saved = pouchOf(`boost:critter_faces:${id}`);
    const sku = bits ? bitsFor(`boost-${bits}`) : 0;
    if (bits && !sku && !saved) return null;  // a Bits filter with no product set up (or no Bits on this channel)
    const group = (names[id] || [])[1] || "";
    return { id, name: faceName(id), chip: FACE_GROUP[group] || "more", bits, sku, free: !bits, saved };
  }).filter(Boolean);
}

function faceMark(row) {
  if (row.saved) return bagMark(row.saved);
  return row.free ? el("b", { class: "price-mark free" }, "Free") : el("b", { class: "price-mark gem" }, num(row.sku));
}

function faceBand(faces) {
  if (!faces.on) return "";
  const [id, by, ends] = faces.on;
  return el("div", { class: "now-band" }, facePicture(id), el("span", {}, el("b", {}, `${faceName(id)} is on`),
    el("small", {}, `Picked by ${by} · `, ticking("", ends, " left"))));
}

function drawFaces(view) {
  const hasFaces = ((state.snapshot.faces || {}).b || []).length > 0, hasVoices = ((state.snapshot.voices || {}).b || []).length > 0;
  if (!hasFaces || (hasVoices && state.fvTab === "voices")) state.fvTab = hasVoices ? "voices" : "filters";
  else state.fvTab = "filters";
  if (hasFaces && hasVoices && !state.faceOpen && !state.voiceOpen) {
    view.append(el("nav", { class: "seg2", role: "tablist", "aria-label": "Face or voice" }, [["filters", "Filters"], ["voices", "Voices"]].map(([tab, title]) =>
      el("button", { type: "button", role: "tab", "aria-selected": tab === state.fvTab ? "true" : "false",
                     onclick: () => { state.fvTab = tab; $("view").scrollTop = 0; draw(); } }, title))));
  }
  if (state.fvTab === "voices") return drawVoices(view);
  state.voiceOpen = "";
  loadFaces();
  const faces = state.snapshot.faces || {};
  if (faces.shown === false) view.append(el("p", { class: "away" }, "The streamer's camera isn't on stream right now, so filters wait until it is."));
  const rows = faceRows();
  const open = rows.find((row) => row.id === state.faceOpen);
  if (open) return drawFace(view, faces, open);
  state.faceOpen = "";
  view.append(el("p", { class: "say" }, "Put a filter on the streamer's face"));
  view.append(bothBand(faces, state.snapshot.voices || {}));
  const chips = FACE_CHIPS.filter(([chip]) => chip === "all" || rows.some((row) => (chip === "free" ? row.free : row.chip === chip)));
  if (!chips.some(([chip]) => chip === state.faceChip)) state.faceChip = "all";
  if (chips.length > 2) {
    view.append(el("nav", { class: "chips tight", role: "tablist", "aria-label": "Kinds" }, chips.map(([chip, title]) =>
      el("button", { type: "button", role: "tab", "aria-selected": chip === state.faceChip ? "true" : "false",
                     onclick: () => { state.faceChip = chip; $("view").scrollTop = 0; draw(); } }, title))));
  }
  const shown = rows.filter((row) => state.faceChip === "all" || (state.faceChip === "free" ? row.free : row.chip === state.faceChip));
  view.append(el("div", { class: "shop-cards" }, shown.map((row) =>
    el("button", { type: "button", class: faces.on && faces.on[0] === row.id ? "shop-card on-now" : "shop-card",
                   onclick: () => { state.faceOpen = row.id; $("view").scrollTop = 0; draw(); } },
      faces.on && faces.on[0] === row.id ? el("i", { class: "live-pill" }, "On") : "",
      el("b", {}, row.name), facePicture(row.id), faceMark(row)))));
}

function drawFace(view, faces, row) {
  view.append(el("div", { class: "item-hero" }, facePicture(row.id, "item-big"), el("b", {}, row.name),
    el("small", {}, row.saved ? `You have ${row.saved} saved` : row.free ? "Free" : "Uses Bits")));
  const band = faceBand(faces);
  if (band) view.append(band);
  const now = Date.now() / 1000;
  const body = { kind: "boost", part: "critter_faces", id: row.id };
  // (Marigold) nothing can go on while the camera isn't on stream, and Bits wait until no other filter is on, so a
  // viewer never uses Bits and sees nothing happen
  const off = faces.shown === false;
  const busy = !!faces.on && faces.on[2] > now;
  const waitFor = (words) => el("button", { type: "button", class: `${row.free || row.saved ? "primary wide" : "bits-button"} go`, disabled: "" }, words);
  if (row.saved) {
    view.append(off ? waitFor("Waiting For The Camera")
      : busy ? waitFor(ticking("Put It On in ", faces.on[2]))
        : el("button", { type: "button", class: "primary wide go", onclick: () => act({ ...body, saved: true }, "Putting it on…") }, "Put It On From Your Bag"),
      el("p", { class: "quiet small center" }, "Nothing is charged."));
  } else if (row.free) {
    view.append(off ? waitFor("Waiting For The Camera")
      : faces.ready > now ? waitFor(ticking("Put It On in ", faces.ready))
        : el("button", { type: "button", class: "primary wide go", onclick: () => act({ kind: "face", id: row.id }, "Putting it on…") }, "Put It On · Free"),
      off ? "" : el("p", { class: "quiet small center" }, "Free filters take turns, one at a time."));
  } else {
    view.append(off ? waitFor("Waiting For The Camera")
      : busy ? waitFor(ticking("Put It On in ", faces.on[2]))
        : el("button", { type: "button", class: "bits-button go", "aria-label": `Put ${row.name} on: use ${row.sku} Bits`, onclick: () => buy(`boost-${row.bits}`, body) },
          el("span", {}, "Put It On"), el("b", { class: "bits" }, num(row.sku))),
      off ? "" : el("p", { class: "quiet small center" }, busy ? "Another filter is on. Yours can go on when it ends." : "Shows on stream right away."));
  }
}

// Viewer Voices (Sorrel's voice_viewers, Tools → Voices): the Voices tab of Face & Voice. A voice goes on the
// streamer's mic for a while; plain ones are free, the rest use Bits. Voices queue, so one picked while another is on
// waits its turn. Names, groups and icons come in the zip (voices.json: {id: [name, group, icon]}, voices/<icon>.webp).
const VOICE_CHIPS = [["all", "All"], ["free", "Free"], ["Critters", "Critters"], ["Scary", "Scary"], ["Silly", "Silly"], ["more", "More"]];

function loadVoices() {
  if (state.voiceNames || state.voiceAsked) return;
  state.voiceAsked = true;
  fetch("voices.json").then((r) => r.json()).then((names) => { state.voiceNames = names || {}; draw(); })
    .catch(() => { state.voiceNames = {}; draw(); });
}

function voiceName(id) {
  const known = (state.voiceNames || {})[id];
  if (!known) loadVoices();
  return known ? known[0] : String(id).split("_").map((w) => `${w[0].toUpperCase()}${w.slice(1)}`).join(" ");
}

function voicePicture(id, cls = "") {
  const icon = ((state.voiceNames || {})[id] || [])[2] || id;
  const image = el("img", { src: `voices/${icon}.webp`, alt: "", class: cls });
  image.addEventListener("error", () => image.replaceWith(glyph("faces", cls ? "glyph face-glyph big" : "glyph face-glyph")));
  return image;
}

function voiceRows() {
  const voices = state.snapshot.voices || {};
  const names = state.voiceNames || {};
  return (voices.b || []).map(([id, bits]) => {
    const saved = pouchOf(`boost:voices:${id}`);
    const sku = bits ? bitsFor(`boost-${bits}`) : 0;
    if (bits && !sku && !saved) return null;  // a Bits voice with no product set up (or no Bits on this channel)
    const group = (names[id] || [])[1] || "";
    return { id, name: voiceName(id), chip: ["Critters", "Scary", "Silly"].includes(group) ? group : "more", bits, sku, free: !bits, saved };
  }).filter(Boolean);
}

function voiceBand(voices) {
  if (!voices.on) return "";
  const [id, by, ends] = voices.on;
  const waiting = voices.waiting ? ` · ${voices.waiting} waiting` : "";
  return el("div", { class: "now-band" }, voicePicture(id), el("span", {}, el("b", {}, `${voiceName(id)} is on`),
    el("small", {}, by ? `Picked by ${by} · ` : "", ticking("", ends, " left"), waiting)));
}

// (the approved drawing) a filter and a voice on together share one band
function bothBand(faces, voices) {
  if (!faces.on || !voices.on) return faceBand(faces) || voiceBand(voices);
  const waiting = voices.waiting ? ` · ${voices.waiting} waiting` : "";
  return el("div", { class: "now-band" }, facePicture(faces.on[0]),
    el("span", { class: "grow" }, el("b", {}, `${faceName(faces.on[0])} + ${voiceName(voices.on[0])}`),
      el("small", {}, ticking("Face ", faces.on[2]), " · ", ticking("Voice ", voices.on[2]), waiting)), voicePicture(voices.on[0]));
}

function drawVoices(view) {
  loadVoices();
  const voices = state.snapshot.voices || {};
  const rows = voiceRows();
  const open = rows.find((row) => row.id === state.voiceOpen);
  if (open) return drawVoice(view, voices, open);
  state.voiceOpen = "";
  view.append(el("p", { class: "say" }, "Change the streamer's voice"));
  view.append(bothBand(state.snapshot.faces || {}, voices));
  const chips = VOICE_CHIPS.filter(([chip]) => chip === "all" || rows.some((row) => (chip === "free" ? row.free : row.chip === chip)));
  if (!chips.some(([chip]) => chip === state.voiceChip)) state.voiceChip = "all";
  if (chips.length > 2) {
    view.append(el("nav", { class: "chips tight", role: "tablist", "aria-label": "Kinds" }, chips.map(([chip, title]) =>
      el("button", { type: "button", role: "tab", "aria-selected": chip === state.voiceChip ? "true" : "false",
                     onclick: () => { state.voiceChip = chip; $("view").scrollTop = 0; draw(); } }, title))));
  }
  const shown = rows.filter((row) => state.voiceChip === "all" || (state.voiceChip === "free" ? row.free : row.chip === state.voiceChip));
  view.append(el("div", { class: "shop-cards" }, shown.map((row) =>
    el("button", { type: "button", class: voices.on && voices.on[0] === row.id ? "shop-card on-now" : "shop-card",
                   onclick: () => { state.voiceOpen = row.id; $("view").scrollTop = 0; draw(); } },
      voices.on && voices.on[0] === row.id ? el("i", { class: "live-pill" }, "On") : "",
      el("b", {}, row.name), voicePicture(row.id), faceMark(row)))));
}

function drawVoice(view, voices, row) {
  view.append(el("div", { class: "item-hero" }, voicePicture(row.id, "item-big"), el("b", {}, row.name),
    el("small", {}, row.saved ? `You have ${row.saved} saved` : row.free ? "Free" : "Uses Bits")));
  const band = voiceBand(voices);
  if (band) view.append(band);
  const busy = !!voices.on && voices.on[2] > Date.now() / 1000;
  const body = { kind: "boost", part: "voices", id: row.id };
  const note = el("p", { class: "quiet small center" }, busy ? "Another voice is on. Yours goes on after it." : "Plays on stream right away.");
  if (row.saved) {
    view.append(el("button", { type: "button", class: "primary wide go", onclick: () => act({ ...body, saved: true }, "Putting it on…") }, "Put It On From Your Bag"), note);
  } else if (row.free) {
    view.append(el("button", { type: "button", class: "primary wide go", onclick: () => act({ kind: "voice", id: row.id }, "Putting it on…") }, "Put It On · Free"), note);
  } else {
    view.append(el("button", { type: "button", class: "bits-button go", "aria-label": `Put ${row.name} on: use ${row.sku} Bits`, onclick: () => buy(`boost-${row.bits}`, body) },
      el("span", {}, "Put It On"), el("b", { class: "bits" }, num(row.sku))), note);
  }
}

// A game's boosts (user 2026-12-24, Bits in applicable places): a named thing that happens now, for Bits. Twitch's
// rules: never a bet, a prize draw or better odds. One SprigCast couldn't play is saved for the viewer (their Pouch,
// "boost:<game>:<id>") and used from here with no more Bits.
function drawBoosts(view, part, boosts, title = "") {
  // A row is [id, label, Bits] or, for one the game sells for the streamer's points, [id, label, 0, points]
  // (user 2026-12-26: "cast uses points and cast on the extension uses points")
  const rows = (boosts || []).map(([id, label, bits, points]) => {
    const sku = `boost-${bits}`;
    const saved = pouchOf(`boost:${part}:${id}`);
    const body = { kind: "boost", part, id };
    const forPoints = Number.isInteger(points) && points >= 0;
    if (!saved && !forPoints && !bitsFor(sku)) return null;
    return el("li", {}, el("span", {}, label, saved ? el("small", { class: "quiet" }, ` ${saved} saved`) : ""),
      saved ? el("button", { type: "button", class: "primary", onclick: () => act({ ...body, saved: true }, "Using your saved one…") }, "Use")
        : forPoints ? el("button", { type: "button", class: `primary small${points ? " gold" : ""}`,
                                     "aria-label": points ? `${label} for ${points.toLocaleString()} ${pointsUnit()}` : `${label}, free`,
                                     onclick: () => act({ ...body, points: true }, "Sending…") },
          points ? el("b", { class: "mark" }, num(points)) : "Free")
          : el("button", { type: "button", class: "bits-button small", "aria-label": `${label}: use ${bitsFor(sku)} Bits`,
                           onclick: () => buy(sku, body) }, el("b", { class: "bits" }, num(bitsFor(sku)))));
  }).filter(Boolean);
  const anyBits = (boosts || []).some(([id, , bits, points]) => !(Number.isInteger(points) && points >= 0) && bitsFor(`boost-${bits}`));
  if (rows.length) view.append(section(title || (anyBits ? "Use Bits" : "Right Now"), el("ul", { class: "menu boosts" }, rows)));
  return rows.length;
}

// Pond Cast under Shop (user 2026-12-26: "add bait to the shop to buy for fishing", then on the first page of rows
// "can we change this to be similar like acorn toss?"): the same shape as Acorn Toss. Pictures to pick from (the
// cast, each bait, each thing Bits do to the pond for everyone), the kinds on one line, and one bar with the picked
// thing, what it does, and its price as the one button. Bait and the cast are points only; the pond changes are Bits.
const POND_KINDS = [["fishing", "Your Fishing"], ["pond", "The Whole Pond"], ["weather_", "Weather"], ["move_", "Move The Pond"], ["prank_", "Pranks"]];
const POND_SAYS = { cast: "Casts your line into the pond", frenzy: "Fish bite fast for everyone for 3 minutes",
                    monster: "Wakes the Pond Monster for everyone to reel in", prank_splash: "A big splash over the stream",
                    prank_fish: "The biggest fish here swims across the stream", bait_all: "Everyone's next cast gets free bait, for 10 minutes",
                    tournament: "A tournament everyone joins for free", night: "Night at the pond for 10 minutes: night fish bite",
                    "weather_": "Changes the weather over the pond for 10 minutes", "move_": "Moves the pond there for everyone for 10 minutes" };

function loadBait() {
  if (state.baitNames || state.baitAsked) return;
  state.baitAsked = true;
  fetch("bait.json").then((r) => r.json()).then((names) => { state.baitNames = names || {}; draw(); })
    .catch(() => { state.baitNames = {}; draw(); });
}

function drawPond(view) {
  const pond = state.snapshot.pond || {};
  const unit = pointsUnit();
  const names = state.baitNames || {};
  // every thing on the page as {id, name, kind, picture, says, and how it is paid}
  const items = [];
  for (const [id, label, bits, points] of pond.boosts || []) {
    const forPoints = Number.isInteger(points) && points >= 0;
    const saved = pouchOf(`boost:pond_cast:${id}`);
    if (!forPoints && !saved && !bitsFor(`boost-${bits}`)) continue;
    const kind = forPoints ? "fishing" : (POND_KINDS.find(([prefix]) => prefix.endsWith("_") && id.startsWith(prefix)) || ["pond"])[0];
    items.push({ id, name: String(label).split(" · ")[0], kind, picture: `pond/${id}.png`,
                 says: POND_SAYS[id] || POND_SAYS[kind] || "", saved, points: forPoints ? points : -1, bits: forPoints ? 0 : bitsFor(`boost-${bits}`),
                 body: { kind: "boost", part: "pond_cast", id } });
  }
  const bait = (Array.isArray(pond.bait) ? pond.bait : []).filter((row) => /^[a-z0-9_]{1,16}$/.test(row[0]) && row[1] > 0);
  if (bait.length && state.linked) {
    loadBait();
    bait.forEach(([id, cost], at) => {
      const [name, says] = names[id] || [`${id[0].toUpperCase()}${id.slice(1)}`, ""];
      items.splice(1 + at, 0, { id: `bait-${id}`, name, kind: "fishing", picture: `pond/bait-${id}.png`, bait: id,
                                says: says ? `${says[0].toUpperCase()}${says.slice(1)}` : "Bait for your hook", points: cost, bits: 0,
                                have: pouchOf(`bait-${id}`) });
    });
  }
  if (!items.length) return view.append(el("p", { class: "quiet" }, "Nothing is out at the pond right now."));
  const kinds = POND_KINDS.filter(([k]) => items.some((item) => item.kind === k));
  if (!kinds.some(([k]) => k === state.pondKind)) state.pondKind = "";
  if (kinds.length > 3) {
    const now = (kinds.find(([k]) => k === state.pondKind) || ["", "All"])[1];
    view.append(el("button", { type: "button", class: "board-pick", "aria-expanded": state.pondOpen ? "true" : "false",
                               onclick: () => { state.pondOpen = !state.pondOpen; draw(); } },
      el("small", { class: "quiet" }, "Showing"), el("b", {}, now), el("span", { class: "pill" }, state.pondOpen ? "Close" : "Change")));
  }
  if (kinds.length > 1 && (kinds.length <= 3 || state.pondOpen)) {
    view.append(el("nav", { class: "throw-kinds", role: "tablist", "aria-label": "Kinds" }, [["", "All"], ...kinds].map(([k, title]) =>
      el("button", { type: "button", role: "tab", "aria-selected": k === state.pondKind ? "true" : "false",
                     onclick: () => { state.pondKind = k; state.pondOpen = false; $("view").scrollTop = 0; draw(); } }, title))));
  }
  const shown = items.filter((item) => !state.pondKind || item.kind === state.pondKind);
  if (!shown.some((item) => item.id === state.pondItem)) state.pondItem = shown[0].id;
  const picture = (item) => {
    const image = el("img", { src: item.picture, alt: "" });
    image.addEventListener("error", () => { if (!image.src.endsWith("/cast.png")) image.src = "pond/cast.png"; });
    return image;
  };
  view.append(el("ul", { class: "throw-grid bag" }, shown.map((item) => el("li", {},
    el("button", { type: "button", class: "throw-cell", "aria-pressed": item.id === state.pondItem ? "true" : "false",
                   "aria-label": item.bait ? `${item.name}, ${item.have} in your bag` : item.name,
                   onclick: () => { state.pondItem = item.id; draw(); } },
      picture(item), el("b", {}, item.name),
      item.bait ? el("i", { class: "throw-count" }, `×${item.have.toLocaleString()}`) : item.saved ? el("i", { class: "throw-count" }, `×${item.saved}`) : "")))));
  const item = shown.find((it) => it.id === state.pondItem);
  const price = (n) => num(n);
  const button = item.bait
    ? el("button", { type: "button", class: "primary gold wide", "aria-label": `Get one ${item.name} for ${price(item.points)} ${unit}`,
                     onclick: () => act({ kind: "bait", id: item.bait, n: 1 }, `Getting a ${item.name}…`) },
        el("span", {}, "Get 1"), el("b", { class: "mark" }, price(item.points)))
    : item.saved ? el("button", { type: "button", class: "primary wide", onclick: () => act({ ...item.body, saved: true }, "Using your saved one…") }, "Use Your Saved One")
      : item.points > 0 ? el("button", { type: "button", class: "primary gold wide", "aria-label": `${item.name} for ${price(item.points)} ${unit}`,
                                         onclick: () => act({ ...item.body, points: true }, "Sending…") },
        el("span", {}, item.name), el("b", { class: "mark" }, price(item.points)))
        : item.points === 0 ? el("button", { type: "button", class: "primary wide", onclick: () => act({ ...item.body, points: true }, "Sending…") }, `${item.name} Free`)
          : el("button", { type: "button", class: "bits-button", "aria-label": `${item.name}: use ${price(item.bits)} Bits`,
                           onclick: () => buy(`boost-${item.bits}`, item.body) },
            el("span", {}, "Use"), el("b", { class: "bits" }, price(item.bits)));
  view.append(el("div", { class: "throw-dock" },
    el("div", { class: "throw-picked" },
      el("div", { class: "throw-more" }, picture(item), el("span", {}, el("b", {}, item.name), el("small", { class: "quiet" }, item.says)))),
    button));
}

// Subscribers get part of the points they use here back (SprigCast asks Twitch who is subscribed; what Twitch
// tells this page only words the line)
function subLine() {
  const back = state.snapshot.subs;
  if (!Array.isArray(back) || !back.some((n) => n > 0)) return "";
  const unit = pointsUnit();
  const sub = (window.Twitch.ext.viewer || {}).subscriptionStatus;
  const tier = sub && { 1000: 1, 2000: 2, 3000: 3 }[sub.tier];
  if (tier && back[tier - 1] > 0) {
    return el("p", { class: "quiet small sub-line" }, el("b", { class: "sub-mark" }, "Subscriber"),
      ` You get ${back[tier - 1]}% of the ${unit} you use back.`);
  }
  const tiers = back.map((n, i) => (n > 0 ? `${n}% Tier ${i + 1}` : "")).filter(Boolean).join(", ");
  return el("p", { class: "quiet small sub-line" }, `Subscribers get ${unit} back: ${tiers}.`);
}

// Critter Bingo: every viewer's card is made from the game and their Twitch id, the same way SprigCast makes it
// (store/critter_bingo.py: fnv, mulberry, pick), so it marks itself and SprigCast can check a Bingo
function fnv(text) {
  let h = 0x811c9dc5;
  for (const byte of new TextEncoder().encode(text)) {
    h ^= byte;
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

function mulberry(seed) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function shuffled(items, count, seedText) {
  const rand = mulberry(fnv(seedText));
  const out = items.slice();
  const most = Math.min(count, out.length);
  for (let i = 0; i < most; i++) {
    const j = i + Math.floor(rand() * (out.length - i));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out.slice(0, most);
}

function bingoCard(game, userId) {
  // your own squares: SprigCast sends the pool (the extension can't make it from the critters alone)
  const pool = game.pool || shuffled(state.village.map((c) => c.num), game.count, `${game.round}:pool`);
  const cells = shuffled(pool, game.size * game.size - (game.size === 5 ? 1 : 0), `${game.round}:${userId}`);
  if (game.size === 5) cells.splice(12, 0, 0);
  return cells;
}

// The ways to win (store/critter_bingo.py WIN_WORDS, shapes): the words, and the squares outlined for a shape
const BINGO_WINS = { line: "a full line across, down or corner to corner", corners: "all four corners",
                     x: "an X: both corner-to-corner lines", full: "every square" };
const BINGO_SHORT = { line: "Any Line", corners: "Four Corners", x: "An X", full: "Full Card" };

// " · next in 0:09", gone once it reaches 0 (a late call or an old snapshot never sits on 0:00)
function bingoNext(at) {
  const left = (at || 0) * 1000 - Date.now();
  if (left <= 500) return "";
  const part = el("span", {}, " · ", ticking("next in ", at));
  setTimeout(() => part.remove(), left);
  return part;
}

// Every group of squares that wins (store/critter_bingo.py shapes): rows, columns and both corner-to-corner lines
// for "line", else the one shape
function bingoShapes(size, win) {
  const all = [...Array(size * size).keys()];
  const diag = [all.filter((i) => i % (size + 1) === 0), all.filter((i) => i % (size - 1) === 0 && i > 0 && i < size * size - 1)];
  if (win === "corners") return [[0, size - 1, size * (size - 1), size * size - 1]];
  if (win === "x") return [[...new Set([...diag[0], ...diag[1]])]];
  if (win === "full") return [all];
  const lines = [...diag];
  for (let r = 0; r < size; r++) {
    lines.push(all.filter((i) => Math.floor(i / size) === r), all.filter((i) => i % size === r));
  }
  return lines;
}

// The win that's nearest on a card (`has`: each square marked or not): how many squares it still needs, and which
// squares it is. 0 to go is a Bingo, the same answer as critter_bingo.has_bingo (tests run both on the same cards)
function bingoAway(size, win, has) {
  let best = [], away = Infinity;
  for (const shape of bingoShapes(size, win)) {
    const left = shape.filter((i) => !has[i]).length;
    if (left < away) { away = left; best = shape; }
  }
  return { away, best };
}

// One of the calls before the newest, small: its picture, or the first letters of a square of words
function bingoChip(num, own) {
  const critter = state.village.find((c) => c.num === num);
  if (critter) return el("li", { title: critter.name }, el("img", { src: art(critter), alt: critter.name, loading: "lazy" }));
  const words = own[num] || "?";
  return el("li", { title: words, "aria-label": words, class: "own" }, words.split(" ").slice(0, 2).map((w) => w[0]).join("").toUpperCase());
}

// Fits the 500 px panel with no scrolling. Top: what was just called, how far the game is, the calls before it.
// Middle: the card (words get wider cells), the squares of the nearest win outlined. Bottom: how many to go, and
// BINGO!, bright once the card wins
function drawBingo(view) {
  const game = state.snapshot.bingo;
  const calls = game.called || [];
  const called = new Set(calls);
  const win = BINGO_WINS[game.win] ? game.win : "line";
  const lastNum = calls.slice(-1)[0];
  const own = game.squares || {};
  const last = state.village.find((c) => c.num === lastNum) || (own[lastNum] ? { name: own[lastNum], own: true } : null);
  const total = (game.pool || []).length || game.count || 0;
  view.append(el("div", { class: "card bingo-head" + (game.over ? "" : " live") },
    last && !last.own ? portrait(last, false, { alt: "" }, true) : el("i", { class: "bingo-dot" }, last ? "✓" : "…"),
    el("div", { class: "bingo-now" },
       el("small", { class: "quiet" }, game.over ? "Game over" : last ? (last.own ? "It happened" : "Just called") : "Starting soon…",
          bingoNext(game.next)),
       last ? el("b", {}, last.name) : el("b", {}, "Get ready")),
    el("div", { class: "bingo-count", title: "Calls so far" }, el("b", {}, `${calls.length}`), el("small", { class: "quiet" }, `of ${total}`))));
  const before = calls.slice(0, -1).reverse().slice(0, 7);
  view.append(el("div", { class: "bingo-row" },
    el("span", { class: "bingo-pill" }, `Win: ${BINGO_SHORT[win]}`),
    before.length ? el("ul", { class: "bingo-before", "aria-label": "Called before" }, before.map((num) => bingoChip(num, own))) : ""));
  const userId = window.Twitch.ext.viewer.id;
  if (state.linked && userId) {
    const cardCells = bingoCard(game, userId);
    const has = cardCells.map((num) => num === 0 || called.has(num));
    // the win that's nearest: its squares are outlined, and "to go" counts what it still needs
    const { away, best } = bingoAway(game.size, win, has);
    const near = new Set(win !== "line" || away <= 2 ? best : []);
    view.append(el("ul", { class: `bingo s${game.size}` + " wordy" + (away === 0 ? " won" : "") }, cardCells.map((num, i) => {
      const critter = state.village.find((c) => c.num === num);
      const marks = (has[i] ? "marked " : "") + (near.has(i) ? "goal " : "") + (own[num] ? "own" : "");
      if (own[num]) return el("li", { class: marks.trim(), title: own[num] }, el("em", {}, own[num]));
      return el("li", { class: marks.trim(), title: critter ? critter.name : "Free" }, critter
        ? [el("img", { src: art(critter), alt: critter.name, loading: "lazy" }), el("span", {}, critter.name)]
        : el("b", {}, "FREE"));
    })));
    if (!game.over) {
      view.append(el("div", { class: "bingo-go" },
        el("small", { class: away === 0 ? "bingo-ready" : "quiet" }, away === 0 ? "Your card wins: call it!"
          : `${away} to go · ${BINGO_WINS[win]}`),
        el("button", { type: "button", class: "wide " + (away === 0 ? "primary" : "bingo-wait"),
          onclick: () => act({ kind: "bingo", round: game.round }, "Checking your card…") }, "BINGO!")));
    }
  } else {
    view.append(el("p", { class: "quiet small bingo-win" }, `To win: ${BINGO_WINS[win]}. Cards are free.`));
  }
  if ((game.winners || []).length) {
    view.append(section("Winners", el("ol", { class: "board" }, game.winners.map((name, i) => el("li", {
      class: i < 3 ? `top${i + 1}` : "" }, el("i", { class: "rank" }, `${i + 1}`), el("span", {}, name))))));
  }
}

// Spend: Requests and Critter Memes, for the streamer's OK
function spendParts() {
  const on = new Set(state.snapshot.on || []);
  const parts = [];
  // Acorn Toss is something you buy and throw at any time, not a game (user 2026-12-26: "acorn toss should be an
  // overlay that can be used anytime", "Not a game"): it sits with what points and Bits are spent on
  if (on.has("acorn_toss") && (state.throws || []).length) parts.push(["throw", "Throw"]);
  if ((state.requests || []).length) parts.push(["requests", "Requests"]);
  if (on.has("critter_memes") && memePicks().length) parts.push(["memes", "Memes"]);
  return parts;
}

function drawRequests(view) {
  const note = el("input", { type: "text", maxlength: "100", placeholder: "A note (optional)", "aria-label": "A note" });
  view.append(section("Request", el("ul", { class: "menu" }, (state.requests || []).map(([id, name, cost]) => el("li", {},
    el("span", {}, name),
    el("button", { type: "button", class: cost ? "points points-button" : "pill", onclick: () => act({ kind: "request", id, note: note.value.trim() },
      "Sending your request…") }, cost ? `${num(cost)}` : "Free")))), note,
    el("p", { class: "quiet small" }, `The streamer says yes or no. A no gives your ${pointsUnit()} back.`)));
}

// Critter Memes (user 2026-12-23): every critter (their art is in this zip), the streamer's own pictures, and their
// webcam when they let viewers snap it, as a grid of small pictures; a mood picks the critter's pose and funny face
const CAMERA_ICON = "data:image/svg+xml;base64," + btoa('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' +
  '<rect x="6" y="18" width="52" height="36" rx="8" fill="#8fd46b" stroke="#0b100d" stroke-width="3"/>' +
  '<rect x="22" y="10" width="20" height="12" rx="4" fill="#8fd46b" stroke="#0b100d" stroke-width="3"/>' +
  '<circle cx="32" cy="36" r="11" fill="#151c19" stroke="#0b100d" stroke-width="3"/>' +
  '<circle cx="36" cy="32" r="3" fill="#fff"/></svg>');

function memePicks() {
  const memes = state.memes;
  if (!memes) return [];
  const out = memes.cam ? [["cam", "Snap the Streamer"]] : [];
  out.push(...(memes.templates || []));  // free pictures that ship with it (before the 151 critters, to be seen)
  if (memes.critters) for (const c of state.village) out.push([`c:${c.name.toLowerCase()}`, c.name]);
  return out.concat(memes.pics || []);
}

function memePicture(id) {
  if (id === "cam") return CAMERA_ICON;
  if (id.startsWith("my:")) return state.memePictures[id] || "throws/custom.png";
  if (id.startsWith("t:")) return `templates/${id.slice(2).replace(/[^a-z0-9_-]/gi, "")}.webp`;
  const critter = id.startsWith("c:") && state.village.find((c) => c.name.toLowerCase() === id.slice(2));
  return critter ? art(critter) : "throws/custom.png";
}

function drawMemes(view) {
  const memes = state.memes;
  const picks = memePicks();
  if (!picks.some(([id]) => id === state.meme)) state.meme = picks[0][0];
  const top = el("input", { type: "text", maxlength: "60", placeholder: "Top line", "aria-label": "Top line",
                            value: state.memeTop || "" });
  const bottom = el("input", { type: "text", maxlength: "60", placeholder: "Bottom line", "aria-label": "Bottom line",
                               value: state.memeBottom || "" });
  const moods = memes.moods || [];
  const moodName = (moods.find(([id]) => id === state.memeMood) || [, ""])[1];
  const preview = el("div", { class: state.meme.startsWith("t:") ? "meme photo" : "meme" }, el("img", { src: memePicture(state.meme), alt: "" }),
    el("b", { class: "top" }, state.memeTop || ""), el("b", { class: "bottom" }, state.memeBottom || ""),
    state.meme.startsWith("c:") && moodName ? el("i", { class: "mood" }, moodName) : "");
  if (!CALM && (picks.find(([id]) => id === state.meme) || [])[2]) {  // a film clip: moves here once picked, never in the grid
    const film = preview.querySelector("img");
    film.dataset.always = "1";
    if (document.hidden || panelHidden) film.classList.add("resting");
    else comeAlive(film, true);
  }
  const keep = () => {
    state.memeTop = top.value;
    state.memeBottom = bottom.value;
    preview.querySelector(".top").textContent = top.value;
    preview.querySelector(".bottom").textContent = bottom.value;
  };
  top.addEventListener("input", keep);
  bottom.addEventListener("input", keep);
  // a grid of small pictures, found by name; pictures load only as they scroll into view
  const find = el("input", { type: "search", placeholder: "Find a picture", "aria-label": "Find a picture",
                             value: state.memeFind || "" });
  const shown = () => picks.filter(([id, name]) => !state.memeFind || id === "cam"
    || name.toLowerCase().includes(state.memeFind.toLowerCase()));
  const grid = el("ul", { class: "pics", role: "listbox", "aria-label": "Picture" });
  const fill = () => {
    grid.replaceChildren(...shown().map(([id, name]) => el("li", {},
      el("button", { type: "button", class: id === state.meme ? "on" : "", title: name, "aria-label": name,
                     "aria-selected": id === state.meme ? "true" : "false",
                     onclick: () => { state.meme = id; draw(); } },
        el("img", { src: memePicture(id), alt: "", loading: "lazy" })))));
  };
  find.addEventListener("input", () => { state.memeFind = find.value; fill(); });
  fill();
  const parts = [preview, find, grid];
  if (state.meme.startsWith("c:") && moods.length) {
    parts.push(el("div", { class: "chips", role: "radiogroup", "aria-label": "Mood" }, moods.map(([id, name]) =>
      el("button", { type: "button", class: `pill${id === state.memeMood ? " on" : ""}`, "aria-pressed": id === state.memeMood ? "true" : "false",
                     onclick: () => { state.memeMood = id; draw(); } }, name))));
  }
  const cam = state.meme === "cam";
  const snapSku = `snap-${memes.snap_bits || 0}`;
  const snapBits = cam && memes.snap_bits ? bitsFor(snapSku) : 0;  // Snap the Streamer takes Bits on Twitch
  const savedSnaps = cam ? pouchOf("snap") : 0;  // a snap the streamer said no to (or that couldn't show) is kept
  let note = cam ? "A picture of the streamer's webcam is taken as you send it. The streamer sees it first."
    : memes.ask ? "It shows on stream once the streamer says yes." : "It shows on stream in turn.";
  if (snapBits || savedSnaps) note += " If it isn't shown, your snap is saved for next time.";
  const body = () => ({ kind: "meme", id: state.meme, mood: state.meme.startsWith("c:") ? state.memeMood : "",
                        top: top.value.trim(), bottom: bottom.value.trim(), credit: state.memeCredit });
  let send;
  if (savedSnaps) {
    send = el("button", { type: "button", class: "primary wide", onclick: () => act({ ...body(), saved: true },
      "Sending your meme…") }, `Send · Use a saved snap (${savedSnaps})`);
  } else if (snapBits) {
    send = el("button", { type: "button", class: "bits-button", onclick: () => buy(snapSku, body()) },
      `Send · ${num(snapBits)} Bits`);
  } else if (cam && memes.snap_bits) {  // the streamer set a Bits price, but Bits aren't on for this channel here
    send = el("button", { type: "button", class: "primary wide", disabled: true }, "Snap the Streamer needs Bits");
  } else {
    send = el("button", { type: "button", class: memes.cost ? "primary wide gold" : "primary wide",
                          onclick: () => act(body(), "Sending your meme…") },
      memes.cost ? `Send · ◆ ${num(memes.cost)}` : "Send");
  }
  const credit = el("input", { type: "checkbox", class: "switch", role: "switch", checked: state.memeCredit,
                              "aria-checked": state.memeCredit ? "true" : "false" });
  credit.addEventListener("change", () => {
    state.memeCredit = credit.checked;
    credit.setAttribute("aria-checked", credit.checked ? "true" : "false");
  });
  parts.push(top, bottom,
    el("label", { class: "check" }, credit, "Show My Name on the Meme"), send,
    el("p", { class: "quiet small" }, note + (memes.wait && !snapBits ? ` You can send one every ${memes.wait} s.` : "")));
  view.append(section("Make a Meme", el("div", { class: "meme-form" }, ...parts)));
}

// Quotes: the Chat Bot's latest
function drawQuotes(view) {
  const quotes = state.quotes || [];
  view.append(section(`Quotes · ${quotes.length}`, el("ul", { class: "quotes" }, quotes.map(([num, text, game, at]) => el("li", {},
    el("q", {}, text), el("small", { class: "quiet" }, [`#${num}`, game, at].filter(Boolean).join(" · ")))))));
}

// The window (user 2026-12-26: "reorganize the entire extension look", then "looks professional and not just a card
// with tabs, add life and make the tabs pop"): a header with where you are and your points, one pane, and four raised
// tabs along the bottom that always fit. A tab is one plain list of rows; a row opens its page, the round arrow goes
// back. No row of tabs slides out of reach. Colour and raised buttons only: nothing here animates or blurs.
// (user 2026-12-27, the redesign: "ok i think this is the best variation") three tabs: Me, a big Play button in the
// middle, Ranks. Play holds every game and thing to do that the streamer has on, so nothing hangs on one plugin.
const NAVS = [["me", "Me"], ["play", "Play"], ["rank", "Ranks"]];

const GLYPHS = {
  faces: '<circle cx="12" cy="12" r="8.500"/><path d="M9 10h.01M15 10h.01M8.800 14.500c1.800 1.800 4.600 1.800 6.400 0"/>',
  home: '<path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/>',
  play: '<rect x="3" y="7" width="18" height="11" rx="4"/><path d="M8 10.500v4M6 12.500h4M16 11.500h.01M18 13.500h.01"/>',
  shop: '<path d="M5 8h14l-1 12H6zM9 8a3 3 0 0 1 6 0"/>',
  me: '<circle cx="12" cy="8" r="3.600"/><path d="M5 20c.8-3.800 3.600-6 7-6s6.200 2.200 7 6"/>',
  rank: '<path d="M8 4h8v5a4 4 0 0 1-8 0zM8 6H5a3 3 0 0 0 3 4M16 6h3a3 3 0 0 1-3 4M12 13v4M8 20h8"/>',
  orb: '<path d="M9 6.500l9 5.500-9 5.500z"/>',
  shopping: '<path d="M4 9l2-5h12l2 5M4 9h16v11H4zM9 20v-6h6v6"/>',
  wheel: '<circle cx="12" cy="12" r="8"/><path d="M12 4v16M4 12h16M6.300 6.300l11.400 11.400M17.700 6.300L6.300 17.700"/>',
  bingo: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 9.300h16M4 14.700h16M9.300 4v16M14.700 4v16"/>',
  bloom: '<path d="M4 18l4-11 4 11M5.500 14h5M15 18v-6a2.500 2.500 0 0 1 5 0v6M15 15h5"/>',
  fight: '<path d="M5 5l9 9M14 5l-9 9M12 16l3 3M17 13l2 2M15 15l4 4"/>',
  draw: '<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"/>',
  quiz: '<path d="M9 9a3 3 0 1 1 4.500 2.600c-1 .600-1.500 1.200-1.500 2.400M12 18h.01"/><circle cx="12" cy="12" r="9"/>',
  catch: '<ellipse cx="12" cy="15.500" rx="4.200" ry="3.500"/><circle cx="6" cy="10.500" r="1.700"/><circle cx="9.500" cy="6.500" r="1.700"/><circle cx="14.500" cy="6.500" r="1.700"/><circle cx="18" cy="10.500" r="1.700"/>',
  throw: '<path d="M12 7c4 0 6 3 6 6s-2.500 7-6 7-6-4-6-7 2-6 6-6zM7 8c1-3 9-3 10 0M12 4v1"/>',
  bag: '<path d="M6 9h12l1 11H5zM9 9V7a3 3 0 0 1 6 0v2"/>',
  punish: '<path d="M13 3L5 13h6l-1 8 8-10h-6z"/>',
  requests: '<path d="M5 5h14v10H10l-4 4v-4H5z"/>',
  memes: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 16l4-4 3 3 4-5 5 6M9 9h.01"/>',
  walker: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
  dex: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11"/>',
  fish: '<path d="M3 12c3-5 9-6 13-3l4-3v12l-4-3c-4 3-10 2-13-3zM8 11h.01"/>',
  pond: '<path d="M3 12c3-5 9-6 13-3l4-3v12l-4-3c-4 3-10 2-13-3zM8 11h.01"/>',
  pouch: '<path d="M8 4h8l-2 4c4 2 5 6 5 8a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4c0-2 1-6 5-8z"/>',
  stream: '<circle cx="12" cy="12" r="2"/><path d="M7.800 7.800a6 6 0 0 0 0 8.400M16.200 7.800a6 6 0 0 1 0 8.400M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14"/>',
  commands: '<path d="M5 6l5 6-5 6M12 18h7"/>',
  boards: '<path d="M8 4h8v5a4 4 0 0 1-8 0zM8 6H5a3 3 0 0 0 3 4M16 6h3a3 3 0 0 1-3 4M12 13v4M8 20h8"/>',
  quotes: '<path d="M5 17c2-1 3-3 3-6H5V6h5v5c0 4-2 6-5 6zM14 17c2-1 3-3 3-6h-3V6h5v5c0 4-2 6-5 6z"/>',
  level: '<path d="M12 3l2.700 5.600 6.100.800-4.500 4.200 1.200 6.100L12 16.800 6.500 19.700l1.200-6.100L3.200 9.400l6.100-.800z"/>',
  leaf: '<path d="M5 19C5 9 11 4 20 4c0 9-5 15-15 15zM5 19l8-8"/>',
  next: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8 3v4M16 3v4"/>',
};
// each row's own tile colour (flat, the app's on-brand tiles)
const HUES = { faces: "#f39ad8", home: "#4fd88f", play: "#f0477f", shop: "#f2c14e", me: "#6fb7e8",
               fight: "#c48cf0", catch: "#6fb7e8", bloom: "#f2c14e", bingo: "#4fd88f", draw: "#d8a985", wheel: "#6fb7e8",
               quiz: "#c48cf0", throw: "#d8a985", bag: "#6fb7e8", punish: "#f0477f", requests: "#6fb7e8", memes: "#f2c14e",
               walker: "#4fd88f", dex: "#6fb7e8", fish: "#9fd2f5", pond: "#9fd2f5", pouch: "#f2c14e", stream: "#f0477f", commands: "#c9d3ce",
               boards: "#f2c14e", quotes: "#c48cf0", level: "#f2c14e", next: "#c9d3ce" };

function glyph(name, cls = "glyph") {
  const tile = el("span", { class: cls, style: `background:${HUES[name] || "#c9d3ce"}`, "aria-hidden": "true" });
  tile.innerHTML = `<svg viewBox="0 0 24 24">${GLYPHS[name] || GLYPHS.leaf}</svg>`;  // (our own fixed drawings)
  return tile;
}

// The rows of a tab: [page, title, line under it, live now]. Only what the streamer has on shows.
function rowsOf(nav) {
  const on = new Set(state.snapshot.on || []);
  const snap = state.snapshot;
  const rows = [];
  if (nav === "play") {
    // every game and thing to do in one place, live ones first (drawn as cards)
    const names = { fight: ["Your Critter Is Fighting", "Pick its moves", true],
                    catch: ["Critter Catch", snap.catch ? `${snap.catch.name} is out` : "No critter is out right now", !!snap.catch],
                    bloom: ["Word Bloom", "Guess the word on stream", false],
                    bingo: ["Critter Bingo", snap.bingo && !snap.bingo.over ? "A game is on: get your free card" : "Your card", !!(snap.bingo && !snap.bingo.over)],
                    draw: ["Doodle Patch", "Draw for the stream", false],
                    wheel: ["Lucky Leaf Wheel", "Tap a letter or solve it", true],
                    quiz: ["Canopy Quiz", "Answer along with the show", true] };
    for (const [id] of playParts()) {
      if (id === "catch" && !snap.catch) continue;  // between critters the Basket shop is under Me › Shop
      rows.push([id, ...names[id]]);
    }
    const faces = (snap.faces || {}).b || [], voices = (snap.voices || {}).b || [];
    if (faces.length || voices.length) {
      const on = [(snap.faces || {}).on && faceName(snap.faces.on[0]), (snap.voices || {}).on && voiceName(snap.voices.on[0])].filter(Boolean);
      rows.push(["faces", "Face & Voice", on.length ? `${on.join(" + ")} ${on.length > 1 ? "are" : "is"} on now`
        : faces.length && voices.length ? "Change the streamer's face or voice" : faces.length ? "Put a filter on the streamer's face"
          : "Change the streamer's voice", on.length > 0]);
    }
    const throws = (state.throws || []).length;
    for (const [id] of spendParts()) {
      if (id === "throw") rows.push(["throw", "Acorn Toss", `${throws} ${throws === 1 ? "thing" : "things"} to throw at the stream`, false]);
      if (id === "requests") rows.push(["requests", "Requests", "Ask for something on stream", false]);
      if (id === "memes") rows.push(["memes", "Critter Memes", "Put a meme on the stream", false]);
    }
    if (on.has("pond_cast") && snap.pond && ((snap.pond.bait || []).length || (snap.pond.boosts || []).length > 1)) {
      rows.push(["pond", "Pond Cast", "Bait, and things for the whole pond", false]);
    }
    if (on.has("punishments") && snap.punish) {
      const owed = ((snap.punish || {}).owed || []).length;
      rows.push(["punish", "Punish The Streamer", owed ? `${owed} owed right now` : "Exercises and screen effects", !!(snap.punish || {}).now]);
    }
    if (on.has("break_guard") && snap.stream) rows.push(["stream", "On Stream Now", "Breaks, raids and the stream's end", false]);
    if (state.commands.length) rows.push(["commands", "Chat Commands", state.commands.slice(0, 3).map(([name]) => `!${name}`).join(" · "), false]);
    if ((state.quotes || []).length) rows.push(["quotes", "Quotes", "The stream's quote book", false]);
  } else if (nav === "me") {
    if (shopNow()) rows.push(["bag", "Shop", "Baskets, healing, moves and cures", false]);
    const saved = state.linked ? bagRows().length : 0;
    if (state.linked && (saved || shopNow() || on.has("acorn_toss"))) rows.push(["pouch", "My Bag", saved ? `${saved} kinds saved for later` : "Nothing saved yet", false]);
    if (on.has("chat_walkers")) rows.push(["walker", Array.isArray(snap.starters) && snap.starters.length ? "Partner And Moves" : "Your Walker", "Pick who walks for you on stream", false]);
    if (on.has("critter_catch")) {
      const caught = state.journal ? state.village.filter((c) => has(state.journal.v, c.num)).length : 0;
      rows.push(["dex", "Critter Dex", state.linked && state.journal ? `${caught} of ${state.village.length} caught` : "Every critter you caught", false]);
    }
    if (on.has("pond_cast")) rows.push(["fish", "Fishing Book", "Every fish you landed", false]);
  } else if (nav === "rank") {
    if (BOARDS.some(([id]) => on.has(id))) rows.push(["boards", "Ranks", "Top viewers", false]);
  }
  return rows;
}

function navOf(page) {
  return (NAVS.find(([nav]) => rowsOf(nav).some(([id]) => id === page)) || [""])[0];
}

function rowButton([id, title, line, live], right) {
  return el("li", {}, el("button", { type: "button", class: live ? "row live" : "row", onclick: () => openTab(id) },
    glyph(id), el("span", { class: "row-words" }, el("b", { class: live ? "with-pill" : "" }, el("span", {}, title), live ? el("i", { class: "live-pill" }, "Live") : ""),
      line ? el("small", {}, line) : ""),
    right || el("span", { class: "chevron", "aria-hidden": "true" }, "›")));
}

function rowList(title, rows, hue = "") {
  if (!rows.length) return "";
  return el("div", { class: "rows" }, title ? el("h2", { class: hue ? `rows-title ${hue}` : "rows-title" }, title) : "",
    el("ul", {}, rows.map((row) => rowButton(row))));
}

// A Play card: a picture (the critter that's out, the first throwable) or the row's own icon tile
function featCard([id, title, line, live]) {
  const snap = state.snapshot;
  let pic = glyph(id, "glyph feat-glyph");
  if (id === "catch" && snap.catch) {
    const critter = state.village.find((v) => v.name === snap.catch.name);
    if (critter) pic = portrait(critter, false, { alt: "", class: "feat-art" }, true);
  } else if (id === "throw") {
    const first = (state.throws || [])[0];
    if (first) pic = el("img", { src: itemPicture(first[0]), alt: "", class: "feat-art" });
  }
  return el("button", { type: "button", class: live ? "feat live" : "feat", onclick: () => openTab(id) },
    live ? el("i", { class: "live-pill" }, "Live") : "", pic, el("b", {}, title), line ? el("small", {}, line) : "");
}

// Me: the viewer's points, rank and level on one line
function myNumbers() {
  if (!state.linked) return "";
  const cells = [];
  const short = num;
  if (state.points) cells.push([short(Number(state.points.points || 0)), pointsUnit(), "points"]);
  if (state.points && state.points.rank) cells.push([`#${state.points.rank}`, "Rank", ""]);
  if (state.level) cells.push([`Lv ${state.level.level}`, "Level", ""]);
  if (!cells.length) return "";
  return el("div", { class: "mine" }, cells.map(([big, small, kind]) => el("div", {},
    el("b", { class: kind ? `mine-${kind}` : "" }, big), el("small", {}, small[0].toUpperCase() + small.slice(1)))));
}

function drawNavList(view) {
  const nav = state.nav;
  const rows = rowsOf(nav);
  if (nav === "play") {
    awayLine(view);
    if (!state.linked && rows.length) view.append(shareButton("Share your Twitch ID to play along."));
    if (!rows.length) {
      // (nothing is on) when the stream is next, and the chat commands
      if (state.schedule && state.schedule.next) view.append(nextStreamCard());
      else view.append(el("p", { class: "quiet" }, "Nothing to play yet. Games show here when the streamer turns them on."));
      if (state.commands.length) drawCommands(view);
      return;
    }
    if (state.linked) view.append(subLine());
    view.append(el("p", { class: "say" }, "What do you want to do?"),
      el("div", { class: "feats" }, [...rows.filter((row) => row[3]), ...rows.filter((row) => !row[3])].map(featCard)));
    if (state.schedule && state.schedule.next && !(state.snapshot.on || []).length) view.append(nextStreamCard());
  } else if (nav === "me") {
    if (!state.linked) {
      view.append(shareButton("Share your Twitch ID to see your points, your critters and what you've saved."));
      view.append(rowList("", rows));
      return;
    }
    view.append(myNumbers());
    const starters = state.snapshot.starters;
    if ((state.snapshot.on || []).includes("chat_walkers")) {
      if (Array.isArray(starters) && starters.length) {
        if (state.partner) view.append(partnerHero());
      } else if (state.walker) view.append(walkerHero());
    }
    view.append(rowList("", rows.filter(([id]) => id !== "walker" || !(state.partner || state.walker))));
    if (!rows.length) view.append(el("p", { class: "quiet" }, "Your critters and saved things show here once the streamer turns them on."));
  } else {
    drawBoards(view);
    if (!rows.length) view.append(el("p", { class: "quiet" }, "No boards yet. They show here when the streamer turns one on."));
  }
}

function drawPage(view) {
  const page = state.page;
  if (["fight", "catch", "bloom", "bingo", "draw", "wheel", "quiz", "faces"].includes(page)) {
    awayLine(view);
    if (!state.linked) view.append(shareButton("Share your Twitch ID to play along."));
    state.play = page;
    ({ fight: drawFight, catch: drawCatch, bloom: drawBloom, bingo: drawBingo, draw: drawDoodle, wheel: drawWheel, quiz: drawQuiz,
       faces: drawFaces })[page](view);
  } else if (["throw", "requests", "memes", "bag", "pond"].includes(page)) {
    awayLine(view);
    if (!state.linked) view.append(shareButton(`Share your Twitch ID to spend your ${pointsUnit()}.`));
    state.spend = page;
    if (page === "bag") drawShopPage(view);
    else ({ throw: drawThrow, requests: drawRequests, memes: drawMemes, pond: drawPond })[page](view);
  } else ({ quotes: drawQuotes, dex: drawDex, fish: drawFish, walker: drawWalker, punish: drawPunish, stream: drawStream,
            commands: drawCommands, boards: drawBoards, pouch: drawBag })[page](view);
}

function pageTitle() {
  if (state.page === "throw" && state.throwOpen) return nameOf(state.throwOpen);
  if (state.page === "bag" && state.shopOpen) return (itemRow(state.shopOpen) || {}).name || "Shop";
  if (state.page === "faces" && state.faceOpen) return faceName(state.faceOpen);
  if (state.page === "faces" && state.voiceOpen) return voiceName(state.voiceOpen);
  if (state.page === "pouch" && state.bagOpen) return (bagRows().find(([id]) => id === state.bagOpen) || [])[2] || "My Bag";
  if (!state.page) return state.nav === "play" ? "SprigCast" : new Map(NAVS).get(state.nav);
  for (const [nav] of NAVS) {
    const row = rowsOf(nav).find(([id]) => id === state.page);
    if (row) return row[1];
  }
  return "SprigCast";
}

// The bar at the bottom: Me, the round Play button, Ranks
function navButton(id, label, dot) {
  const picked = id === state.nav;
  if (id === "play") {
    return el("button", { type: "button", role: "tab", class: "orb-tab", "aria-selected": picked ? "true" : "false", onclick: () => openTab("play") },
      el("span", { class: "orb", "aria-hidden": "true", html: `<svg viewBox="0 0 24 24">${GLYPHS.orb}</svg>` }),
      dot ? el("i", { class: "dot", "aria-hidden": "true" }) : "", el("span", { class: "orb-label" }, label));
  }
  return el("button", { type: "button", role: "tab", "aria-selected": picked ? "true" : "false", onclick: () => openTab(id) },
    el("span", { class: "nav-line", "aria-hidden": "true", html: `<svg viewBox="0 0 24 24">${GLYPHS[id]}</svg>` }), el("span", {}, label));
}

function draw() {
  if (state.page && !navOf(state.page)) state.page = "";  // (the streamer turned it off, or the game ended)
  if (state.page) state.nav = navOf(state.page);
  // (only one thing to do) Play opens straight on it
  const play = rowsOf("play");
  if (state.nav === "play" && !state.page && play.length === 1) state.page = play[0][0];
  state.tab = state.page || state.nav;
  let top = $("top");
  if (!top) {
    top = el("header", { id: "top" });
    $("app").insertBefore(top, $("view"));
  }
  const points = state.linked && state.points ? Number(state.points.points || 0) : null;
  const backTo = state.page && !(state.nav === "play" && play.length === 1 && state.page === play[0][0] && !state.throwOpen);
  top.replaceChildren(
    backTo ? el("button", { type: "button", class: "back", "aria-label": "Back", html: '<svg viewBox="0 0 24 24"><path d="M14.500 5.500L8 12l6.500 6.500"/></svg>', onclick: () => {
      if (state.page === "throw" && state.throwOpen) { state.throwOpen = ""; $("view").scrollTop = 0; return draw(); }
      if (state.page === "bag" && state.shopOpen) { state.shopOpen = ""; $("view").scrollTop = 0; return draw(); }
      if (state.page === "faces" && state.faceOpen) { state.faceOpen = ""; $("view").scrollTop = 0; return draw(); }
      if (state.page === "faces" && state.voiceOpen) { state.voiceOpen = ""; $("view").scrollTop = 0; return draw(); }
      if (state.page === "pouch" && state.bagOpen) { state.bagOpen = ""; $("view").scrollTop = 0; return draw(); }
      openTab(state.nav);
    } })
      : glyph("leaf", "logo"),
    el("h1", {}, pageTitle()),
    points === null ? "" : el("span", { class: "points-pill", title: pointsUnit() }, num(points)));
  const dot = play.some((row) => row[3]) && state.nav !== "play";
  const tabs = $("tabs");
  tabs.classList.add("three");
  tabs.replaceChildren(...NAVS.map(([id, label]) => navButton(id, label, id === "play" && dot)));
  const view = $("view");
  view.replaceChildren();
  if (state.note) view.append(el("p", { class: "note" }, state.note));
  if (state.page) drawPage(view);
  else drawNavList(view);
  fitTabs();
}

// A row of tabs wider than the window slides: fade the edge that has more, and keep the picked one in view
function fitTabs() {
  const view = $("view");
  const down = () => {
    view.classList.toggle("more-down", !view.querySelector(".bingo-go")
      && view.scrollTop + view.clientHeight < view.scrollHeight - 2);  // not over Bingo's own bottom bar
    view.classList.toggle("more-up", view.scrollTop > 2);  // (Petal) rows fade under the header too, never a hard cut
  };
  if (!view.dataset.watched) {
    view.dataset.watched = "1";
    view.addEventListener("scroll", down, { passive: true });
  }
  down();
  for (const row of document.querySelectorAll("#tabs, .subtabs")) {
    const picked = row.querySelector('[aria-selected="true"]');
    if (picked && !row.dataset.fitted) {
      row.dataset.fitted = "1";
      const left = picked.offsetLeft - row.offsetLeft, right = left + picked.offsetWidth;
      if (left < row.scrollLeft || right > row.scrollLeft + row.clientWidth) {
        // slide to a whole pill, never to the middle of a name: the first one that, sat at the left edge, still
        // leaves the pick in full view
        const first = [...row.children].find((b) => right - (b.offsetLeft - row.offsetLeft) <= row.clientWidth - 22) || picked;
        row.scrollLeft = first.offsetLeft - row.offsetLeft - 14;
      }
    }
    const mark = () => {
      row.classList.toggle("more-left", row.scrollLeft > 2);
      row.classList.toggle("more-right", row.scrollLeft + row.clientWidth < row.scrollWidth - 2);
    };
    if (!row.dataset.watched) {
      row.dataset.watched = "1";
      row.addEventListener("scroll", mark, { passive: true });
      // a mouse wheel slides the row too
      row.addEventListener("wheel", (event) => {
        if (row.scrollWidth > row.clientWidth && Math.abs(event.deltaY) > Math.abs(event.deltaX)) {
          row.scrollLeft += event.deltaY;
          event.preventDefault();
        }
      }, { passive: false });
    }
    mark();
  }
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
    wakes(open);
    open.addEventListener("click", () => {
      const app = $("app");
      app.hidden = !app.hidden;
      open.setAttribute("aria-expanded", String(!app.hidden));
    });
  }
  // Twitch's own theme: the page follows it (flat look, Dark and Light)
  if (window.Twitch.ext.onContext) {
    window.Twitch.ext.onContext((context) => document.body.classList.toggle("light", context.theme === "light"));
  }
  if (window.Twitch.ext.onVisibilityChanged) {  // Twitch hides the panel or overlay: same as a background tab
    window.Twitch.ext.onVisibilityChanged((visible) => {
      panelHidden = !visible;
      restAll(document.hidden || panelHidden);
    });
  }
  window.Twitch.ext.onAuthorized((auth) => {
    const first = !state.token;
    state.token = auth.token;
    state.linked = Boolean(window.Twitch.ext.viewer.isLinked);
    if (first) {
      load();
      startBits();
    }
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
      watchFight();
      draw();
    } catch {
      /* not one of ours */
    }
  });
}

start();
