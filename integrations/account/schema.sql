-- SprigCast accounts (optional). Everything personal is sealed with the account's own key (seal.js); the database
-- alone can't be read. Made with "npx wrangler d1 create sprigcast-account"; tables with:
--   npx wrangler d1 execute sprigcast-account --remote --file schema.sql
CREATE TABLE IF NOT EXISTS accounts (
  id TEXT PRIMARY KEY,            -- random, 22 letters
  created INTEGER NOT NULL,       -- unix seconds
  wrapped BLOB NOT NULL,          -- the account's key, sealed with DATA_KEY
  profile BLOB NOT NULL,          -- sealed {name, pic: "none" | "upload" | <link id>}
  gen INTEGER NOT NULL DEFAULT 0, -- raised to end every session
  totp BLOB,                      -- sealed {secret, last, on}, or NULL
  seen_day INTEGER NOT NULL DEFAULT 0
);
-- One row per linked sign-in. lookup = HMAC of "place:id"; who = sealed {sub}; shown = sealed {name, pic}, wiped
-- when it hasn't been refreshed by a sign-in for 30 days (YouTube API policy III.E.4, kept the same for all).
CREATE TABLE IF NOT EXISTS links (
  lookup TEXT PRIMARY KEY,
  account TEXT NOT NULL,
  who BLOB NOT NULL,
  shown BLOB,
  linked INTEGER NOT NULL,
  refreshed INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS links_account ON links (account);
CREATE INDEX IF NOT EXISTS links_refreshed ON links (refreshed);
CREATE TABLE IF NOT EXISTS pictures (
  account TEXT PRIMARY KEY,
  ver INTEGER NOT NULL,
  size INTEGER NOT NULL,
  data BLOB NOT NULL               -- sealed {type} + picture bytes
);
CREATE TABLE IF NOT EXISTS backups (
  account TEXT NOT NULL,
  made INTEGER NOT NULL,           -- unix milliseconds, also its id
  size INTEGER NOT NULL,
  label BLOB NOT NULL,             -- sealed {label}: the computer's name the app sent
  data BLOB NOT NULL,              -- sealed backup file (the app gzips it first)
  PRIMARY KEY (account, made)
);
-- Recovery codes, kept only as HMACs. Using one signs in and spends it.
CREATE TABLE IF NOT EXISTS recovery (
  hash TEXT PRIMARY KEY,
  account TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS recovery_account ON recovery (account);
