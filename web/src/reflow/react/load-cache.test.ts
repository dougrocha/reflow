import { describe, expect, test } from "bun:test";
import { cachedLoad } from "./load-cache";

describe("cachedLoad", () => {
  test("concurrent asks share one load, and a success stays cached", async () => {
    const cache = new Map<number, Promise<string>>();
    let loads = 0;
    const load = async () => { loads++; return "layout"; };
    const [a, b] = [cachedLoad(cache, 1, load), cachedLoad(cache, 1, load)];
    expect(await a).toBe("layout");
    expect(await b).toBe("layout");
    expect(await cachedLoad(cache, 1, load)).toBe("layout");
    expect(loads).toBe(1);
  });
  test("a failed load is dropped, so the next ask tries again", async () => {
    const cache = new Map<number, Promise<string>>();
    await expect(cachedLoad(cache, 1, () => Promise.reject(new Error("503")))).rejects.toThrow("503");
    expect(cache.has(1)).toBe(false);
    expect(await cachedLoad(cache, 1, async () => "layout")).toBe("layout");
    expect(cache.has(1)).toBe(true);
  });
  test("a stale failure does not delete a newer entry", async () => {
    const cache = new Map<number, Promise<string>>();
    let fail!: (e: Error) => void;
    const old = cachedLoad(cache, 1, () => new Promise<string>((_, reject) => { fail = reject; }));
    old.catch(() => {});
    const newer = Promise.resolve("newer");
    cache.set(1, newer); // the key was reloaded while the old load was still out
    fail(new Error("late"));
    await old.catch(() => {});
    await Promise.resolve();
    expect(cache.get(1)).toBe(newer);
  });
});
