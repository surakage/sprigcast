-- Once, on the live database, before deploying the phone accounts Worker:
--   npx wrangler d1 execute sprigcast-account --remote --file migrations/0002-phones.sql
--   npx wrangler d1 execute sprigcast-account --remote --file schema.sql   (adds the new tables)
ALTER TABLE accounts ADD COLUMN delete_at INTEGER NOT NULL DEFAULT 0;
