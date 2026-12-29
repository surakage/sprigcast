// The settings panel for every SprigCast key. Stream Deck calls connectElgatoStreamDeckSocket().
// Fields per key are below. Names (blooms, sounds...) are drop-down lists filled from SprigCast: the whole list
// every time, whatever is picked now. A name that isn't in SprigCast's list right now stays in it, so a key set up
// while SprigCast is closed keeps its setting.

const FIELDS = {
	bloom: [["bloom", "Bloom", "getBlooms"], ["shape", "Shape", ["both", "horizontal", "vertical"]]],
	mute: [["mode", "Press", [["toggle", "Mute or unmute"], ["mute", "Mute"], ["unmute", "Unmute"],
		["monitor", "Monitor: next (Off, On, Only)"], ["monitor-off", "Monitor Off"], ["monitor-on", "Monitor On"],
		["monitor-only", "Monitor Only"], ["ducking", "Ducking on or off"], ["ducking-on", "Ducking on"],
		["ducking-off", "Ducking off"], ["vod", "VOD-safe: in or out"], ["vod-on", "VOD-safe: keep in VODs"],
		["vod-off", "VOD-safe: keep out of VODs"]]], ["sound", "Sound", "getSounds"]],
	item: [["bloom", "Bloom", "getBlooms"], ["item", "Item", "getItems"], ["mode", "Press", [["toggle", "Toggle"], ["show", "Show"], ["hide", "Hide"],
		["move", "Go there or come back"]]],
		["shape", "Shape", ["both", "horizontal", "vertical"]]],
	screenshot: [["shape", "Shape", ["both", "horizontal", "vertical"]]],
	"sprig-state": [["sprig", "Sprig or group", "getSprigs"], ["state", "State", null]],
	volume: [["sound", "Sound", "getSounds"], ["mode", "Press", ["change", "set"]], ["step", "Change (dB)", null],
		["db", "Set to (dB)", null]],
	media: [["media", "Media", "getMedia"], ["mode", "Press", [["toggle", "Play or pause"], ["play", "Play"], ["pause", "Pause"],
		["restart", "Restart"], ["stop", "Stop"], ["next", "Playlist: next"], ["previous", "Playlist: previous"],
		["shuffle", "Playlist: shuffle on or off"]]]],
	filter: [["source", "Source", "getSources"], ["filter", "Filter", "getFilters"], ["mode", "Press", ["toggle", "on", "off"]],
		["shape", "Canvas", [["both", "Both"], ["horizontal", "Horizontal"], ["vertical", "Vertical"]]]],
	transition: [["kind", "Transition", "getTransitions"], ["ms", "Length (ms)", null],
		["easing", "Easing", [["", "As it is"], ["smooth", "Smooth"], ["ease_out", "Ease out"], ["ease_in", "Ease in"],
			["linear", "Linear"], ["spring", "Spring"]]]],
	place: [["place", "Destination", "getPlaces"], ["mode", "Press", ["toggle", "start", "stop"]]],
	live: [["warned", "On a warning", [["stop", "Show Check SprigCast"], ["go", "Go live anyway"]]]],
	countdown: [["mode", "Press", [["toggle", "Start or pause"], ["start", "Start"], ["pause", "Pause"], ["reset", "Reset"],
		["add", "Add time"]]], ["seconds", "Add seconds", null]],
	app: [["mode", "Press", [["optimize", "Optimize"], ["updates", "Check for updates"],
		["break", "Break: start now"], ["break-end", "Break: end now"], ["end-stop", "Ending: stay live"],
		["end-later", "Ending: move it later"], ["alerts-pause", "Alerts: hold"], ["alerts-resume", "Alerts: let through"],
		["alerts-skip", "Alerts: skip this one"], ["tts-skip", "Text to Speech: skip line"],
		["tts-clear", "Text to Speech: clear all"], ["hydrate", "Hydration: show now"],
		["hydrate-snooze", "Hydration: snooze"], ["clip-next", "Random clip: next"], ["nametag", "Name tag: show"],
		["emotes-clear", "Emote wall: clear"], ["goal", "Goal: add"], ["chat", "Chat: send a message"],
		["reward", "Reward: pause or resume"], ["light-toggle", "Light: on or off"], ["light-on", "Light: on"],
		["light-off", "Light: off"], ["light-brighter", "Light: brighter"], ["light-dimmer", "Light: dimmer"],
		["light-warmer", "Light: warmer"], ["light-cooler", "Light: cooler"], ["light-color", "Light: color"],
		["points-games", "Points games: on or off"], ["battles-clear", "Critter Battles: end the battle"],
		["acorns-pause", "Acorn Toss: pause or resume throws"],
		["acorns-clear", "Acorn Toss: swipe the throws off the screen"],
		["poll-end", "Chat: End Poll"], ["prediction-lock", "Chat: Lock Prediction"],
		["prediction-cancel", "Chat: Cancel Prediction"]]],
		["game", "Game", [["", "All points games"], ["roulette", "Roulette"], ["slots", "Slots"], ["coinflip", "Coin flip"],
			["duel", "Duel"], ["pot", "Pot"]]],
		["light", "Light", "getLights"], ["color", "Color (red, #ff8800, warm)", null],
		["goal", "Goal", [["1", "Goal 1"], ["2", "Goal 2"], ["3", "Goal 3"]]], ["amount", "Add (or -1)", null],
		["text", "Message", null], ["as", "Send as", [["me", "Me"], ["bot", "My bot"]]],
		["reward", "Reward name", null],
		["platform", "Where", [["all", "Everywhere"], ["twitch", "Twitch"], ["youtube", "YouTube"], ["kick", "Kick"]]]],
	garden: [["garden", "Garden", "getGardens"]],
	path: [["path", "Path", "getPaths"]],
	timer: [["mode", "Press", [["toggle", "Start or pause"], ["start", "Start"], ["pause", "Pause"]]]],
	replay: [["mode", "Press", [["play", "Play a replay"], ["stop", "Stop the replay"]]]],
	deaths: [["mode", "Press", ["add", "remove", "reset", "show"]]],
	"timer-add": [["seconds", "Seconds", null]],
	"record-pause": [["mode", "Press", ["toggle", "pause", "resume"]]],
	chapter: [["name", "Chapter name", null]],
	freeze: [["what", "Sprig or group", "getFreezable"], ["mode", "Press", [["freeze", "Freeze"], ["toggle", "Freeze or unfreeze"],
		["stop", "Unfreeze"], ["hang", "Flip: flip or flip back"], ["hide", "Mosaic: on or off"],
		["hide-blackout", "Curtain: on or off"]]], ["seconds", "Seconds", null]],
	pngtuber: [["mode", "Press", ["expression", "next", "reset"]], ["expression", "Expression", "getExpressions"],
		["seconds", "For seconds", null]],
	run: [["action", "Action", "getActions"], ["fields", "Fields (JSON)", "json"]], // in sections by plugin
	// The THSV Teleprompter app, not SprigCast: [value, label] pairs, and its own port (8765 unless changed there).
	teleprompter: [["command", "Press", [["toggle", "Play or pause"], ["start", "Start"], ["pause", "Pause"], ["reset", "Reset"],
		["next", "Next"], ["prev", "Previous"], ["faster", "Faster"], ["slower", "Slower"], ["bigger", "Bigger text"],
		["smaller", "Smaller text"], ["mirror", "Mirror"], ["loop", "Repeat section"]]], ["tpPort", "Port", "port:8765"]],
};

const OWN_APP = new Set(["teleprompter"]); // keys for other apps: no SprigCast connection box

let socket, context, settings = {}, globals = {};

function send(event, payload) {
	socket?.send(JSON.stringify({ event, context, ...(payload === undefined ? {} : { payload }) }));
}

function build(kind) {
	const form = document.getElementById("fields");
	for (const [key, label, source] of FIELDS[kind] ?? []) {
		const row = document.createElement("label");
		row.className = "row";
		row.innerHTML = `<span></span>`;
		row.firstChild.textContent = label;
		let input;
		if (Array.isArray(source)) {
			input = document.createElement("select");
			for (const value of source) {
				if (Array.isArray(value)) input.add(new Option(value[1], value[0]));
				else input.add(new Option(value[0].toUpperCase() + value.slice(1), value));
			}
		} else if (source === "json") {
			input = document.createElement("textarea");
			input.placeholder = '{"bloom": "BRB"}';
		} else if (typeof source === "string" && source.startsWith("port:")) {
			input = document.createElement("input");
			input.type = "number";
			input.min = "1";
			input.max = "65535";
			input.placeholder = source.slice(5);
		} else if (source) {
			input = document.createElement("select");
			input.dataset.source = source;
			input.dataset.key = key;
			fillSelect(input, []);
		} else {
			input = document.createElement("input");
		}
		input.id = `f-${key}`;
		const first = Array.isArray(source) ? (Array.isArray(source[0]) ? source[0][0] : source[0]) : "";
		if (input.tagName !== "SELECT" || Array.isArray(source)) input.value = settings[key] ?? first;
		const save = () => {
			if (settings[key] === input.value) return;
			settings[key] = input.value;
			send("setSettings", settings);
			if (key === "source") askLists("getFilters"); // a source's own filters
			if (key === "bloom") askLists("getItems"); // what's in that bloom and its sprigs
			if (key === "mode") showFor(kind);
			if (key === "action") { // a new action: its own fields, filled in fresh
				const box = document.getElementById("f-fields");
				if (box) box.value = settings.fields = "";
				send("setSettings", settings);
				send("sendToPlugin", { event: "getFieldsFor", action: input.value });
			}
		};
		input.addEventListener("change", save);
		if (input.tagName !== "SELECT") input.addEventListener("input", save); // saved as you type: a press works at once
		row.appendChild(input);
		row.dataset.key = key;
		form.appendChild(row);
	}
	showFor(kind);
	if (OWN_APP.has(kind)) document.getElementById("connection").hidden = true;
	else if (!(FIELDS[kind] ?? []).length) document.getElementById("connection").open = true;
}

// Rows that only matter for some Press choices (hidden otherwise, so the panel stays short).
const ONLY_WHEN = {
	mute: { sound: (mode) => !String(mode ?? "toggle").startsWith("ducking") },
	countdown: { seconds: (mode) => mode === "add" },
	item: { shape: (mode) => mode !== "move" }, // a Move goes the same way on every canvas
	app: {
		goal: (mode) => mode === "goal", amount: (mode) => mode === "goal", text: (mode) => mode === "chat",
		as: (mode) => mode === "chat", reward: (mode) => mode === "reward", platform: (mode) => mode === "chat" || mode === "reward",
		light: (mode) => String(mode ?? "").startsWith("light-"), color: (mode) => mode === "light-color",
		game: (mode) => mode === "points-games",
	},
	freeze: { seconds: (mode) => !mode || mode === "freeze" }, // Flip, Mosaic and Curtain stay until pressed again
};

function showFor(kind) {
	for (const [key, wanted] of Object.entries(ONLY_WHEN[kind] ?? {})) {
		const row = document.querySelector(`.row[data-key="${key}"]`);
		if (row) row.hidden = !wanted(settings.mode);
	}
}

/** Every name SprigCast has, plus the one picked now (even if SprigCast doesn't have it right now). */
function fillSelect(select, items) {
	const picked = settings[select.dataset.key] ?? "";
	const listed = items.filter((i) => i.value);
	const names = listed.map((i) => i.value);
	const options = [new Option(names.length || picked ? "Choose…" : "Open SprigCast to pick", "")];
	options[0].disabled = true;
	if (picked && !names.includes(picked)) options.push(new Option(picked, picked));
	const groups = new Map(); // a list in sections (Groups, Sprigs in ...): one heading each
	for (const item of listed) {
		const option = new Option(item.label ?? item.value, item.value);
		if (!item.group) {
			options.push(option);
			continue;
		}
		if (!groups.has(item.group)) {
			const heading = document.createElement("optgroup");
			heading.label = item.group;
			groups.set(item.group, heading);
			options.push(heading);
		}
		groups.get(item.group).appendChild(option);
	}
	select.replaceChildren(...options);
	select.value = picked;
}

function fillList(event, items) {
	for (const select of document.querySelectorAll(`select[data-source="${event}"]`)) fillSelect(select, items);
}

/** Ask the plugin for the lists (all of them, or one). */
function askLists(only) {
	const wanted = new Set([...document.querySelectorAll("select[data-source]")].map((s) => s.dataset.source));
	for (const event of wanted) {
		if (event === "getFilters" && !settings.source) continue; // pick a source first
		if (event === "getItems" && !settings.bloom) continue; // pick a bloom first
		if (!only || event === only) send("sendToPlugin", { event, source: settings.source, bloom: settings.bloom });
	}
}

/** A Plugin action key's Fields box: what its action takes, and (an empty box) the needed fields to fill in. */
function showFields({ action, template, hint }) {
	const box = document.getElementById("f-fields");
	if (!box || action !== settings.action) return;
	let note = document.getElementById("fields-hint");
	if (!note) {
		note = document.createElement("div");
		note.id = "fields-hint";
		note.className = "hint";
		box.closest(".row").after(note);
	}
	note.textContent = hint ?? "";
	if (!box.value.trim() && template) {
		box.value = template;
		settings.fields = template;
		send("setSettings", settings);
	}
}

function showGlobals() {
	document.getElementById("port").value = globals.port ?? "";
	document.getElementById("password").value = globals.password ?? "";
	document.getElementById("style").value = globals.style ?? "app";
	document.getElementById("pair").value = globals.pair ?? "";
}

for (const id of ["port", "password", "style", "pair"]) {
	const save = (ev) => {
		if (globals[id] === ev.target.value) return;
		globals[id] = ev.target.value;
		send("setGlobalSettings", globals);
	};
	document.getElementById(id).addEventListener("change", save);
}

// eslint-disable-next-line no-unused-vars
function connectElgatoStreamDeckSocket(port, uuid, registerEvent, _info, actionInfo) {
	context = uuid;
	const info = JSON.parse(actionInfo);
	settings = info.payload?.settings ?? {};
	build(String(info.action).split(".").pop());
	socket = new WebSocket(`ws://127.0.0.1:${port}`);
	socket.onopen = () => {
		socket.send(JSON.stringify({ event: registerEvent, uuid }));
		send("getGlobalSettings");
		send("sendToPlugin", { event: "getStatus" });
		askLists();
		if (settings.action) send("sendToPlugin", { event: "getFieldsFor", action: settings.action });
	};
	socket.onmessage = (message) => {
		const data = JSON.parse(message.data);
		if (data.event === "didReceiveGlobalSettings") {
			globals = data.payload?.settings ?? {};
			showGlobals();
		} else if (data.event === "sendToPropertyInspector" && data.payload?.event === "status") {
			const text = data.payload.text ?? "";
			if (text.startsWith("Connected") && !document.getElementById("status").textContent.startsWith("Connected")) askLists();
			document.getElementById("status").textContent = text;
		} else if (data.event === "sendToPropertyInspector" && data.payload?.event === "fieldsFor") {
			showFields(data.payload);
		} else if (data.event === "sendToPropertyInspector" && data.payload?.items) {
			fillList(data.payload.event, data.payload.items);
		}
	};
}
