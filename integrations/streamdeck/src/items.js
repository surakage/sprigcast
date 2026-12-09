// Show or hide keys: a bloom's own things, or a leaf inside one of its sprigs.

export const NEST = " › "; // "Sprig › Leaf" in a Show or hide key's Item

/** What a Show or hide key changes: {bloom, item}, or for "Sprig › Leaf" the leaf in its (innermost) sprig. */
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
