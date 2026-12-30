import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { test } from "node:test";

import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { AUTO_PORTS, EVENTS, SprigCast, TOGGLES, addSeconds, authAnswer, clockText, countdownText, infoFile, placeState, placeTitle, timerText } from "../src/sprigcast.js";
import { actionLabel, fieldsHint, fieldsTemplate, filterOwner, goalAmount, goalNumber } from "../src/items.js";

test("password answer matches SprigCast's (obs-websocket 5 scheme)", () => {
	assert.equal(authAnswer("leafy", "salt1", "chal2"), "0CjBF+kyqOBOjAwldo0zscggufE/eEKk/jy6hl6VImM=" /* sprigcast.control.protocol.auth_string */);
});

class FakeSocket extends EventEmitter {
	static all = [];
	constructor(url) {
		super();
		this.url = url;
		this.sent = [];
		this.closed = false;
		FakeSocket.all.push(this);
	}
	static get last() {
		return FakeSocket.all.at(-1) ?? null;
	}
	send(text) {
		this.sent.push(JSON.parse(text));
	}
	close() {
		this.closed = true;
	}
	say(message) {
		this.emit("message", JSON.stringify(message));
	}
}

const tick = () => new Promise((r) => setImmediate(r));

// What SprigCast answers to the catch-up, as in tests/test_streamdeck_contract.py.
const ANSWERS = {
	"bloom.current": { onAir: { horizontal: { name: "BRB" }, vertical: null } },
	"sounds.list": { sounds: [{ name: "Mic", muted: false, volumeDb: -6 }] },
	"stream.status": { on: true },
	"record.status": { on: false },
	"clips.status": { on: true },
	"camera.status": { on: false },
	"gardens.list": { garden: "Main", gardens: ["Main"] },
	"paths.list": { path: "Main", paths: ["Main"] },
	"transition.get": { kind: "fade", ms: 300, kinds: ["cut", "fade"] },
	"media.list": { media: [{ media: "Intro", state: "playing" }] },
	"sprigs.list": { sprigs: [{ name: "Frame", state: "Quiet", states: ["Quiet"] }] },
};

async function welcome(socket) {
	socket.say({ hello: { auth: null } });
	socket.say({ welcome: {} });
	for (const request of socket.sent.filter((m) => m.do)) {
		const result = ANSWERS[request.do];
		socket.say(result ? { id: request.id, ok: true, result } : { id: request.id, ok: false, error: { code: "unknown_action", message: "no" } });
	}
	await tick();
}

test("connects only while wanted, catches up, and tracks what's on air", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	assert.equal(FakeSocket.last, null);
	sc.want(true);
	const socket = FakeSocket.last;
	assert.equal(socket.url, "ws://127.0.0.1:4456/sprigcast");
	await welcome(socket);
	assert.deepEqual(socket.sent[0], { auth: null, name: "Stream Deck", events: EVENTS });
	assert.equal(sc.ready, true);
	assert.match(sc.status, /Connected to SprigCast on port 4456/);
	assert.equal(sc.isOnAir("BRB"), true);
	assert.equal(sc.state.stream, true);
	assert.equal(sc.state.clips, true);
	assert.equal(sc.state.media.Intro, "playing");
	assert.equal(sc.state.sprigs.Frame, "Quiet");
	assert.equal(sc.state.deaths, null); // deaths.get failed (no Death count): the rest still caught up
	socket.say({ event: "bloom.shown", bloom: "Gaming", shape: "horizontal" });
	assert.equal(sc.isOnAir("Gaming"), true);
	socket.say({ event: "sound.changed", name: "Mic", muted: true });
	assert.equal(sc.state.sounds.Mic, true);
	sc.want(false);
	assert.equal(sc.socket, null);
	assert.equal(sc.status, "Not connected");
});

test("an item in a bloom's own sprig lights a key set to the bloom", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	sc.want(true);
	await welcome(FakeSocket.last);
	sc.state.items["Chatting/Cam|both"] = true; // a both-shapes key's answer from before
	FakeSocket.last.say({ event: "item.changed", sprig: "Chatting 2", blooms: ["Chatting"], item: "Cam", shape: "vertical", visible: false });
	assert.equal(sc.state.items["Chatting/Cam|vertical"], false);
	assert.equal(sc.state.items["Chatting 2/Cam|vertical"], false);
	assert.equal(sc.state.items["Chatting/Cam|both"], undefined); // asks again: still shown horizontally?
	sc.want(false);
});

test("looks on 4455 then 4456 with no port set, and steps past OBS", async (t) => {
	t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
	FakeSocket.all = [];
	assert.deepEqual(AUTO_PORTS, [4455, 4456]);
	const sc = new SprigCast({ WebSocketClass: FakeSocket, info: "" });
	sc.want(true);
	assert.equal(FakeSocket.last.url, "ws://127.0.0.1:4455/sprigcast");
	FakeSocket.last.say({ op: 0, d: { obsWebSocketVersion: "5.5.0" } }); // OBS holds 4455
	assert.equal(FakeSocket.all[0].closed, true);
	t.mock.timers.tick(250);
	assert.equal(FakeSocket.last.url, "ws://127.0.0.1:4456/sprigcast");
	FakeSocket.last.emit("close", 1006, ""); // nothing there yet
	assert.match(sc.status, /4455 or 4456/);
	t.mock.timers.tick(1000);
	assert.equal(FakeSocket.last.url, "ws://127.0.0.1:4455/sprigcast"); // and round again
	FakeSocket.last.emit("close", 1006, "");
	t.mock.timers.tick(100); // each port once a round, without waiting between them
	assert.equal(FakeSocket.last.url, "ws://127.0.0.1:4456/sprigcast");
	sc.want(false);
});

test("SprigCast restarting: keys go dark, then it looks again within seconds", async (t) => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	sc.want(true);
	await welcome(FakeSocket.last);
	assert.equal(sc.state.stream, true);
	t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
	const seen = [];
	sc.on("connection", (up) => seen.push(up));
	FakeSocket.last.say({ event: "app.closing" });
	FakeSocket.last.emit("close", 1001, "");
	assert.deepEqual(seen, [false]);
	assert.equal(sc.state.stream, false); // not a Live key still lit for a closed SprigCast
	assert.equal(sc.ready, false);
	t.mock.timers.tick(1000);
	assert.equal(FakeSocket.all.length, 2);
	assert.equal(FakeSocket.last.url, "ws://127.0.0.1:4456/sprigcast"); // a set port stays put
	sc.want(false);
});

test("a wrong password says so and waits for a new one", async (t) => {
	t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, password: "nope", WebSocketClass: FakeSocket });
	const refused = [];
	sc.on("refused", (why) => refused.push(why));
	sc.want(true);
	FakeSocket.last.say({ hello: { auth: { salt: "s", challenge: "c" } } });
	assert.equal(FakeSocket.last.sent[0].auth, authAnswer("nope", "s", "c"));
	FakeSocket.last.emit("close", 4009, "Wrong password.");
	assert.deepEqual(refused, ["Wrong password."]);
	assert.match(sc.status, /Wrong password/);
	sc.configure({ port: 4456, password: "leafy" }); // a new password: try at once
	assert.equal(FakeSocket.all.length, 2);
	sc.want(false);
});

test("a connection that never says hello, or stops answering pings, is dropped", async (t) => {
	t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	sc.want(true);
	t.mock.timers.tick(5000); // no hello
	t.mock.timers.tick(1000);
	assert.equal(FakeSocket.all.length, 2);
	sc.want(false);
});

test("connects by itself from SprigCast's api.json, as soon as SprigCast opens", async (t) => {
	t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
	FakeSocket.all = [];
	const dir = mkdtempSync(join(tmpdir(), "sprigcast-"));
	const info = join(dir, "api.json");
	assert.equal(infoFile({ LOCALAPPDATA: "C:\\Users\\me\\AppData\\Local" }).replace(/\\/g, "/"),
		"C:/Users/me/AppData/Local/Slothbloom/SprigCast/api.json");
	assert.equal(infoFile({ HOME: "/Users/me" }, "darwin"), "/Users/me/Library/Preferences/Slothbloom/SprigCast/api.json");
	const sc = new SprigCast({ WebSocketClass: FakeSocket, info });
	sc.want(true);
	assert.equal(FakeSocket.all.length, 0); // SprigCast closed: no connection tried, just a look for the file
	assert.equal(sc.status, "Waiting for SprigCast to open");
	writeFileSync(info, JSON.stringify({ app: "SprigCast", port: 4457, path: "/sprigcast", password: "leafy" }));
	t.mock.timers.tick(2000);
	assert.equal(FakeSocket.last.url, "ws://127.0.0.1:4457/sprigcast");
	FakeSocket.last.say({ hello: { auth: { salt: "s", challenge: "c" } } });
	assert.equal(FakeSocket.last.sent[0].auth, authAnswer("leafy", "s", "c"));
	sc.want(false);
	rmSync(dir, { recursive: true, force: true });
});

test("a password typed in the key settings wins over api.json", async () => {
	FakeSocket.all = [];
	const dir = mkdtempSync(join(tmpdir(), "sprigcast-"));
	const info = join(dir, "api.json");
	writeFileSync(info, JSON.stringify({ port: 4457, password: "leafy" }));
	const sc = new SprigCast({ WebSocketClass: FakeSocket, info, port: 4456, password: "typed" });
	sc.want(true);
	assert.equal(FakeSocket.last.url, "ws://127.0.0.1:4456/sprigcast");
	FakeSocket.last.say({ hello: { auth: { salt: "s", challenge: "c" } } });
	assert.equal(FakeSocket.last.sent[0].auth, authAnswer("typed", "s", "c"));
	sc.want(false);
	rmSync(dir, { recursive: true, force: true });
});

test("every key style has a picture for every key state", async () => {
	const { readFileSync, existsSync } = await import("node:fs");
	const root = new URL("../com.slothbloom.sprigcast.sdPlugin/", import.meta.url);
	const manifest = JSON.parse(readFileSync(new URL("manifest.json", root), "utf8"));
	const plugin = readFileSync(new URL("../src/plugin.js", import.meta.url), "utf8");
	const styles = [...plugin.match(/STYLES = new Set\(\[([^\]]+)\]/)[1].matchAll(/"(\w+)"/g)].map((m) => m[1]);
	assert.deepEqual(styles, ["app", "flat", "canopy", "colour", "graphite"]);
	for (const action of manifest.Actions) {
		const suffix = action.UUID.split(".").pop();
		const states = Number(plugin.match(new RegExp(`super\\("${suffix}"(?:, (\\d))?\\)`))?.[1] ?? 2);
		assert.equal(states, action.States.length, `${suffix} states`);
		for (const style of styles.slice(1)) {
			for (let n = 0; n < states; n++) {
				assert.ok(existsSync(new URL(`imgs/styles/${style}/${suffix}/key${n}@2x.png`, root)), `${style}/${suffix}/key${n}`);
			}
		}
	}
});

test("a pairing code is sent once and the key it gets becomes the password", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket, info: "" });
	let paired = null;
	sc.on("paired", (key) => (paired = key));
	sc.configure({ port: 4456, pair: "123 456" });
	sc.want(true);
	const socket = FakeSocket.last;
	socket.say({ hello: { auth: { salt: "s", challenge: "c" } } });
	assert.deepEqual(socket.sent[0], { pair: "123456", name: "Stream Deck", events: EVENTS });
	socket.say({ paired: { key: "sc_abc", name: "Stream Deck" } });
	assert.equal(paired, "sc_abc");
	assert.equal(sc.password, "sc_abc");
	assert.equal(sc.pairCode, "");
	sc.want(false);

	// A wrong or old code: dropped, and the line says what to do.
	FakeSocket.all = [];
	const again = new SprigCast({ port: 4456, WebSocketClass: FakeSocket, info: "" });
	let failed = false;
	again.on("pairFailed", () => (failed = true));
	again.configure({ port: 4456, pair: "999999" });
	again.want(true);
	FakeSocket.last.emit("close", 4011, Buffer.from("Wrong or expired pairing code."));
	assert.equal(failed, true);
	assert.equal(again.pairCode, "");
	assert.match(again.status, /Pair a device/);
	again.want(false);
});

test("every key has a dark offline picture for when SprigCast is closed", async () => {
	const { readFileSync, existsSync } = await import("node:fs");
	const root = new URL("../com.slothbloom.sprigcast.sdPlugin/", import.meta.url);
	const manifest = JSON.parse(readFileSync(new URL("manifest.json", root), "utf8"));
	for (const action of manifest.Actions) {
		const suffix = action.UUID.split(".").pop();
		assert.ok(existsSync(new URL(`imgs/offline/${suffix}.png`, root)), suffix);
	}
});

test("the timer key's time: as SprigCast writes it, counted on between its words", () => {
	assert.equal(clockText(0), "0:00");
	assert.equal(clockText(65.9), "1:05");
	assert.equal(clockText(3723), "1:02:03");
	assert.equal(timerText(null), "");
	const at = 1_000_000;
	const down = { mode: "countdown", seconds: 300, running: true, done: false, text: "5:00", at };
	assert.equal(timerText(down, at), "5:00");
	assert.equal(timerText(down, at + 400), "5:00"); // 4:59.6 still shows 5:00, as SprigCast's own
	assert.equal(timerText(down, at + 1000), "4:59");
	assert.equal(timerText(down, at + 400_000), "0:00"); // never below 0 while timer.done is on its way
	const up = { mode: "stopwatch", seconds: 59.5, running: true, done: false, text: "0:59", at };
	assert.equal(timerText(up, at + 600), "1:00");
	assert.equal(timerText({ ...up, mode: "uptime" }, at + 3_600_000), "1:00:59");
	assert.equal(timerText({ ...down, running: false, done: true, text: "Starting!" }, at + 99_000), "Starting!"); // Done text
	assert.equal(timerText({ ...down, running: false, text: "" }, at + 99_000), "5:00");
});

test("the add-time key adds a minute unless set", () => {
	assert.equal(addSeconds({}), 60);
	assert.equal(addSeconds({ seconds: "" }), 60);
	assert.equal(addSeconds({ seconds: "30" }), 30);
	assert.equal(addSeconds({ seconds: " -15 " }), -15);
	assert.equal(addSeconds({ seconds: "lots" }), 60);
	assert.equal(addSeconds({ seconds: "0" }), 60);
});

test("tracks the stream timer: catch-up, timer.changed, and asks again when a countdown ends", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	sc.want(true);
	const socket = FakeSocket.last;
	ANSWERS["timer.get"] = { source: "Timer", mode: "countdown", seconds: 300, running: false, done: false, text: "5:00" };
	try {
		await welcome(socket);
	} finally {
		delete ANSWERS["timer.get"];
	}
	assert.equal(sc.state.timer.text, "5:00");
	assert.equal(sc.state.timer.running, false);
	socket.say({ event: "timer.changed", source: "Timer", mode: "countdown", seconds: 240, running: true, done: false, text: "4:00" });
	assert.equal(sc.state.timer.seconds, 240);
	assert.equal(sc.state.timer.running, true);
	assert.ok(Math.abs(sc.state.timer.at - Date.now()) < 1000);
	const before = socket.sent.length;
	socket.say({ event: "timer.done", source: "Timer" });
	const ask = socket.sent.slice(before).find((m) => m.do === "timer.get");
	assert.ok(ask, "asked where the timer is");
	socket.say({ id: ask.id, ok: true, result: { source: "Timer", mode: "countdown", seconds: 0, running: false, done: true, text: "Live!" } });
	await tick();
	assert.equal(sc.state.timer.done, true);
	assert.equal(timerText(sc.state.timer), "Live!");
	sc.want(false);
});

test("no Stream timer added: the timer is unknown, and the rest still caught up", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	sc.want(true);
	await welcome(FakeSocket.last);
	assert.equal(sc.state.timer, null);
	assert.equal(sc.state.stream, true);
	sc.want(false);
});

test("tracks a paused recording for the Pause recording key", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	sc.want(true);
	const socket = FakeSocket.last;
	ANSWERS["record.status"] = { on: true, seconds: 12, paused: true };
	try {
		await welcome(socket);
	} finally {
		ANSWERS["record.status"] = { on: false };
	}
	assert.equal(sc.state.record, true);
	assert.equal(sc.state.recordPaused, true);
	socket.say({ event: "record.paused", paused: false });
	assert.equal(sc.state.recordPaused, false);
	socket.say({ event: "record.paused", paused: true });
	socket.say({ event: "record.changed", on: false });
	assert.equal(sc.state.recordPaused, false); // stopped: not paused any more
	sc.want(false);
});

test("tracks each place for the Place key: catch-up, place.changed, and none once the stream ends", async () => {
	FakeSocket.all = [];
	const saved = ANSWERS["stream.status"];
	ANSWERS["stream.status"] = { on: true, places: [
		{ id: "out-1", on: true, state: "live" },
		{ id: "out-2", on: false, state: "stopped" },
		{ id: "out-3", on: true, reconnecting: true }, // an older SprigCast: no state
	] };
	const client = new SprigCast({ WebSocketClass: FakeSocket, info: "" });
	client.configure({ port: 4455, password: "x" });
	client.want(true);
	const socket = FakeSocket.last;
	await welcome(socket);
	ANSWERS["stream.status"] = saved;
	assert.equal(socket.sent.find((m) => "auth" in m).name, "Stream Deck"); // SprigCast's log names it
	assert.deepEqual(client.state.places, { "out-1": "live", "out-3": "reconnecting" });
	socket.say({ event: "place.changed", place: "out-1", state: "reconnecting", was: "live", reconnects: 1, dropped: true });
	assert.equal(client.state.places["out-1"], "reconnecting");
	assert.equal(placeTitle(client.state.places["out-1"]), "Retrying");
	socket.say({ event: "place.changed", place: "out-1", state: "live", was: "reconnecting", reconnects: 1 });
	assert.equal(placeTitle(client.state.places["out-1"]), undefined);
	socket.say({ event: "place.changed", place: "out-3", state: "stopped", was: "reconnecting" });
	assert.deepEqual(client.state.places, { "out-1": "live" });
	client.setPlaces([{ id: "out-2", on: true, state: "connecting" }, { id: "out-1", on: false }]); // a place.start answer
	assert.deepEqual(client.state.places, { "out-2": "connecting" });
	assert.equal(placeState({ on: true }), "live");
	socket.say({ event: "stream.changed", on: false });
	assert.deepEqual(client.state.places, {});
	client.want(false);
});

test("Show or hide: a leaf inside a sprig is picked as Sprig › Leaf", async () => {
	const { itemTarget } = await import("../src/items.js");
	assert.deepEqual(itemTarget({ bloom: "Show", item: "Website" }), { bloom: "Show", item: "Website" });
	assert.deepEqual(itemTarget({ bloom: "Show", item: "Frame › Cam" }), { sprig: "Frame", item: "Cam" });
	assert.deepEqual(itemTarget({ bloom: "Show", item: "Frame › Corner › Logo" }), { sprig: "Corner", item: "Logo" });
});

test("speaks API 1 when SprigCast offers it, and API 0 to an older SprigCast", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	sc.want(true);
	const socket = FakeSocket.last;
	socket.say({ hello: { auth: null, apis: [0, 1] } });
	assert.deepEqual(socket.sent[0], { api: 1, auth: null, name: "Stream Deck", events: EVENTS });
	socket.say({ welcome: { api: 1 } });
	for (const request of socket.sent.filter((m) => m.do)) {
		assert.ok(request.data && typeof request.data === "object", `${request.do} sends its fields under data`);
		const result = ANSWERS[request.do];
		socket.say(result ? { id: request.id, ok: true, result } : { id: request.id, ok: false, error: { code: "unknown_action", message: "no" } });
	}
	await tick();
	assert.equal(sc.isOnAir("BRB"), true);
	socket.say({ event: "bloom.shown", group: "bloom", data: { bloom: "Gaming", shape: "horizontal" }, at: "2026-11-27T03:00:00.000Z" });
	assert.equal(sc.isOnAir("Gaming"), true);
	sc.run("sound.mute", { sound: "Mic" }).catch(() => {});
	sc.run("sound.mute", { sound: "Mic", muted: true }).catch(() => {});
	sc.run("camera.set").catch(() => {});
	const [toggle, set, camera] = socket.sent.slice(-3);
	assert.deepEqual([toggle.do, toggle.data], ["sound.toggle", { sound: "Mic" }]);
	assert.deepEqual([set.do, set.data], ["sound.mute", { sound: "Mic", muted: true }]);
	assert.equal(camera.do, "camera.toggle");
	assert.deepEqual(Object.keys(TOGGLES).sort(), ["camera.set", "item.lock", "media.loop", "sound.mute"]);
	sc.want(false);

	FakeSocket.all = [];
	const old = new SprigCast({ port: 4456, WebSocketClass: FakeSocket });
	old.want(true);
	await welcome(FakeSocket.last);
	assert.deepEqual(FakeSocket.last.sent[0], { auth: null, name: "Stream Deck", events: EVENTS });
	old.run("sound.mute", { sound: "Mic" }).catch(() => {});
	assert.deepEqual(FakeSocket.last.sent.at(-1).do, "sound.mute");
	assert.equal(FakeSocket.last.sent.at(-1).sound, "Mic");
	old.want(false);
});

test("Monitor, Ducking, Countdown and features: caught up, then kept by their events", async () => {
	FakeSocket.all = [];
	const saved = { ...ANSWERS };
	ANSWERS["sounds.list"] = { sounds: [{ name: "Mic", muted: false, volumeDb: -6, monitor: "only" }], ducking: false };
	ANSWERS["countdown.get"] = { seconds: 300, running: false, done: false, text: "5:00" };
	ANSWERS["app.info"] = { features: ["sound.monitor", "app.optimize"] };
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket, info: "" });
	sc.want(true);
	const socket = FakeSocket.last;
	await welcome(socket);
	assert.equal(sc.state.monitors.Mic, "only");
	assert.equal(sc.state.ducking, false);
	assert.equal(sc.has("sound.monitor"), true);
	assert.equal(sc.has("app.checkUpdates"), false);
	assert.equal(countdownText(sc.state.countdown), "5:00");
	socket.say({ event: "sound.changed", name: "Mic", muted: false, volumeDb: -6, monitor: "off" });
	socket.say({ event: "sound.ducking", on: true });
	socket.say({ event: "countdown.changed", seconds: 3725, running: true, done: false, text: "1:02:05" });
	assert.equal(sc.state.monitors.Mic, "off");
	assert.equal(sc.state.ducking, true);
	assert.equal(countdownText(sc.state.countdown, sc.state.countdown.at + 5000), "1:02:00"); // H:MM:SS from an hour on
	sc.want(false);
	Object.assign(ANSWERS, saved);
	delete ANSWERS["countdown.get"];
	delete ANSWERS["app.info"];
});

test("a refused action keeps SprigCast's error code (the Go live key says Check SprigCast)", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket, info: "" });
	sc.want(true);
	const socket = FakeSocket.last;
	await welcome(socket);
	const asked = sc.run("stream.toggle");
	const request = socket.sent.at(-1);
	socket.say({ id: request.id, ok: false, error: { code: "doctor_warnings", message: "Not live: low disk." } });
	await assert.rejects(asked, (error) => error.code === "doctor_warnings" && /low disk/.test(error.message));
	sc.want(false);
});

test("a finished countdown shows its Done text", () => {
	assert.equal(countdownText({ seconds: 0, running: false, done: true, text: "We're live!", at: 0 }), "We're live!");
	assert.equal(countdownText(null), "");
});

test("a Filter key works on the source, or on a sprig's placements when a canvas is picked", () => {
	assert.deepEqual(filterOwner({ source: "Cam" }), { source: "Cam" });
	assert.deepEqual(filterOwner({ source: "Frame", shape: "both" }), { source: "Frame" });
	assert.deepEqual(filterOwner({ source: "Frame", shape: "vertical" }), { sprig: "Frame", shape: "vertical" });
});

test("pictures for the jobs a key can switch to (Monitor, Ducking, Check for updates, Move) in every style", async () => {
	const { existsSync } = await import("node:fs");
	const root = new URL("../com.slothbloom.sprigcast.sdPlugin/", import.meta.url);
	for (const [variant, states] of [["monitor", 2], ["ducking", 2], ["updates", 1], ["move", 2], ["vodsafe", 2], ["hang", 1], ["hide", 1], ["break", 1],
		["end", 1], ["alerts", 1], ["tts", 1], ["hydrate", 1], ["clipnext", 1], ["nametag", 1], ["emotes", 1], ["goal", 1], ["chat", 1], ["reward", 1], ["points", 1], ["battles", 1], ["acorns", 1], ["poll", 1], ["prediction", 1]]) {
		assert.ok(existsSync(new URL(`imgs/offline/${variant}.png`, root)), `offline ${variant}`);
		for (let n = 0; n < states; n++) {
			assert.ok(existsSync(new URL(`imgs/actions/${variant}/key${n}@2x.png`, root)), `${variant} ${n}`);
			for (const style of ["flat", "canopy", "colour", "graphite"]) {
				assert.ok(existsSync(new URL(`imgs/styles/${style}/${variant}/key${n}@2x.png`, root)), `${style} ${variant} ${n}`);
			}
		}
	}
});

test("Move keys follow move.changed: where a camera box went, by the bloom or sprig it's in", async () => {
	FakeSocket.all = [];
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket, info: "" });
	sc.want(true);
	const socket = FakeSocket.last;
	await welcome(socket);
	socket.say({ event: "move.changed", source: "Camera Box", in: "Live", at: "moved", sprig: "Camera Box" });
	socket.say({ event: "move.changed", source: "Cam", in: "Frame", at: "home" });
	assert.equal(sc.state.moves["Live/Camera Box"], "moved");
	assert.equal(sc.state.moves["Frame/Cam"], "home");
	sc.want(false);
});

test("VOD-safe: caught up from sounds.list and kept by sound.changed", async () => {
	FakeSocket.all = [];
	const saved = { ...ANSWERS };
	ANSWERS["sounds.list"] = { sounds: [{ name: "Music", muted: false, volumeDb: 0, vodSafe: false }] };
	const sc = new SprigCast({ port: 4456, WebSocketClass: FakeSocket, info: "" });
	sc.want(true);
	const socket = FakeSocket.last;
	await welcome(socket);
	assert.equal(sc.state.vodSafe.Music, false);
	socket.say({ event: "sound.changed", name: "Music", muted: false, volumeDb: 0, vodSafe: true });
	assert.equal(sc.state.vodSafe.Music, true);
	sc.want(false);
	Object.assign(ANSWERS, saved);
});

test("a Goal key adds 1 to goal 1 unless set", () => {
	assert.equal(goalNumber({}), 1);
	assert.equal(goalNumber({ goal: "3" }), 3);
	assert.equal(goalNumber({ goal: "7" }), 1);
	assert.equal(goalAmount({}), 1);
	assert.equal(goalAmount({ amount: "-1" }), -1);
	assert.equal(goalAmount({ amount: "abc" }), 1);
});

test("Light keys: lit while their light is on, or any light for All lights", () => {
	const sc = new SprigCast();
	assert.equal(sc.lightOn("*"), false);
	sc.setLights([{ id: "elgato:a", name: "Key Light", on: false }, { id: "lifx:b", name: "Strip", on: true, color: "#8000ff", colors: true }]);
	assert.equal(sc.lightOn("elgato:a"), false);
	assert.equal(sc.lightOn("Strip"), true);
	assert.equal(sc.lightOn("*"), true);
	assert.equal(sc.lightOn(""), true);
	sc.setLights([{ id: "lifx:b", name: "Strip", on: false }]); // a press's answer: that light only
	assert.equal(sc.lightOn("*"), false);
	assert.equal(sc.state.lights["lifx:b"].color, "");
	sc.setLights(undefined); // an older SprigCast, or no lights added
	assert.equal(Object.keys(sc.state.lights).length, 2);
});

test("the Plugin action key: short labels, and the fields an action needs", () => {
	assert.equal(actionLabel({ do: "acorns.throw", about: "Throw an acorn at the streamer. It sticks." }), "Throw an acorn at the streamer (acorns.throw)");
	assert.equal(actionLabel({ do: "quiz.end" }), "quiz.end");
	assert.equal(fieldsTemplate({ kind: "follow, sub or raid", minutes: "?how long" }), '{"kind":"follow, sub or raid"}');
	assert.equal(fieldsTemplate({}), "");
	assert.equal(fieldsHint({ kind: "x", minutes: "?y" }), "Takes: kind, minutes (optional)");
	assert.equal(fieldsHint({}), "Takes nothing: leave Fields empty");
});

test("the SprigCast key has a second picture for every job (lit while a light is on)", async () => {
	const { existsSync } = await import("node:fs");
	const root = new URL("../com.slothbloom.sprigcast.sdPlugin/", import.meta.url);
	for (const job of ["app", "updates", "break", "goal", "light"]) {
		for (const style of ["actions", "styles/flat", "styles/canopy", "styles/colour", "styles/graphite"]) {
			assert.ok(existsSync(new URL(`imgs/${style}/${job}/key1@2x.png`, root)), `${style} ${job}`);
		}
	}
});

test("every key state has a line icon for the base key style", () => {
	const maker = readFileSync(new URL("../tools/make_images.py", import.meta.url), "utf8");
	const icons = readFileSync(new URL("../tools/v1_icons.py", import.meta.url), "utf8");
	const block = maker.slice(maker.indexOf("APP = {"), maker.indexOf("def pack_lines"));
	const names = new Set([...block.matchAll(/\("([\w-]+)", (?:"\w+"|None)\)/g)].map((m) => m[1]));
	assert.ok(names.size > 40);
	for (const name of names) assert.ok(icons.includes(`'${name}':`), name);
});
