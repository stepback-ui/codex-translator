import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  addFavorite,
  addHistory,
  clearFavorites,
  clearHistory,
  getFavorites,
  getHistory,
  makeId,
} from "./storage";

describe("browser-local library", () => {
  beforeEach(() => localStorage.clear());

  it("deduplicates history and caps it at 50 entries", () => {
    for (let index = 0; index < 55; index += 1) {
      addHistory({
        id: `history:${index}`,
        text: `text ${index}`,
        translatedText: `译文 ${index}`,
        source: "auto",
        target: "zh",
        createdAt: new Date(2026, 0, index + 1).toISOString(),
      });
    }
    expect(getHistory()).toHaveLength(50);
    addHistory({
      id: "replacement",
      text: "text 54",
      translatedText: "替换译文",
      source: "auto",
      target: "zh",
      createdAt: new Date().toISOString(),
    });
    expect(getHistory()).toHaveLength(50);
    expect(getHistory()[0].translatedText).toBe("替换译文");
    expect(clearHistory()).toEqual([]);
  });

  it("stores favorites by stable ids", () => {
    const id = makeId("word", "unhappy");
    addFavorite({
      id,
      type: "word",
      label: "unhappy",
      detail: "不快乐的",
      word: "unhappy",
      createdAt: new Date().toISOString(),
    });
    expect(getFavorites()[0].id).toBe(id);
    expect(clearFavorites()).toEqual([]);
  });

  it("survives malformed or unavailable browser storage", () => {
    localStorage.setItem("cijing:history:v1", "{broken json");
    expect(getHistory()).toEqual([]);

    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("Quota exceeded", "QuotaExceededError");
    });
    expect(() => addHistory({
      id: "blocked",
      text: "hello",
      translatedText: "你好",
      source: "en",
      target: "zh",
      createdAt: new Date().toISOString(),
    })).not.toThrow();
    expect(setItem).toHaveBeenCalled();
    setItem.mockRestore();
  });
});
