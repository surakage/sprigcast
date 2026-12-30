"use strict";
// The broadcaster's setup page: a pairing code for SprigCast, whether SprigCast is connected, and once it is, a switch
// for each thing viewers can see. The page looks by itself: when it opens, every few seconds while a code waits to be typed in, and when it's looked at again.
const EBS = "https://extension.slothbloom.com";
const LOOK_MS = 3000;
const LOOK_AGAIN_MS = 10000;  // once connected, while the page is looked at: what's on in SprigCast may change
const CODE_MS = 10 * 60 * 1000;  // how long the helper keeps a code

const $ = (id) => document.getElementById(id);
// What can be hidden from viewers: the helper's name for it, and what it's called here
// In the order of the panel's four tabs (the boards are under Home), each with the group it sits in
const PARTS = [
  ["break_guard", "Breaks & Raids", "Home › On Stream Now: next break, ending and raid", "Home"],
  ["commands", "Chat Commands", "Home › Chat Commands: your Chat Bot's commands", "Home"],
  ["next_stream", "Next Stream", "When you're on next, in each viewer's own time (offline too)", "Home"],
  ["quotes", "Quotes", "Home › Quotes: your Chat Bot's latest quotes", "Home"],
  ["catch_button", "Catch Button", "Play › Critter Catch: viewers throw a Basket at the critter out", "Play"],
  ["critter_bingo", "Critter Bingo", "Play › Critter Bingo: free bingo cards, the first full line wins", "Play"],
  ["doodle_patch", "Doodle Patch", "Play › Doodle Patch: viewers draw a picture, you say yes first", "Play"],
  ["wheel_puzzle", "Lucky Leaf Wheel", "Play › Lucky Leaf Wheel: viewers tap a letter and send the answer, free", "Play"],
  ["canopy_quiz", "Canopy Quiz", "Play › Canopy Quiz: the quiz board, scores, private Final Bloom answers, and its board", "Play"],
  ["critter_faces", "Critter Faces", "Play › Face & Voice: viewers put a filter on your webcam, one at a time", "Play"],
  ["voices", "Viewer Voices", "Play › Face & Voice: viewers put a voice on your mic, one after another", "Play"],
  ["acorn_toss", "Acorn Toss", "Shop › Acorn Toss: viewers throw acorns and more at the video", "Shop"],
  ["punishments", "Punishments", "Shop › Punish The Streamer: what to redeem and what's owed", "Shop"],
  ["requests", "Requests", "Shop › Requests: viewers spend points on your list, you say yes or no", "Shop"],
  ["critter_memes", "Critter Memes", "Shop › Critter Memes: viewers caption critters, you say yes first", "Shop"],
  ["chat_walkers", "Chat Walkers", "Critters › Partner And Moves: viewers pick who walks for them", "Critters"],
  ["critter_catch", "Critter Catch", "Critters › Critter Dex, and the Critter Keepers board", "Critters"],
  ["fan_crown", "Fan Crown", "Leaderboard", "Boards"],
  ["roll_call", "Roll Call", "Leaderboard", "Boards"],
  ["first_five", "First Five", "Leaderboard", "Boards"],
  ["word_bloom", "Word Bloom", "Leaderboard", "Boards"],
  ["picture_peek", "Picture Peek", "Leaderboard", "Boards"],
  ["letter_race", "Letter Race", "Leaderboard", "Boards"],
  ["pond_cast", "Pond Cast", "Leaderboard", "Boards"],
  ["tier_vote", "Tier Vote", "Leaderboard", "Boards"],
  ["chat_points", "Chat Points", "Leaderboard, and each viewer's own points", "Boards"],
  ["levels", "Levels", "Leaderboard, titles, and each viewer's own XP", "Boards"],
];

let token = "";
let status = null;  // the helper's last answer: {paired, pairedAt, seen, hide, setup}
let code = "";
let codeUntil = 0;
let before = 0;     // pairedAt when the code was asked for: a newer one means this code was used
let line = "Checking the connection…";
let asking = false;
let timer = 0;

async function ask(path, options = {}) {
  const response = await fetch(`${EBS}${path}`, {
    ...options, headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
  });
  const body = await response.json().catch(() => ({}));
  return { ok: response.ok, missing: response.status === 404, body };
}

function moment(ms) {
  const at = new Date(ms);
  const time = at.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const today = at.toDateString() === new Date().toDateString();
  return today ? `today at ${time}` : `${at.toLocaleDateString([], { month: "short", day: "numeric" })} at ${time}`;
}

function draw() {
  const paired = Boolean(status && status.paired);
  $("connected").hidden = !paired || Boolean(code);
  $("heard").textContent = paired && status.seen ? `Last heard from SprigCast ${moment(status.seen)}.` : "";
  // (a helper without settings sends no list: no switches then)
  $("settings").hidden = !paired || Boolean(code) || !Array.isArray(status.hide);
  if (!$("settings").hidden) {
    for (const row of $("parts").querySelectorAll("li:not(.group)")) drawRow(row, row.querySelector("input"));
  }
  $("how").textContent = paired && !code
    ? "Moved to another computer? Get a new code and type it into SprigCast there: Tools → Twitch Extension. It takes over from this connection."
    : "Get a code here, then type it into SprigCast: Tools → Twitch Extension. The code works for ten minutes.";
  $("pair").textContent = code || paired ? "Get a New Code" : "Get a Code";
  $("pair").className = paired && !code ? "pill" : "primary";
  $("pair").disabled = !token || asking;
  $("code").textContent = code;
  $("code").hidden = !code;
  $("line").textContent = line;
  $("line").hidden = !line;
}

// A switch for something that's off in SprigCast can't be used: it says the step that turns it on instead
function drawRow(row, box) {
  const [on, say] = (status.setup || {})[box.name] || [true, ""];
  box.checked = on && !status.hide.includes(box.name);
  box.disabled = !on;
  row.className = on ? "" : "off";
  const note = row.querySelector(".say");
  note.textContent = say;
  note.hidden = !say;
}

async function look() {
  clearTimeout(timer);
  if (code && Date.now() >= codeUntil) {
    code = "";
    line = "That code ran out. Get a new one.";
  }
  const waiting = code;
  try {
    const answer = await ask("/v1/pair/status");
    if (waiting !== code) return;  // a new code was asked for meanwhile: that one looks by itself
    if (answer.ok) {
      status = unsaved ? { ...answer.body, hide: status.hide } : answer.body;
      if (code && status.paired && status.pairedAt > before) code = "";
      if (code) line = "Waiting for SprigCast. This page says Connected as soon as the code is typed in.";
      else if (status.paired || !line.startsWith("That code")) line = "";
    } else if (answer.missing) {  // an older helper can't say: SprigCast's own window does
      line = code ? "SprigCast says Connected when the code worked." : "";
    } else if (!code) {
      line = "Couldn't check the connection. Reload this page to try again.";
    }
  } catch {
    if (waiting !== code) return;
    line = code ? "Couldn't reach SprigCast's helper. Trying again…"
      : "Couldn't reach SprigCast's helper. Try again in a minute.";
  }
  draw();
  if (code) timer = setTimeout(look, LOOK_MS);
  else if (status && status.paired && !document.hidden) timer = setTimeout(look, LOOK_AGAIN_MS);
}

async function getCode() {
  clearTimeout(timer);
  asking = true;
  line = "Getting a code…";
  draw();
  try {
    const now = await ask("/v1/pair/status");  // what was connected before this code
    if (now.ok) status = now.body;
    before = status ? status.pairedAt : 0;
    const answer = await ask("/v1/pair/start", { method: "POST" });
    code = answer.ok ? answer.body.code : "";
    codeUntil = Date.now() + CODE_MS;
    line = answer.ok ? "" : answer.body.error || "Couldn't get a code. Try again.";
  } catch {
    code = "";
    line = "Couldn't reach SprigCast's helper. Try again in a minute.";
  }
  asking = false;
  draw();
  if (code) look();
}

// One switch at a time goes to the helper, always the whole list; one that didn't save goes back to how it was
let saving = Promise.resolve();
let unsaved = 0;

function change(part, on) {
  const before_ = status.hide;
  status.hide = on ? before_.filter((p) => p !== part) : [...before_, part];
  const hide = status.hide;
  unsaved += 1;
  $("saved").textContent = "Saving…";
  saving = saving.then(async () => {
    let ok = false;
    try {
      ok = (await ask("/v1/settings", { method: "POST", body: JSON.stringify({ hide }) })).ok;
    } catch { /* said below */ }
    unsaved -= 1;
    if (!ok) {
      status.hide = on ? [...status.hide, part] : status.hide.filter((p) => p !== part);
      $("saved").textContent = "Couldn't save that. Try again in a minute.";
      draw();
    } else if (!unsaved) $("saved").textContent = "Saved.";
  });
}

function makeSwitches() {
  let last = "";
  for (const [part, name, what, group] of PARTS) {
    if (group !== last) {
      const title = document.createElement("li");
      title.className = "group";
      title.textContent = group;
      $("parts").append(title);
      last = group;
    }
    const row = document.createElement("li");
    const label = document.createElement("label");
    const words = document.createElement("span");
    const small = document.createElement("small");
    const box = document.createElement("input");
    words.className = "two";
    small.className = "quiet";
    small.textContent = what;
    const say = document.createElement("small");
    say.className = "say";
    say.hidden = true;
    words.append(name, small, say);
    box.type = "checkbox";
    box.name = part;
    box.className = "switch";
    box.setAttribute("role", "switch");
    box.addEventListener("change", () => change(part, box.checked));
    label.append(words, box);
    row.append(label);
    $("parts").append(row);
  }
}

makeSwitches();
$("pair").addEventListener("click", getCode);
document.addEventListener("visibilitychange", () => {
  clearTimeout(timer);
  if ((code || !document.hidden) && token && !asking) look();
});
// Twitch's own theme: the page follows it (flat look, Dark and Light)
if (window.Twitch.ext.onContext) {
  window.Twitch.ext.onContext((context) => document.body.classList.toggle("light", context.theme === "light"));
}
window.Twitch.ext.onAuthorized((auth) => {
  const first = !token;
  token = auth.token;
  if (first) look();
});
draw();
