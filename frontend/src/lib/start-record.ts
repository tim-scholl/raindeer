/*
 * What this browser has shown of Now's guided start (task 10.15): whether it saw a step still open,
 * and which steps it has shown as done. A step shown done for the first time gets its moment
 * (ADR-0032's brand moment), once. Step names only, nothing from the case file; cleared on sign-out.
 */

export type StartRecord = { open: boolean; done: string[] };

const KEY = "raindeer.start";

function isRecord(value: unknown): value is StartRecord {
  if (typeof value !== "object" || value === null) return false;
  const { open, done } = value as Record<string, unknown>;
  return (
    typeof open === "boolean" &&
    Array.isArray(done) &&
    done.every((step) => typeof step === "string")
  );
}

/** Null when nothing is stored, it can't be read, or storage isn't available. */
export function readStartRecord(): StartRecord | null {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? "null");
    return isRecord(value) ? value : null;
  } catch {
    return null;
  }
}

// Storage may be off or full (a private window): the start then works without its moments' memory.
export function writeStartRecord(record: StartRecord) {
  try {
    localStorage.setItem(KEY, JSON.stringify(record));
  } catch {
    // Not stored: the moments repeat on the next visit, nothing else changes.
  }
}

export function clearStartRecord() {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Nothing stored where storage isn't available.
  }
}
