/** Shared jsdom + Vue Test Utils fixture for the ported legacy harness.
 *
 * `createFixture` mounts the real `App.vue` with the same surfaces the
 * legacy Node harness stubbed: localStorage, fetch, `frappe` boot/realtime,
 * a deterministic viewport and a fake clock-friendly rAF (see setup.ts).
 */
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { nextTick } from "vue";
import { vi } from "vitest";
import App from "../src/App.vue";
import { resetChatStoreForTests, useChatStore } from "../src/services/chatStore";
import type { FrappeRealtime } from "../src/lib/types";

export const API_PREFIX = "/api/method/erpnext_ai_copilot.api.";

export function apiUrl(method: string): string {
  return API_PREFIX + method;
}

export interface ResponseLike {
  ok: boolean;
  status: number;
  json: () => Promise<unknown>;
}

export type FetchImpl = (
  url: string,
  init: RequestInit,
) => Promise<ResponseLike> | Promise<never>;

export function jsonResp(
  body: unknown,
  ok = true,
  status = 200,
): Promise<ResponseLike> {
  return Promise.resolve({
    ok,
    status,
    json: () => Promise.resolve(body),
  });
}

export function deskResponse(
  conversationId: string | null,
  mode: "employee" | "developer" = "employee",
  answer = "Desk answer",
): Promise<ResponseLike> {
  return jsonResp({
    message: {
      answer,
      conversation_id: conversationId,
      mode,
      confidence: "high",
      route: "rag",
      sources: [],
      version_info: { status: "unavailable" },
    },
  });
}

export function routeBody(init: RequestInit | undefined): Record<string, unknown> {
  return init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
}

/** Desk router mirroring the legacy fixture's default endpoints. */
export function deskRouter(
  overrides: Record<string, FetchImpl> = {},
  starts = { count: 0 },
): FetchImpl {
  return (url, init) => {
    const method = url.startsWith(API_PREFIX) ? url.slice(API_PREFIX.length) : url;
    if (overrides[method]) return overrides[method](url, init);
    const body = routeBody(init);
    switch (method) {
      case "start_conversation":
        starts.count += 1;
        return jsonResp({
          message: { conversation_id: `NM-0000${starts.count}` },
        });
      case "get_conversation":
        return jsonResp({
          message: { conversation_id: body.conversation_id, turns: [] },
        });
      case "list_conversations":
        return jsonResp({ message: { conversations: [] } });
      case "reset_conversation":
        return jsonResp({ message: { reset: true } });
      case "get_model_configuration":
        return jsonResp({
          message: {
            allow_user_configs: false,
            providers: {},
            connections: [],
            active: null,
          },
        });
      case "ask":
        return deskResponse(
          typeof body.conversation_id === "string" ? body.conversation_id : null,
        );
      default:
        throw new Error("Unexpected Desk request: " + url);
    }
  };
}

export interface FixtureOptions {
  seed?: Record<string, string> | null;
  bootCapability?: "employee" | "developer";
  noRealtime?: boolean;
}

export interface Fixture {
  wrapper: VueWrapper;
  store: ReturnType<typeof useChatStore>;
  calls: Array<[string, RequestInit]>;
  realtimeHandlers: Record<string, Array<(data: unknown) => void>>;
  q<T extends Element = HTMLElement>(selector: string): T;
  qa<T extends Element = HTMLElement>(selector: string): T[];
  setFetch(fn: FetchImpl): void;
  emit(type: string, data: unknown): void;
  send(text: string): void;
  settle(ms?: number): Promise<void>;
  unmount(): void;
}

function appRoot(relative: string): string {
  for (const base of [process.cwd(), join(process.cwd(), "frappe_app")]) {
    const candidate = join(base, relative);
    if (existsSync(candidate)) return candidate;
  }
  throw new Error(`Source file not found: ${relative}`);
}

/** Read a served source file (path relative to the frappe_app directory). */
export function source(relative: string): string {
  return readFileSync(appRoot(relative), "utf8");
}

/** Concatenate every served source file under frontend/src. */
export function servedSources(): string {
  const files: string[] = [];
  const walk = (directory: string): void => {
    for (const entry of readdirSync(directory, { withFileTypes: true })) {
      const full = join(directory, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (/\.(css|ts|vue)$/.test(entry.name)) files.push(full);
    }
  };
  walk(appRoot("frontend/src"));
  return files.map((file) => readFileSync(file, "utf8")).join("\n");
}

export function must<T extends Element>(value: T | null, selector: string): T {
  if (!value) throw new Error(`Missing element: ${selector}`);
  return value;
}

export function setPath(path: string): void {
  window.history.replaceState({}, "", path);
}

export async function createFixture(
  preview: boolean,
  fetcher: FetchImpl,
  opts: FixtureOptions = {},
): Promise<Fixture> {
  resetChatStoreForTests();
  setPath(preview ? "/ui/preview.html" : "/app");
  localStorage.clear();
  for (const [key, value] of Object.entries(opts.seed || {})) {
    localStorage.setItem(key, String(value));
  }

  const calls: Array<[string, RequestInit]> = [];
  const realtimeHandlers: Record<string, Array<(data: unknown) => void>> = {};
  let respond = fetcher;
  const realtime: FrappeRealtime | undefined = opts.noRealtime
    ? undefined
    : {
        on(type, handler) {
          (realtimeHandlers[type] = realtimeHandlers[type] || []).push(handler);
        },
        off(type, handler) {
          const list = realtimeHandlers[type] || [];
          const index = list.indexOf(handler);
          if (index >= 0) list.splice(index, 1);
        },
      };

  const client = preview
    ? undefined
    : {
        csrf_token: "synthetic-csrf-token",
        boot: {
          copilot_settings: {
            api_base: "http://inference.invalid:8000",
            capability: opts.bootCapability || "employee",
          },
        },
        realtime,
      };

  vi.stubGlobal("fetch", (url: string, init: RequestInit) => {
    calls.push([url, init]);
    return respond(url, init);
  });
  if (client) {
    (window as Window & { frappe?: unknown }).frappe = client;
  } else {
    delete (window as Window & { frappe?: unknown }).frappe;
  }

  const wrapper = mount(App, { attachTo: document.body });
  const store = useChatStore();

  const q = <T extends Element = HTMLElement>(selector: string): T =>
    must(document.querySelector<T>(selector), selector);
  const qa = <T extends Element = HTMLElement>(selector: string): T[] =>
    Array.from(document.querySelectorAll<T>(selector));

  return {
    wrapper,
    store,
    calls,
    realtimeHandlers,
    q,
    qa,
    setFetch(fn) {
      respond = fn;
    },
    emit(type, data) {
      for (const handler of [...(realtimeHandlers[type] || [])]) handler(data);
    },
    send(text) {
      const input = q<HTMLTextAreaElement>("#cp-input");
      input.value = text;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      q<HTMLButtonElement>("#cp-send").click();
    },
    async settle(ms = 5) {
      if (ms) await new Promise((resolve) => setTimeout(resolve, ms));
      for (let round = 0; round < 8; round += 1) {
        await flushPromises();
        await nextTick();
      }
    },
    unmount() {
      wrapper.unmount();
      document.body.innerHTML = "";
    },
  };
}

/** Mount a component without App (cards, labels) in Desk scope. */
export function deskScope(): void {
  resetChatStoreForTests();
  setPath("/app");
  delete (window as Window & { frappe?: unknown }).frappe;
}
