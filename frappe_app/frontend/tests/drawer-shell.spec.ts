import { flushPromises, mount } from "@vue/test-utils";
import { createApp, nextTick } from "vue";
import { describe, expect, it, vi } from "vitest";
import App from "../src/App.vue";
import {
  clampDrawerHeight,
  clampDrawerWidth,
} from "../src/lib/geometry";
import {
  DEFAULT_UI_ERROR,
  installAppErrorHandler,
} from "../src/lib/uiErrors";
import { useChatStore } from "../src/services/chatStore";
import type { ChatMessage } from "../src/lib/types";
import {
  apiUrl,
  createFixture,
  deskRouter,
  jsonResp,
  setPath,
  source,
  type FetchImpl,
} from "./harness";

const css = source("frontend/src/styles/copilot.css");

async function deskFixture(
  router: FetchImpl = deskRouter(),
  seed: Record<string, string> | null = null,
  bootCapability: "employee" | "developer" = "employee",
) {
  const fx = await createFixture(false, router, { seed, bootCapability });
  await fx.settle(30);
  return fx;
}

function outsideClick(): void {
  const target = document.createElement("div");
  document.body.appendChild(target);
  target.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true }));
}

function altSlash(): void {
  document.dispatchEvent(
    new KeyboardEvent("keydown", {
      key: "/",
      code: "Slash",
      altKey: true,
      bubbles: true,
      cancelable: true,
    }),
  );
}

describe("Desk drawer shell", () => {
  it("Desk auto-starts an owned conversation on load", async () => {
    const fx = await deskFixture();
    expect(fx.store.state.conversationId).toBe("NM-00001");
    expect(localStorage.getItem("copilot.conversation")).toBe("NM-00001");
    expect(fx.calls.some(([url]) => url === apiUrl("start_conversation"))).toBe(
      true,
    );
    fx.unmount();
  });

  it("Desk opens from the persistent floating launcher (floating toggle absent)", async () => {
    const fx = await deskFixture();
    const entry = fx.q("#cp-entry");
    expect(entry).not.toBeNull();
    expect(document.querySelector("#cp-toggle")).toBeNull();
    expect(entry.getAttribute("aria-label")).toBe("Open NexMate assistant");
    expect(entry.classList.contains("cp-launcher")).toBe(true);
    fx.unmount();
  });

  it("Desk launcher is visible while the drawer is closed", async () => {
    const fx = await deskFixture();
    expect(fx.q<HTMLElement>("#cp-entry").style.display).toBe("inline-flex");
    fx.unmount();
  });

  it("Desk entry opens the drawer", async () => {
    const fx = await deskFixture();
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    expect(fx.q("#cp-panel").classList.contains("cp-open")).toBe(true);
    fx.unmount();
  });

  it("Desk launcher hides while the drawer is open", async () => {
    const fx = await deskFixture();
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    expect(fx.q<HTMLElement>("#cp-entry").style.display).toBe("none");
    fx.unmount();
  });

  it("Desk closed drawer is inert so Tab cannot enter it", async () => {
    const fx = await deskFixture();
    const panel = fx.q<HTMLElement>("#cp-panel");
    expect(panel.inert).toBe(true);
    expect(panel.getAttribute("aria-hidden")).toBe("true");
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    expect(panel.inert).toBe(false);
    expect(panel.getAttribute("aria-hidden")).toBe("false");
    fx.unmount();
  });

  it("Desk header has history, expand, theme, settings and close actions", async () => {
    const fx = await deskFixture();
    for (const selector of [
      "#cp-history-btn",
      "#cp-expand",
      "#cp-theme",
      "#cp-settings-btn",
      "#cp-close",
    ]) {
      expect(fx.q(selector)).not.toBeNull();
    }
    // The overflow menu is gone; New chat lives in the composer row.
    // (fx.q() throws on a missing element, so absence is checked directly.)
    expect(document.querySelector("#cp-more-btn")).toBeNull();
    expect(document.querySelector("#cp-more")).toBeNull();
    expect(document.querySelector("#cp-header #cp-fresh")).toBeNull();
    expect(fx.q("#cp-composer #cp-fresh")).not.toBeNull();
    fx.unmount();
  });

  it("Desk expand toggles the expanded drawer and a width drag collapses it", async () => {
    const fx = await deskFixture();
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    const panel = fx.q<HTMLElement>("#cp-panel");
    expect(panel.classList.contains("cp-expanded")).toBe(false);
    expect(panel.style.width).toBe("440px");
    fx.q<HTMLButtonElement>("#cp-expand").click();
    await fx.settle();
    // Inline width is released so the .cp-expanded class rule takes over.
    expect(panel.classList.contains("cp-expanded")).toBe(true);
    expect(panel.style.width).toBe("");
    expect(
      fx.q<HTMLButtonElement>("#cp-expand").getAttribute("title"),
    ).toBe("Restore width");
    fx.q<HTMLButtonElement>("#cp-expand").click();
    await fx.settle();
    expect(panel.classList.contains("cp-expanded")).toBe(false);
    expect(panel.style.width).toBe("440px");
    fx.q<HTMLButtonElement>("#cp-expand").click();
    await fx.settle();
    fx.store.setWidth(500);
    await fx.settle();
    expect(panel.classList.contains("cp-expanded")).toBe(false);
    expect(panel.style.width).toBe("500px");
    fx.unmount();
  });

  it("Desk pinned state is visually distinct from unpinned", async () => {
    const fx = await deskFixture();
    const pin = fx.q<HTMLButtonElement>("#cp-pin");
    expect(pin.classList.contains("cp-pinned")).toBe(false);
    pin.click();
    await fx.settle();
    const pinned = fx.q<HTMLElement>("#cp-pin");
    expect(pinned.classList.contains("cp-pinned")).toBe(true);
    expect(pinned.getAttribute("aria-pressed")).toBe("true");
    expect(pinned.getAttribute("aria-label")).toBe(
      "Unpin (click outside minimizes)",
    );
    // CSS source: the pinned chip is accent-filled with an accent ring.
    expect(css).toContain(".cp-pinbtn.cp-pinned");
    expect(css).toContain("background: var(--nx-accent-soft)");
    expect(css).toContain("inset 0 0 0 1px var(--nx-accent)");
    fx.unmount();
  });

  it("Desk theme toggle switches NexMate theme only and persists", async () => {
    const fx = await deskFixture();
    const before = localStorage.getItem("copilot.theme") || "light";
    fx.q<HTMLButtonElement>("#cp-theme").click();
    await fx.settle();
    const after = before === "dark" ? "light" : "dark";
    expect(localStorage.getItem("copilot.theme")).toBe(after);
    expect(fx.q("#cp-root").dataset.nxTheme).toBe(after);
    expect(fx.q("#cp-root").getAttribute("data-nx-theme")).toBe(after);
    fx.unmount();
  });

  it("Desk drawer floats bottom-anchored and below the Frappe modal layer", async () => {
    const fx = await deskFixture();
    expect(fx.q("#cp-panel")).not.toBeNull();
    expect(css).toContain("top: auto; right: 12px; bottom: 12px; z-index: 1040");
    expect(css).toContain("height: calc(100vh - 24px)");
    fx.unmount();
  });

  it("Desk resize clamps to 360-560 via clampDrawerWidth", () => {
    expect(typeof clampDrawerWidth).toBe("function");
    expect(clampDrawerWidth(300)).toBe(360);
    expect(clampDrawerWidth(700)).toBe(560);
    expect(clampDrawerWidth(450)).toBe(450);
  });

  it("Desk drawer height clamps to 420..viewport-24 via clampDrawerHeight", () => {
    expect(typeof clampDrawerHeight).toBe("function");
    expect(clampDrawerHeight(100)).toBe(420);
    expect(clampDrawerHeight(900)).toBe(876);
    expect(clampDrawerHeight(NaN)).toBeNull();
  });

  it("Desk vertical resize handles exist; height persists in copilot.height", async () => {
    const fx = await deskFixture();
    expect(fx.q("#cp-resize-top")).not.toBeNull();
    expect(fx.q("#cp-resize-corner")).not.toBeNull();
    expect(css).toContain("cursor: ns-resize");
    expect(css).toContain("cursor: nwse-resize");
    expect(source("frontend/src/lib/storage.ts")).toContain(
      '"copilot.height"',
    );
    fx.unmount();
  });

  it("Desk restores the persisted drawer height at boot", async () => {
    const fx = await deskFixture(deskRouter(), { "copilot.height": "500" });
    expect(fx.q<HTMLElement>("#cp-panel").style.height).toBe("500px");
    fx.unmount();
  });

  it("Desk clamps an out-of-bounds stored height to viewport-24", async () => {
    const fx = await deskFixture(deskRouter(), { "copilot.height": "99999" });
    expect(fx.q<HTMLElement>("#cp-panel").style.height).toBe("876px");
    fx.unmount();
  });

  it("Desk pin defaults to unpinned and persists once toggled", async () => {
    const fx = await deskFixture();
    const pin = fx.q<HTMLButtonElement>("#cp-pin");
    expect(pin.getAttribute("aria-pressed")).toBe("false");
    expect(localStorage.getItem("copilot.pinned")).toBeNull();
    fx.unmount();
  });

  it("Desk pin toggles to pinned and persists", async () => {
    const fx = await deskFixture();
    const pin = fx.q<HTMLButtonElement>("#cp-pin");
    pin.click();
    await fx.settle();
    expect(fx.q("#cp-pin").getAttribute("aria-pressed")).toBe("true");
    expect(localStorage.getItem("copilot.pinned")).toBe("1");
    fx.unmount();
  });

  it("Desk pinned drawer ignores outside clicks", async () => {
    const fx = await deskFixture();
    fx.q<HTMLButtonElement>("#cp-pin").click();
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    outsideClick();
    await fx.settle();
    expect(fx.q("#cp-panel").classList.contains("cp-open")).toBe(true);
    fx.unmount();
  });

  it("Desk unpinned drawer minimizes on outside click, state intact", async () => {
    const fx = await deskFixture();
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    const conversation = fx.store.state.conversationId;
    const messages = fx.q("#cp-messages").innerHTML;
    outsideClick();
    await fx.settle();
    expect(fx.q("#cp-panel").classList.contains("cp-closed")).toBe(true);
    expect(fx.store.state.conversationId).toBe(conversation);
    expect(fx.q("#cp-messages").innerHTML).toBe(messages);
    fx.unmount();
  });

  it("Desk launcher restores the minimized drawer", async () => {
    const fx = await deskFixture();
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    outsideClick();
    await fx.settle();
    expect(fx.q("#cp-panel").classList.contains("cp-closed")).toBe(true);
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    expect(fx.q("#cp-panel").classList.contains("cp-open")).toBe(true);
    fx.unmount();
  });

  it("Desk restores launcher focus only after the close render exposes it", async () => {
    const fx = await deskFixture();
    const entry = fx.q<HTMLButtonElement>("#cp-entry");
    entry.focus();
    entry.click();
    await fx.settle();
    expect(document.activeElement).toBe(fx.q("#cp-input"));

    fx.q<HTMLButtonElement>("#cp-close").click();
    expect(fx.q<HTMLElement>("#cp-entry").style.display).toBe("none");
    expect(document.activeElement).not.toBe(entry);
    await fx.settle();
    expect(fx.q<HTMLElement>("#cp-entry").style.display).toBe("inline-flex");
    expect(document.activeElement).toBe(entry);
    fx.unmount();
  });

  it("Desk Alt+/ closes the open drawer", async () => {
    const fx = await deskFixture();
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    altSlash();
    await fx.settle();
    expect(fx.q("#cp-panel").classList.contains("cp-closed")).toBe(true);
    fx.unmount();
  });

  it("Desk Alt+/ reopens the drawer", async () => {
    const fx = await deskFixture();
    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    altSlash();
    await fx.settle();
    altSlash();
    await fx.settle();
    expect(fx.q("#cp-panel").classList.contains("cp-open")).toBe(true);
    fx.unmount();
  });

  it("Desk header truncates instead of overlapping at minimum width", () => {
    expect(css).toContain("min-width: 0");
    expect(css).toContain("#cp-cap-label");
    expect(css).toContain("text-overflow: ellipsis");
  });

  it("Desk restores the persisted scroll position per conversation", async () => {
    const router = deskRouter({
      start_conversation: () =>
        jsonResp({ message: { conversation_id: "NM-00P01" } }),
      list_conversations: () =>
        jsonResp({
          message: {
            conversations: [
              {
                id: "NM-00P01",
                created: "2026-11-28T18:00:00",
                snippet: "turn one",
              },
            ],
          },
        }),
      get_conversation: () =>
        jsonResp({
          message: {
            conversation_id: "NM-00P01",
            turns: [
              { role: "user", content: "turn one" },
              { role: "assistant", content: "answer one" },
            ],
          },
        }),
    });
    const fx = await deskFixture(router, {
      "copilot.conversation": "NM-00P01",
      "copilot.scroll": JSON.stringify({ "NM-00P01": 42 }),
    });
    const messages = fx.q<HTMLElement>("#cp-messages");
    Object.defineProperty(messages, "scrollHeight", {
      configurable: true,
      value: 200,
    });
    fx.q<HTMLButtonElement>("#cp-history-btn").click();
    await fx.settle(20);
    fx.qa<HTMLElement>(".cp-history-item")[0].click();
    await fx.settle(20);
    expect(fx.q<HTMLElement>("#cp-messages").scrollTop).toBe(42);
    fx.unmount();
  });

  it("Desk renders markdown tables inert", async () => {
    const router = deskRouter({
      ask: (_url, init) => {
        const body = init.body ? JSON.parse(String(init.body)) : {};
        return jsonResp({
          message: {
            answer:
              "Before\n\n| Field | Value |\n|---|---|\n| name | Test |\n\nBad: | a | b |\n-|-|\n<script>x</script>",
            conversation_id: body.conversation_id,
            mode: "employee",
            confidence: "high",
            route: "rag",
            sources: [],
            version_info: { status: "unavailable" },
          },
        });
      },
    });
    const fx = await deskFixture(router);
    fx.send("table question");
    await fx.settle(20);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("<table");
    expect(html).toContain("cp-table");
    expect(html).toContain("<td>Test</td>");
    expect(html).not.toContain("<script");
    fx.unmount();
  });

  it("focus and ARIA ids are present, unique and restore focus", async () => {
    const fx = await deskFixture();
    const panel = fx.q("#cp-panel");
    expect(panel.getAttribute("role")).toBe("dialog");
    expect(panel.getAttribute("aria-label")).toBe("NexMate assistant");
    expect(fx.q("#cp-input").getAttribute("aria-label")).toBe("Message NexMate");
    const hintId = fx.q("#cp-input").getAttribute("aria-describedby");
    expect(hintId).toBeTruthy();
    expect(document.getElementById(hintId || "")?.textContent).toContain(
      "Shift+Enter",
    );
    const sendLabelId = fx.q("#cp-send").getAttribute("aria-labelledby");
    expect(sendLabelId).toBeTruthy();
    expect(document.getElementById(sendLabelId || "")?.textContent?.trim()).toBe(
      "Send",
    );

    fx.q<HTMLButtonElement>("#cp-entry").click();
    await fx.settle();
    expect(document.activeElement).toBe(fx.q("#cp-input"));

    fx.setFetch((url, init) => {
      if (url === apiUrl("ask")) return new Promise(() => undefined);
      return deskRouter()(url, init);
    });
    fx.send("hold the stream");
    await fx.settle(10);
    expect(
      document.getElementById(
        fx.q("#cp-send").getAttribute("aria-labelledby") || "",
      )?.textContent?.trim(),
    ).toBe("Stop generating");

    const ids = Array.from(document.querySelectorAll("[id]")).map(
      (node) => node.id,
    );
    expect(new Set(ids).size).toBe(ids.length);
    expect(fx.qa("#cp-root")).toHaveLength(1);
    fx.unmount();
  });

  it("error boundary renders a bounded message, never a raw stack trace", async () => {
    setPath("/app");
    const store = useChatStore();
    vi.spyOn(store, "init").mockRejectedValue(new Error("raw stack XYZ"));
    const wrapper = mount(App, { attachTo: document.body });
    for (let round = 0; round < 6; round += 1) {
      await flushPromises();
      await nextTick();
    }
    const banner = document.querySelector(".cp-error-banner") as HTMLElement | null;
    expect(banner).not.toBeNull();
    expect(banner!.textContent).toContain(
      "NexMate could not finish loading. The chat remains available.",
    );
    expect(banner!.textContent).not.toContain("raw stack");
    expect(banner!.querySelectorAll("button")).toHaveLength(2);
    (banner!.querySelector("button") as HTMLButtonElement).click();
    await flushPromises();
    await nextTick();
    expect(document.querySelector(".cp-error-banner")).not.toBeNull();
    const current = document.querySelector(".cp-error-banner") as HTMLElement;
    (current.querySelectorAll("button")[1] as HTMLButtonElement).click();
    await flushPromises();
    await nextTick();
    expect(document.querySelector(".cp-error-banner")).toBeNull();
    wrapper.unmount();
    document.body.innerHTML = "";
  });

  it("onErrorCaptured routes a child render failure into the bounded UI", async () => {
    const fx = await deskFixture();
    let thrown = false;
    const source: { title?: string } = {};
    Object.defineProperty(source, "title", {
      enumerable: true,
      get() {
        if (!thrown) {
          thrown = true;
          throw new Error("raw child stack XYZ");
        }
        return "safe source";
      },
    });
    const message: ChatMessage = {
      id: 9001,
      role: "assistant",
      content: "child render",
      status: "done",
      meta: { sources: [source] },
    };
    fx.store.state.messages.push(message);
    await fx.settle(20);
    const banner = fx.q(".cp-error-banner");
    expect(banner.textContent).toContain(DEFAULT_UI_ERROR);
    expect(banner.textContent).not.toContain("raw child stack");
    (banner.querySelectorAll("button")[1] as HTMLButtonElement).click();
    await fx.settle();
    expect(document.querySelector(".cp-error-banner")).toBeNull();
    fx.unmount();
  });

  it("app.config.errorHandler routes into the same bounded UI", async () => {
    const fx = await deskFixture();
    const app = createApp({
      setup() {
        throw new Error("raw app stack XYZ");
      },
    });
    installAppErrorHandler(app);
    app.mount(document.createElement("div"));
    await fx.settle(20);
    const banner = fx.q(".cp-error-banner");
    expect(banner.textContent).toContain(DEFAULT_UI_ERROR);
    expect(banner.textContent).not.toContain("raw app stack");
    app.unmount();
    fx.unmount();
  });
});
