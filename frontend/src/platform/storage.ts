// Web storage. In Expo, replace with AsyncStorage and expo-file-system.
import Dexie from 'dexie';
import type { PersistStorage } from 'zustand/middleware';
export function createStorage<T>(): PersistStorage<T> {
  const db = new Dexie('readaloud'); db.version(1).stores({ kv: '' });
  return { getItem: async k => (await db.table('kv').get(k)) ?? null, setItem: async (k, v) => { await db.table('kv').put(v, k); }, removeItem: async k => { await db.table('kv').delete(k); } };
}
