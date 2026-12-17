/**
 * The load for `key`, started once and shared by every caller while it is cached. A load that
 * fails (a rejected promise) is dropped, so the next call tries again; one that succeeds stays.
 * A failure only drops its own entry: by then the key may hold a newer load.
 */
export function cachedLoad<K, V>(cache: Map<K, Promise<V>>, key: K, load: () => Promise<V>): Promise<V> {
  const cached = cache.get(key);
  if (cached) return cached;
  const pending = load();
  cache.set(key, pending);
  pending.catch(() => { if (cache.get(key) === pending) cache.delete(key); });
  return pending;
}
