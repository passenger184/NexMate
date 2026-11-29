import { afterEach, beforeEach, vi } from "vitest";
import { resetChatStoreForTests } from "../src/services/chatStore";

beforeEach(() => {
  resetChatStoreForTests();
  localStorage.clear();
  document.body.innerHTML = "";
  window.history.replaceState({}, "", "/app");
});

afterEach(() => {
  resetChatStoreForTests();
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

Object.defineProperty(window, "matchMedia", {
  writable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })),
});

Object.defineProperty(window, "ResizeObserver", {
  writable: true,
  value: ResizeObserverStub,
});

// Deterministic viewport for the 420..innerHeight-24 drawer clamp.
Object.defineProperty(window, "innerHeight", {
  configurable: true,
  writable: true,
  value: 900,
});

// rAF as a macrotask so a settle() also flushes a batched delta without
// waiting 16ms of visual frame time.
Object.defineProperty(window, "requestAnimationFrame", {
  configurable: true,
  writable: true,
  value: (callback: FrameRequestCallback): number =>
    setTimeout(() => callback(performance.now()), 0) as unknown as number,
});
Object.defineProperty(window, "cancelAnimationFrame", {
  configurable: true,
  writable: true,
  value: (id: number): void => clearTimeout(id),
});

// jsdom does not implement confirm().
Object.defineProperty(window, "confirm", {
  configurable: true,
  writable: true,
  value: vi.fn(() => true),
});

if (!navigator.clipboard) {
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText: vi.fn().mockResolvedValue(undefined) },
  });
}
