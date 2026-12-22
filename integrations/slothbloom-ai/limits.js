// What a member gets each month, what a question costs, and where spending stops.
// Money is whole millionths of a dollar ("micros"), so sums stay exact.

// The caps the $3 a month buys (a calendar month, UTC). notes = Chat Memory learning from chat.
export const LIMITS = { replies: 5000, summaries: 200, notes: 400 };

// words: the longest answer; seconds: how long Claude gets.
export const KINDS = {
  reply: { column: "replies", words: 60, seconds: 20 },
  summary: { column: "summaries", words: 220, seconds: 45 },
  notes: { column: "notes", words: 120, seconds: 45 },
};

// Claude Haiku 5.5, per million tokens, checked 2026-12-20: $0.10 in, $0.50 out, $0.01 cached in, $0.125 to cache.
const IN = 0.1;
const OUT = 0.5;
const CACHE_READ = 0.01;
const CACHE_WRITE = 0.125;

// One member's month never costs more than this, whatever they send ($1.50: twice a full month of normal use).
export const MEMBER_CEILING = 1_500_000;

export function costOf(usage) {
  const n = (value) => (Number.isFinite(value) && value > 0 ? value : 0);
  return Math.ceil(
    n(usage?.input_tokens) * IN + n(usage?.output_tokens) * OUT +
      n(usage?.cache_read_input_tokens) * CACHE_READ + n(usage?.cache_creation_input_tokens) * CACHE_WRITE,
  );
}

// The most a question could have cost when no answer came back to say (2 characters a token is on the high side).
export function guessCost(characters, tokens) {
  return costOf({ input_tokens: characters / 2, output_tokens: tokens });
}

// The month's ceiling for everyone together. A missing or broken setting means 0: paused, never unlimited.
export function ceilingOf(dollars) {
  const value = Number(dollars);
  return Number.isFinite(value) && value > 0 ? Math.floor(value * 1_000_000) : 0;
}

export function monthOf(now) {
  return now.toISOString().slice(0, 7);
}

// When the counts start over: the first of next month, unix seconds.
export function renewsAt(now) {
  return Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 1) / 1000;
}

export function leftOf(row) {
  return Object.fromEntries(Object.entries(LIMITS).map(([name, most]) => [name, Math.max(0, most - (row?.[name] || 0))]));
}
