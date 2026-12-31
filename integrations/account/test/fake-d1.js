// A small stand-in for Cloudflare D1 on Node's own SQLite, so the tests run the real SQL in schema.sql.
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

export function fakeD1() {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("../schema.sql", import.meta.url), "utf8"));
  // D1 can hand BLOBs back as plain arrays; do the same so the Worker copes with it
  const shape = (row) => {
    if (!row) return null;
    const out = {};
    for (const [key, value] of Object.entries(row)) out[key] = value instanceof Uint8Array ? [...value] : value;
    return out;
  };
  const statement = (sql, args = []) => ({
    bind: (...more) => statement(sql, more),
    first: async () => shape(db.prepare(sql).get(...args)),
    all: async () => ({ results: db.prepare(sql).all(...args).map(shape) }),
    run: async () => ({ meta: { changes: Number(db.prepare(sql).run(...args).changes), size_after: fake.sizeAfter } }),
    _run: () => db.prepare(sql).run(...args),
  });
  const fake = {
    sizeAfter: 1024,
    raw: db,
    prepare: (sql) => statement(sql),
    batch: async (statements) => {
      db.exec("BEGIN");
      try {
        const out = statements.map((one) => ({ meta: { changes: Number(one._run().changes) } }));
        db.exec("COMMIT");
        return out;
      } catch (error) {
        db.exec("ROLLBACK");
        throw error;
      }
    },
  };
  return fake;
}
