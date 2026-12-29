/**
 * Class audio kept in the browser until it reaches the server.
 *
 * Each second of sound is stored once, under its own number. Storing the whole recording
 * again every second would write gigabytes during one lesson.
 */
const DB_NAME = "interactiq-recordings";
const STORE = "parts";

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 2);
    request.onupgradeneeded = () => {
      const db = request.result;
      for (const name of Array.from(db.objectStoreNames)) db.deleteObjectStore(name);
      db.createObjectStore(STORE);
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await openDb();
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const request = work(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(request.result);
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

const allParts = (sessionId: string) => IDBKeyRange.bound([sessionId, 0], [sessionId, Infinity]);

/** Store the newest part of a recording. Earlier parts are already stored. */
export async function saveChunks(sessionId: string, chunks: Blob[]): Promise<void> {
  if (chunks.length === 0) return;
  await run("readwrite", (store) => store.put(chunks[chunks.length - 1], [sessionId, chunks.length - 1]));
}

export function loadChunks(sessionId: string): Promise<Blob[]> {
  return run("readonly", (store) => store.getAll(allParts(sessionId)) as IDBRequest<Blob[]>);
}

export async function clearChunks(sessionId: string): Promise<void> {
  await run("readwrite", (store) => store.delete(allParts(sessionId)));
}

/** Remove every recording from this browser, for example when a teacher signs out of a shared computer. */
export async function clearAllChunks(): Promise<void> {
  await run("readwrite", (store) => store.clear());
}

const ACTIVE_KEY = "interactiq.activeSession";

export interface ActiveSessionMemory {
  sessionId: string;
  title: string;
  phase: "recording" | "finalizing" | "processing";
}

export function rememberActive(memory: ActiveSessionMemory): void {
  localStorage.setItem(ACTIVE_KEY, JSON.stringify(memory));
}

export function readActive(): ActiveSessionMemory | null {
  const raw = localStorage.getItem(ACTIVE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as ActiveSessionMemory;
  } catch {
    return null;
  }
}

export function clearActive(): void {
  localStorage.removeItem(ACTIVE_KEY);
}
