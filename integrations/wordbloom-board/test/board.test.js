import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { test } from "node:test";
import { checkRound, leavesOf, lettersFor, wordSet } from "../board.js";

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
