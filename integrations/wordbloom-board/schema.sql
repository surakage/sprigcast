-- Word Bloom's global board: each viewer's single best round, never summed, never reset.
CREATE TABLE IF NOT EXISTS best (
  key TEXT PRIMARY KEY,          -- "twitch:<user id>", "youtube:<channel id>", "kick:<user id>"
  name TEXT NOT NULL,            -- shown name at their best round
  place TEXT NOT NULL,           -- twitch / youtube / kick
  score INTEGER NOT NULL DEFAULT 0,
  at INTEGER NOT NULL DEFAULT 0, -- when that best round was (ms)
  hidden INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS best_top ON best (hidden, score DESC, at ASC);
-- When each channel last sent a round (one round per 20 seconds).
CREATE TABLE IF NOT EXISTS channels (
  channel TEXT PRIMARY KEY,
  last INTEGER NOT NULL
);
-- The Daily Bloom (the same letters on every stream that day, UTC): each viewer's best round of each day.
CREATE TABLE IF NOT EXISTS daily (
  day TEXT NOT NULL,             -- "2026-12-24"
  key TEXT NOT NULL,
  name TEXT NOT NULL,
  place TEXT NOT NULL,
  score INTEGER NOT NULL DEFAULT 0,
  at INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (day, key)
);
CREATE INDEX IF NOT EXISTS daily_top ON daily (day, score DESC, at ASC);
