-- One row per member and month: how many of each they used and what it cost (millionths of a dollar).
CREATE TABLE IF NOT EXISTS used (
  member TEXT NOT NULL,          -- Discord user id, from the pass
  month TEXT NOT NULL,           -- "2027-01"
  replies INTEGER NOT NULL DEFAULT 0,
  summaries INTEGER NOT NULL DEFAULT 0,
  notes INTEGER NOT NULL DEFAULT 0,
  cost INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (member, month)
) WITHOUT ROWID;                 -- (one write per change instead of two)
-- What everyone together cost each month: SPEND_CEILING_USD pauses SlothBloom AI when it's reached.
CREATE TABLE IF NOT EXISTS spent (
  month TEXT PRIMARY KEY,
  cost INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
