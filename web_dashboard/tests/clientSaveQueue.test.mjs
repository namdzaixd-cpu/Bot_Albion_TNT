import assert from "node:assert/strict";
import test from "node:test";
import { enqueueSave, loadAfterSaves } from "../src/lib/clientSaveQueue.ts";
import { fetchAllRows } from "../src/lib/fetchAllRows.ts";

const tick = () => new Promise((resolve) => setTimeout(resolve, 10));

test("saves run strictly one after another and a failed save does not block the next", async () => {
  const log = [];
  const first = enqueueSave(async () => { log.push("a-start"); await tick(); log.push("a-end"); throw new Error("boom"); });
  const second = enqueueSave(async () => { log.push("b-start"); await tick(); log.push("b-end"); });
  await first.catch(() => undefined);
  await second;
  assert.deepEqual(log, ["a-start", "a-end", "b-start", "b-end"]);
});

test("a read started after a save waits for it and sees the saved value", async () => {
  let stored = "old";
  const save = enqueueSave(async () => { await tick(); await tick(); stored = "new"; });
  const value = await loadAfterSaves(async () => stored);
  assert.equal(value, "new");
  await save;
});

test("a save queued while a read is in flight discards that read and re-reads after it", async () => {
  let stored = "old";
  let reads = 0;
  const value = await loadAfterSaves(async () => {
    reads += 1;
    const seen = stored;
    if (reads === 1) enqueueSave(async () => { await tick(); stored = "new"; });
    await tick();
    return seen;
  });
  assert.equal(value, "new");
  assert.equal(reads, 2);
});

// Fake PostgREST: honors .range() but caps every response at 1000 rows like the real max-rows setting.
function fakeTable(rows, { failOnCall, mutateOnCall } = {}) {
  let calls = 0;
  return (from, to) => {
    calls += 1;
    if (calls === failOnCall) return Promise.resolve({ data: null, error: { message: "down" }, count: null });
    if (calls === mutateOnCall) rows = rows.slice(1);
    const slice = rows.slice(from, Math.min(to, from + 999) + 1);
    return Promise.resolve({ data: slice, error: null, count: rows.length });
  };
}
const makeRows = (n) => Array.from({ length: n }, (_, i) => ({ user_id: `u${String(i).padStart(5, "0")}`, silver_pieces: n - i }));

test("fetchAllRows returns every row beyond the 1000-row cap, in order, so totals are exact", async () => {
  const rows = makeRows(2503);
  const got = await fetchAllRows(fakeTable(rows));
  assert.equal(got.length, 2503);
  assert.deepEqual(got, rows);
  assert.equal(got.reduce((sum, r) => sum + r.silver_pieces, 0), rows.reduce((sum, r) => sum + r.silver_pieces, 0));
});

test("fetchAllRows fails instead of returning a partial list when a later page errors", async () => {
  await assert.rejects(fetchAllRows(fakeTable(makeRows(2500), { failOnCall: 2 })));
});

test("fetchAllRows fails when rows change between pages", async () => {
  await assert.rejects(fetchAllRows(fakeTable(makeRows(2500), { mutateOnCall: 2 })));
});

test("fetchAllRows handles an empty table", async () => {
  assert.deepEqual(await fetchAllRows(fakeTable([])), []);
});
