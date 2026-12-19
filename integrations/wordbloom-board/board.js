// Word Bloom's global board: the checks, kept apart from the Worker so they test without Cloudflare.
//
// SprigCast sends each finished round: its letters and, per viewer, the words they found. Nothing a viewer or
// a SprigCast says about a score is believed: every word must be spelled from the round's letters and be in
// the game's own word list, and the score is worked out again here with the game's rule (a Leaf per letter,
// the bloom word, all the letters, double: src/sprigcast/word_bloom.py Level.leaves_of).

export const MIN_PLAYERS = 3; // a round with fewer viewers doesn't count (one person playing alone can't farm it)
export const ROUND_GAP_MS = 20_000; // one round per channel every 20 seconds
export const MIN_LETTERS = 5; // a bloom has 5 to 8 letters (word_bloom.letters_for)
export const MAX_LETTERS = 8;
export const MAX_PLAYERS = 200; // viewers in one round as sent (most found nothing)
export const MAX_WORDS = 16; // a level has at most 16 rows (word_bloom.MOST_SLOTS)
export const MAX_SHARES = 3; // the same word this close together is shared (TIE_S); more than 3 finders is made up
export const MAX_SCORERS = 24; // viewers who found something: at most 16 rows, plus a few shared finds
export const MAX_NAME = 40;
export const PLACES = new Set(["twitch", "youtube", "kick"]);
const KEY = /^(twitch|youtube|kick):[A-Za-z0-9_-]{1,64}$/;
const CHANNEL = /^(twitch|youtube|kick):[A-Za-z0-9_.-]{1,64}$/;

/** The word list file (gunzipped text): one word a line, familiar words, a "#" line, then the rest. */
export function wordSet(text) {
  const all = new Set();
  for (const line of text.split("\n")) if (line && line !== "#") all.add(line);
  return all;
}

export function lettersFor(level) {
  return level <= 5 ? 5 : level <= 15 ? 6 : level <= 40 ? 7 : 8;
}

function counts(word) {
  const c = {};
  for (const ch of word) c[ch] = (c[ch] || 0) + 1;
  return c;
}

export function spells(word, have) {
  const need = counts(word);
  return Object.keys(need).every((ch) => (have[ch] || 0) >= need[ch]);
}

export function leavesOf(word, letters) {
  return word.length * (word.length === letters.length ? 2 : 1);
}

export function cleanName(value) {
  return String(value ?? "")
    .replace(/[\u0000-\u001f\u007f<>]/g, "")
    .trim()
    .slice(0, MAX_NAME);
}

/**
 * A round as SprigCast sends it → { channel, players: [{key, name, place, score}] }, or { error } when the
 * round can't count. Viewers whose words don't check out are dropped (score 0), not the whole round.
 */
export function checkRound(body, words) {
  if (!body || typeof body !== "object") return { error: "not a round" };
  const channel = String(body.channel ?? "");
  if (!CHANNEL.test(channel)) return { error: "channel must look like twitch:<login>" };
  const letters = String(body.letters ?? "").toLowerCase();
  if (!/^[a-z]+$/.test(letters) || letters.length < MIN_LETTERS || letters.length > MAX_LETTERS) {
    return { error: "letters must be 5 to 8 letters a-z" };
  }
  const level = Number(body.level);
  if (!Number.isSafeInteger(level) || level < 1 || level > 100_000) return { error: "level must be a whole number from 1" };
  if (lettersFor(level) !== letters.length) return { error: "that level doesn't have that many letters" };
  if (!Array.isArray(body.players) || body.players.length > MAX_PLAYERS) return { error: "players must be a list" };
  const have = counts(letters);
  const seen = new Set();
  const players = [];
  for (const player of body.players) {
    if (!player || typeof player !== "object") continue;
    const key = String(player.key ?? "");
    if (!KEY.test(key) || seen.has(key)) continue;
    seen.add(key);
    const found = Array.isArray(player.words) ? player.words.slice(0, MAX_WORDS) : [];
    const mine = new Set();
    let score = 0;
    for (const raw of found) {
      const word = String(raw ?? "").toLowerCase();
      if (mine.has(word) || word.length < 3 || word.length > letters.length) continue;
      if (!spells(word, have) || !words.has(word)) continue;
      mine.add(word);
      score += leavesOf(word, letters);
    }
    const name = cleanName(player.name) || key.split(":")[1];
    players.push({ key, name, place: key.split(":")[0], score, found: [...mine] });
  }
  // Only viewers who found something are playing.
  const playing = players.filter((p) => p.score > 0);
  // A real round has at most 16 words, each found by one viewer (or a few at the same moment). A round with
  // more is made up: refused, so it can't fill the board (or use up the free plan's daily writes).
  const finders = {};
  for (const p of playing) for (const word of p.found) finders[word] = (finders[word] || 0) + 1;
  if (Object.keys(finders).length > MAX_WORDS || Object.values(finders).some((n) => n > MAX_SHARES) || playing.length > MAX_SCORERS) {
    return { error: "more finds than a round can have" };
  }
  if (playing.length < MIN_PLAYERS) return { error: `a round needs at least ${MIN_PLAYERS} players to count`, soft: true };
  return { channel, players: playing.map(({ found, ...p }) => p) };
}
