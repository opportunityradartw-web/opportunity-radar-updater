const kinds = new Set(["工程類", "財物類", "勞務類"]);
const key = "opportunity-radar.taichung-plan.v1";

export function validatePlan(raw, now = Date.now()) {
  if (typeof raw !== "string" || new TextEncoder().encode(raw).length > 900000) throw Error("SIZE");
  const value = JSON.parse(raw);
  const stamp = value?.observedAt;
  if (typeof stamp !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+08:00$/.test(stamp)) throw Error("TIME");
  const time = Date.parse(stamp);
  if (!Number.isFinite(time) || new Date(time + 8 * 3600000).toISOString().slice(0, 19) !== stamp.slice(0, 19)) throw Error("TIME");
  if (value?.schema !== "or-taichung-plan-v1" || !Number.isFinite(now) || time > now
      || typeof value.sha256 !== "string" || !/^[a-f0-9]{64}$/.test(value.sha256)
      || !Array.isArray(value.rows) || !value.rows.length || value.rows.length > 1000) throw Error("SCHEMA");
  const ids = new Set();
  for (const row of value.rows) {
    if (typeof row?.number !== "string" || !/^\d{1,12}$/.test(row.number) || ids.has(row.number)
        || typeof row.title !== "string" || !row.title.trim() || [...row.title].length > 500 || /[\p{C}]/u.test(row.title)
        || !kinds.has(row.kind) || !Array.isArray(row.months) || new Set(row.months).size !== row.months.length
        || !row.months.every(month => Number.isInteger(month) && month >= 1 && month <= 12)) throw Error("ROW");
    ids.add(row.number);
  }
  return value;
}

export function stalePlan(snapshot, now = Date.now()) {
  return now - Date.parse(snapshot.observedAt) >= 48 * 3600000;
}

function canReplace(next, old) {
  if (!old) return true;
  if (next.rows.length < old.rows.length) return false;
  const n = Date.parse(next.observedAt), o = Date.parse(old.observedAt);
  return n > o || (n === o && JSON.stringify(next) === JSON.stringify(old));
}

export function createPlanLoader({ read, storage, clock = Date.now }) {
  let current = null, inFlight = null;
  function restore() {
    try {
      const next = validatePlan(storage?.getItem(key), clock());
      if (canReplace(next, current)) current = next;
    } catch { /* Ignore invalid or unavailable storage. */ }
  }
  async function run() {
    restore();
    try {
      const raw = await read();
      const next = validatePlan(raw, clock());
      restore();
      if (!canReplace(next, current)) throw Error("ROLLBACK");
      current = next;
      try { storage?.setItem(key, raw); } catch { /* Retain session copy. */ }
      return { snapshot: current, problem: null };
    } catch {
      return { snapshot: current, problem: current ? "last-good" : "unavailable" };
    }
  }
  return { load() {
    if (!inFlight) inFlight = run().finally(() => { inFlight = null; });
    return inFlight;
  } };
}
