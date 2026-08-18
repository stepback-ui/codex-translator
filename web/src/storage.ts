import type { Language, SourceLanguage } from "./types";

const HISTORY_KEY = "cijing:history:v1";
const FAVORITES_KEY = "cijing:favorites:v1";

export interface HistoryItem {
  id: string;
  text: string;
  translatedText: string;
  source: SourceLanguage;
  target: Language;
  createdAt: string;
}

export type FavoriteItem =
  | {
      id: string;
      type: "translation";
      label: string;
      detail: string;
      text: string;
      translatedText: string;
      source: SourceLanguage;
      target: Language;
      createdAt: string;
    }
  | {
      id: string;
      type: "word";
      label: string;
      detail: string;
      word: string;
      createdAt: string;
    };

function readArray<T>(key: string): T[] {
  try {
    const value = localStorage.getItem(key);
    if (!value) return [];
    const parsed: unknown = JSON.parse(value);
    return Array.isArray(parsed) ? (parsed as T[]) : [];
  } catch {
    return [];
  }
}

function writeArray<T>(key: string, value: T[]): T[] {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return value;
  } catch {
    return readArray<T>(key);
  }
}

export function getHistory(): HistoryItem[] {
  return readArray<HistoryItem>(HISTORY_KEY);
}

export function addHistory(item: HistoryItem): HistoryItem[] {
  const duplicateKey = `${item.text}\u0000${item.target}`;
  const next = [
    item,
    ...getHistory().filter((current) => `${current.text}\u0000${current.target}` !== duplicateKey),
  ].slice(0, 50);
  return writeArray(HISTORY_KEY, next);
}

export function removeHistory(id: string): HistoryItem[] {
  return writeArray(
    HISTORY_KEY,
    getHistory().filter((item) => item.id !== id),
  );
}

export function clearHistory(): HistoryItem[] {
  try {
    localStorage.removeItem(HISTORY_KEY);
    return [];
  } catch {
    return getHistory();
  }
}

export function getFavorites(): FavoriteItem[] {
  return readArray<FavoriteItem>(FAVORITES_KEY);
}

export function addFavorite(item: FavoriteItem): FavoriteItem[] {
  const next = [item, ...getFavorites().filter((current) => current.id !== item.id)].slice(0, 200);
  return writeArray(FAVORITES_KEY, next);
}

export function removeFavorite(id: string): FavoriteItem[] {
  return writeArray(
    FAVORITES_KEY,
    getFavorites().filter((item) => item.id !== id),
  );
}

export function clearFavorites(): FavoriteItem[] {
  try {
    localStorage.removeItem(FAVORITES_KEY);
    return [];
  } catch {
    return getFavorites();
  }
}

export function makeId(prefix: string, value: string): string {
  let hash = 2166136261;
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return `${prefix}:${(hash >>> 0).toString(36)}`;
}
