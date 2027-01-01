/**
 * Crash-proof browser localStorage helpers with automatic cache eviction
 * on QuotaExceededError and graceful fallback when storage is blocked.
 */

export const EXPENDABLE_STORAGE_KEYS: readonly string[] = [
  'clockenstein_weather_cache_v1',
];

function getBrowserStorage(): Storage | null {
  try {
    if (typeof window === 'undefined' || !window.localStorage) {
      return null;
    }
    return window.localStorage;
  } catch {
    return null;
  }
}

export function isQuotaExceededError(err: unknown): boolean {
  if (!err || typeof err !== 'object') return false;
  const e = err as { name?: unknown; code?: unknown };
  return (
    e.name === 'QuotaExceededError' ||
    e.name === 'NS_ERROR_DOM_QUOTA_REACHED' ||
    e.code === 22 ||
    e.code === 1014
  );
}

export function safeGetStorage(key: string): string | null {
  const storage = getBrowserStorage();
  if (!storage) return null;
  try {
    return storage.getItem(key);
  } catch {
    return null;
  }
}

export function safeRemoveStorage(key: string): boolean {
  const storage = getBrowserStorage();
  if (!storage) return false;
  try {
    storage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}

export function safeSetStorage(
  key: string,
  value: string,
  expendableKeys: readonly string[] = EXPENDABLE_STORAGE_KEYS
): boolean {
  const storage = getBrowserStorage();
  if (!storage) return false;
  try {
    storage.setItem(key, value);
    return true;
  } catch (err) {
    if (!isQuotaExceededError(err) || expendableKeys.includes(key)) {
      return false;
    }
    // Free expendable cache keys (e.g. weather cache) and retry once.
    let evicted = false;
    for (const cacheKey of expendableKeys) {
      if (cacheKey === key) continue;
      try {
        if (storage.getItem(cacheKey) !== null) {
          storage.removeItem(cacheKey);
          evicted = true;
        }
      } catch {
        // Ignore eviction errors and continue trying remaining keys.
      }
    }
    if (!evicted) {
      return false;
    }
    try {
      storage.setItem(key, value);
      return true;
    } catch {
      return false;
    }
  }
}

export function safeLoadJson<T>(key: string, fallback: () => T): T {
  const raw = safeGetStorage(key);
  if (!raw) return fallback();
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback();
  }
}

export function safeSaveJson(
  key: string,
  value: unknown,
  expendableKeys: readonly string[] = EXPENDABLE_STORAGE_KEYS
): boolean {
  let serialized: string;
  try {
    serialized = JSON.stringify(value);
  } catch {
    return false;
  }
  return safeSetStorage(key, serialized, expendableKeys);
}
