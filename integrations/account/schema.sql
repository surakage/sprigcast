-- SprigCast accounts (optional). Everything personal is sealed with the account's own key (seal.js); the database
-- alone can't be read. Made with "npx wrangler d1 create sprigcast-account"; tables with:
--   npx wrangler d1 execute sprigcast-account --remote --file schema.sql
CREATE TABLE IF NOT EXISTS accounts (
  id TEXT PRIMARY KEY,            -- random, 22 letters
  created INTEGER NOT NULL,       -- unix seconds
  wrapped BLOB NOT NULL,          -- the account's key, sealed with DATA_KEY
  profile BLOB NOT NULL,          -- sealed {name, pic: "none" | "upload" | <link id>}
  gen INTEGER NOT NULL DEFAULT 0, -- raised to end every session
  totp BLOB,                      -- sealed {secret, on, fails, locked_until}, or NULL
  totp_step INTEGER NOT NULL DEFAULT -1, -- the last two-step code step used (a code works once)
  seen_day INTEGER NOT NULL DEFAULT 0,   -- the last day the account was used; unused for 2 years = deleted
  delete_at INTEGER NOT NULL DEFAULT 0   -- a delete asked for from a device without a recent sign-in: runs then
);
CREATE INDEX IF NOT EXISTS accounts_seen ON accounts (seen_day);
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
-- Three fixed slots per account, so there can never be more than three rows, however many uploads race.
CREATE TABLE IF NOT EXISTS backups (
  account TEXT NOT NULL,
  slot INTEGER NOT NULL CHECK (slot BETWEEN 0 AND 2),
  made INTEGER NOT NULL,           -- unix milliseconds, also its id
  size INTEGER NOT NULL,
  label BLOB NOT NULL,             -- sealed {label, blooms, plugins}: the computer's name the app sent + counts
  data BLOB NOT NULL,              -- sealed backup file (the app gzips it first)
  PRIMARY KEY (account, slot)
);
-- Recovery codes, kept only as HMACs. Using one signs in and spends it.
CREATE TABLE IF NOT EXISTS recovery (
  hash TEXT PRIMARY KEY,
  account TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS recovery_account ON recovery (account);
-- Signed-in devices (the device list). One row per session; the session's sid names it. kind = sealed
-- {kind}: android, iphone, ipad, windows, mac, linux or unknown (never a model or the name the owner gave it).
-- ended = 1 when it was signed out from another device (the kind is emptied then), so that device can clear its own
-- sign-ins; that bare row goes 30 days after it was last used.
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  account TEXT NOT NULL,
  kind BLOB NOT NULL,
  made INTEGER NOT NULL,
  seen_day INTEGER NOT NULL,
  ended INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS sessions_account ON sessions (account);
-- the hourly job's lookups (Cypress, 2027-01-01): no full scans as accounts grow
CREATE INDEX IF NOT EXISTS sessions_made ON sessions (made);
CREATE INDEX IF NOT EXISTS sessions_ended ON sessions (ended, seen_day);
CREATE INDEX IF NOT EXISTS accounts_delete_at ON accounts (delete_at) WHERE delete_at > 0;
-- Sign In a Phone: a one-time code the signed-in PC shows, for 5 minutes. hash = HMAC of the code; claim = HMAC of
-- the secret the phone got when it used the code. The PC answers Allow or Deny before the phone gets a session.
-- kind is the device kind the phone said (shown on the PC's question). A row lives minutes, then goes.
CREATE TABLE IF NOT EXISTS phone_codes (
  hash TEXT PRIMARY KEY,
  id TEXT NOT NULL UNIQUE,
  account TEXT NOT NULL,
  expires INTEGER NOT NULL,
  state TEXT NOT NULL,             -- waiting, asking, allowed, denied
  kind TEXT NOT NULL DEFAULT '',
  claim TEXT NOT NULL DEFAULT '',
  sid TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS phone_codes_account ON phone_codes (account);
CREATE INDEX IF NOT EXISTS phone_codes_claim ON phone_codes (claim);
CREATE INDEX IF NOT EXISTS phone_codes_expires ON phone_codes (expires);
-- The phone app's own setup (one per account, at most 64 KB gzip), apart from the PC's three garden backups.
CREATE TABLE IF NOT EXISTS phone_backups (
  account TEXT PRIMARY KEY,
  made INTEGER NOT NULL,
  size INTEGER NOT NULL,
  label BLOB NOT NULL,             -- sealed {label}: the device kind the app sent
  data BLOB NOT NULL               -- sealed backup file
);
-- The streamer's own chat channel names, so the signed-in phone can show their chat away from home (2027-01-01).
-- data = sealed {twitch, kick, youtube, live}; at = when the PC last sent it. The YouTube channel counts as YouTube
-- data: the daily job drops rows not updated in 30 days (API policy III.E.4).
CREATE TABLE IF NOT EXISTS chat_names (
  account TEXT PRIMARY KEY,
  at INTEGER NOT NULL,
  data BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_names_at ON chat_names (at);
