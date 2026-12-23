import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { test } from "node:test";
import { checkRound, dailyOk, dailyRoot, dailyRoots, dayAskable, dayOf, leavesOf, lettersFor, readList, wordSet } from "../board.js";

const words = new Set(["plant", "pant", "ant", "tan", "lap", "pal", "nap"]);
const player = (id, found, name = `viewer${id}`) => ({ key: `twitch:${id}`, name, words: found });
const round = (players, more = {}) => ({ channel: "twitch:suraruisuh", level: 1, letters: "tnalp", players, ...more });

test("scores are worked out again: a leaf a letter, the bloom word double", () => {
  assert.equal(leavesOf("ant", "plant"), 3);
  assert.equal(leavesOf("plant", "tnalp"), 10);
  const result = checkRound(round([player(1, ["plant", "ant"]), player(2, ["tan"]), player(3, ["pal", "nap"])]), words);
  assert.deepEqual(result.players.map((p) => [p.key, p.score]), [["twitch:1", 13], ["twitch:2", 3], ["twitch:3", 6]]);
});

test("a sent score is ignored", () => {
  const result = checkRound(round([{ ...player(1, ["ant"]), score: 9999 }, player(2, ["tan"]), player(3, ["lap"])]), words);
  assert.equal(result.players[0].score, 3);
});

test("words not in the list, not spelled from the letters, or repeated earn nothing", () => {
  const result = checkRound(round([player(1, ["ant", "ant", "ANT", "plants", "zzz", "tnalp"]), player(2, ["tan"]), player(3, ["lap"])]), words);
  assert.equal(result.players[0].score, 3);
});

test("fewer than 3 players who found something: the round doesn't count", () => {
  const result = checkRound(round([player(1, ["ant"]), player(2, ["tan"]), player(3, ["nope"])]), words);
  assert.ok(result.error);
  assert.equal(result.soft, true);
});

test("the same viewer twice counts once", () => {
  const result = checkRound(round([player(1, ["ant"]), player(1, ["plant"]), player(2, ["tan"]), player(3, ["lap"])]), words);
  assert.equal(result.players.length, 3);
  assert.equal(result.players[0].score, 3);
});

test("bad rounds are refused", () => {
  assert.ok(checkRound(round([], { channel: "nope" }), words).error);
  assert.ok(checkRound(round([], { letters: "ab1" }), words).error);
  assert.ok(checkRound(round([], { level: 30 }), words).error, "level 30 has 7 letters, not 5");
  assert.ok(checkRound(null, words).error);
});

test("levels have 5 to 8 letters, as in the game", () => {
  assert.deepEqual([1, 5, 6, 15, 16, 40, 41, 900].map(lettersFor), [5, 5, 6, 6, 7, 7, 8, 8]);
});

test("names are cleaned and kept short; YouTube and Kick viewers count too", () => {
  const result = checkRound(round([player(1, ["ant"], "<b>Bob</b>\u0007"), { key: "youtube:UCabc", name: "x".repeat(99), words: ["tan"] }, { key: "kick:42", words: ["lap"] }]), words);
  assert.equal(result.players[0].name, "bBob/b");
  assert.equal(result.players[1].name.length, 40);
  assert.equal(result.players[1].place, "youtube");
  assert.equal(result.players[2].name, "42");
});

const listFile = new URL("../../../src/sprigcast/store/assets/word_bloom/words.txt.gz", import.meta.url);
test("the game's own word list loads", { skip: !existsSync(listFile) && "word list not in this checkout yet" }, () => {
  const all = wordSet(gunzipSync(readFileSync(listFile)).toString("ascii"));
  assert.ok(all.size > 20_000);
  assert.ok(all.has("abandon") && !all.has("#"));
});

test("made-up rounds with more finds than a level can have are refused", () => {
  const many = new Set(["ant", "tan", "nap", "pan", "pat", "tap", "apt", "lap", "pal", "alp", "pant", "plan", "plat", "talp", "nalp", "plant", "lant"]);
  // 17 different words: a level has at most 16 rows
  const tooManyWords = checkRound(round([player(1, [...many].slice(0, 9)), player(2, [...many].slice(9)), player(3, ["ant"])]), many);
  assert.equal(tooManyWords.soft, undefined);
  assert.ok(tooManyWords.error);
  // the same word from 4 viewers: only a few can tie
  const tooManyShares = checkRound(round([1, 2, 3, 4].map((id) => player(id, ["ant"]))), words);
  assert.ok(tooManyShares.error);
  // 3 viewers sharing one word is fine
  assert.equal(checkRound(round([1, 2, 3].map((id) => player(id, ["ant"]))), words).players.length, 3);
});

test("the Daily Bloom's word is the one SprigCast picks for that day (word_bloom.daily_root)", async () => {
  const text = gunzipSync(readFileSync(new URL("../../../src/sprigcast/store/assets/word_bloom/words.txt.gz", import.meta.url))).toString("ascii");
  const roots = dailyRoots(text);
  assert.equal(roots.length, 1391); // len(word_bloom.roots_of(7)), so both sides pick from the same list
  // worked out by SprigCast: python -c "from sprigcast import word_bloom as wb; print(wb.daily_root('2026-12-23'))"
  assert.equal(await dailyRoot("2026-12-23", roots), "renames");
  assert.equal(await dailyRoot("2026-12-24", roots), "network");
  assert.equal(await dailyRoot("2027-01-01", roots), "winners");
  const now = Date.parse("2026-12-24T00:10:00Z");
  assert.equal(dayOf(now), "2026-12-24");
  assert.ok(await dailyOk("2026-12-24", "trwkeno", roots, now)); // any order
  assert.ok(await dailyOk("2026-12-23", "semnera", roots, now)); // a round that ran past midnight
  assert.ok(!(await dailyOk("2026-12-22", "", roots, now)));
  assert.ok(!(await dailyOk("2026-12-24", "tnalpse", roots, now)));
});

test("a Daily Bloom round has 7 letters whatever level the game is on", () => {
  const words = new Set(["net", "ten", "tone", "work", "wonk", "knower"]);
  const players = [player(1, ["net", "work"]), player(2, ["tone"]), player(3, ["knower"])];
  const body = { channel: "twitch:suraruisuh", level: 3, letters: "trwkeno", players };
  assert.ok(checkRound(body, words).error); // level 3 has 5 letters
  assert.equal(checkRound(body, words, { daily: true }).players.length, 3);
});

test("one pass over the list gives every word and the Daily Bloom's roots; a day board is today or 30 days back", () => {
  const text = gunzipSync(readFileSync(new URL("../../../src/sprigcast/store/assets/word_bloom/words.txt.gz", import.meta.url))).toString("ascii");
  const { all, roots } = readList(text);
  assert.equal(all.size, wordSet(text).size);
  assert.deepEqual(roots, dailyRoots(text));
  const now = Date.parse("2026-12-24T12:00:00Z");
  assert.ok(dayAskable("2026-12-24", now) && dayAskable("2026-11-24", now));
  assert.ok(!dayAskable("2026-11-23", now) && !dayAskable("2026-12-25", now) && !dayAskable("2026-13-45", now));
});
