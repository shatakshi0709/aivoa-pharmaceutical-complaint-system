import '@testing-library/jest-dom/vitest';

// Node 22+ ships an experimental built-in `localStorage` global that, in this
// environment, is defined but non-functional without a `--localstorage-file`
// path (every method throws "is not a function"). It shadows jsdom's working
// implementation, so tests touching localStorage need a real in-memory stand-in.
class MemoryStorage {
  constructor() {
    this.store = new Map();
  }
  getItem(key) {
    return this.store.has(key) ? this.store.get(key) : null;
  }
  setItem(key, value) {
    this.store.set(key, String(value));
  }
  removeItem(key) {
    this.store.delete(key);
  }
  clear() {
    this.store.clear();
  }
  key(index) {
    return Array.from(this.store.keys())[index] ?? null;
  }
  get length() {
    return this.store.size;
  }
}

Object.defineProperty(globalThis, 'localStorage', {
  value: new MemoryStorage(),
  writable: true,
  configurable: true,
});
