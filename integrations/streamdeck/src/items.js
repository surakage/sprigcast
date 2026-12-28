// Show or hide keys: a bloom's own sprigs, or a sprig inside one of its groups (a group is a "sprig" in the API).

export const NEST = " › "; // "Group › Sprig" in a Show or hide key's Item

/** What a Show or hide key changes: {bloom, item}, or for "Group › Sprig" the sprig in its (innermost) group. */
export function itemTarget(s) {
	const path = String(s.item ?? "").split(NEST);
	if (path.length > 1) return { sprig: path[path.length - 2], item: path[path.length - 1] };
	return { bloom: s.bloom, item: s.item };
}


const SHAPES = new Set(["both", "horizontal", "vertical"]);

/** Whose filters a Filter key works on: the source, or (a canvas picked) the sprig on that canvas. */
export function filterOwner(s) {
	const shape = SHAPES.has(s?.shape) ? s.shape : "both";
	return shape === "both" ? { source: s?.source } : { sprig: s?.source, shape };
}

/** A Goal key's goal: 1, 2 or 3 (1 unless set). */
export function goalNumber(s) {
	const n = Number(s?.goal);
	return [1, 2, 3].includes(n) ? n : 1;
}
/** How much a Goal key adds: 1 unless set (below 0 takes off). */
export function goalAmount(s) {
	const n = Number(String(s?.amount ?? "").trim() || 1);
	return Number.isInteger(n) && n !== 0 ? n : 1;
}

/** "Throw an acorn (acorns.throw)": what an action does, short, then its name. */
export function actionLabel(a) {
	const about = String(a?.about ?? "").split(/(?<=[.:;])\s/)[0].replace(/[.:;]$/, "");
	const short = about.length > 48 ? `${about.slice(0, 46).trimEnd()}…` : about;
	return short ? `${short} (${a.do})` : String(a?.do ?? "");
}

/** The Fields box's starting text for an action: its needed fields, each with what it takes. */
export function fieldsTemplate(fields) {
	const out = {};
	for (const [name, about] of Object.entries(fields ?? {})) {
		const text = String(about ?? "");
		if (!text.startsWith("?")) out[name] = text; // optional ones are left out
	}
	return Object.keys(out).length ? JSON.stringify(out) : "";
}

/** One line under the Fields box: what the action takes. */
export function fieldsHint(fields) {
	const parts = Object.entries(fields ?? {}).map(([name, about]) => (String(about).startsWith("?") ? `${name} (optional)` : name));
	return parts.length ? `Takes: ${parts.join(", ")}` : "Takes nothing: leave Fields empty";
}
