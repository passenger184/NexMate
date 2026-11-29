export const STORAGE_KEYS = {
  conversation: "copilot.conversation",
  mode: "copilot.mode",
  theme: "copilot.theme",
  width: "copilot.width",
  height: "copilot.height",
  pinned: "copilot.pinned",
  scroll: "copilot.scroll",
} as const;

export const SCROLL_STORE_MAX = 20;

export function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* private mode */
  }
}

export function remove(key: string): void {
  try {
    localStorage.removeItem(key);
  } catch {
    /* private mode */
  }
}

export function readScrollStore(): Record<string, number> {
  try {
    const parsed = JSON.parse(read(STORAGE_KEYS.scroll) || "{}");
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

export function rememberScroll(conversationId: string | null, top: number): void {
  if (!conversationId) return;
  const store = readScrollStore();
  const ids = Object.keys(store);
  if (ids.length >= SCROLL_STORE_MAX && !(conversationId in store)) {
    delete store[ids[0]];
  }
  store[conversationId] = top;
  write(STORAGE_KEYS.scroll, JSON.stringify(store));
}

export function restoreScroll(conversationId: string | null): number | null {
  if (!conversationId) return null;
  const store = readScrollStore();
  return typeof store[conversationId] === "number" ? store[conversationId] : null;
}
