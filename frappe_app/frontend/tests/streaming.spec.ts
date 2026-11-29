import { flushPromises } from "@vue/test-utils";
import { nextTick } from "vue";
import { describe, expect, it, vi } from "vitest";
import * as markdown from "../src/lib/markdown";
import { renderMarkdown } from "../src/lib/markdown";
import {
  apiUrl,
  createFixture,
  deskResponse,
  deskRouter,
  jsonResp,
  type FetchImpl,
  type ResponseLike,
} from "./harness";

interface StreamFixture {
  fx: Awaited<ReturnType<typeof createFixture>>;
  cid: string;
  resolve: ((value: ResponseLike) => void) | null;
}

async function streamingFixture(): Promise<StreamFixture> {
  let resolveStream: ((value: ResponseLike) => void) | null = null;
  const router: FetchImpl = (url) => {
    if (url === apiUrl("start_conversation")) {
      return jsonResp({ message: { conversation_id: "NM-00S01" } });
    }
    if (url === apiUrl("ask")) {
      return new Promise<ResponseLike>((resolve) => {
        resolveStream = resolve;
      });
    }
    return deskRouter()(url, { body: "{}" } as RequestInit);
  };
  const fx = await createFixture(false, router);
  await fx.settle(30);
  const cid = fx.store.state.conversationId as string;
  fx.send("stream me");
  await fx.settle(5);
  return { fx, cid, resolve: resolveStream };
}

describe("Desk streaming semantics", () => {
  it("Desk renders streamed deltas as display-only text", async () => {
    const { fx, cid } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial ",
    });
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "text ",
    });
    await fx.settle(5);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("partial text");
    expect(html).not.toContain("final answer");
    fx.unmount();
  });

  it("Desk keeps active deltas literal until replace/final renders Markdown", async () => {
    const { fx, cid } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "**still** `plain`",
    });
    await fx.settle(5);
    let html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("**still** `plain`");
    expect(html).not.toContain("<strong>still</strong>");
    expect(html).not.toContain("<code>plain</code>");
    expect(fx.q(".cp-stream-plain")).not.toBeNull();

    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "replace",
      text: "**revised** `answer`",
    });
    await fx.settle(5);
    html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("<strong>revised</strong>");
    expect(html).toContain("<code>answer</code>");
    expect(document.querySelector(".cp-stream-plain")).toBeNull();
    fx.unmount();
  });

  it("Desk replace event swaps the rendered stream once", async () => {
    const { fx, cid } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial ",
    });
    await fx.settle(5);
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "replace",
      text: "revised answer",
    });
    await fx.settle(5);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("revised answer");
    expect(html).not.toContain("partial");
    fx.unmount();
  });

  it("Desk legacy reconcile keeps the rendered partial", async () => {
    const { fx, cid } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "replace",
      text: "revised answer",
    });
    await fx.settle(5);
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "reconcile",
    });
    await fx.settle(5);
    expect(fx.q("#cp-messages").innerHTML).toContain("revised answer");
    fx.unmount();
  });

  it("Desk ignores realtime events for other conversations", async () => {
    const { fx, cid } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial ",
    });
    await fx.settle(5);
    fx.emit("nexmate_chat_delta", {
      conversation_id: "NM-OTHER",
      kind: "delta",
      text: "foreign",
    });
    await fx.settle(5);
    expect(fx.q("#cp-messages").innerHTML).not.toContain("foreign");
    fx.unmount();
  });

  it("Desk final response reconciles the stream", async () => {
    const { fx, cid, resolve } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial ",
    });
    await fx.settle(5);
    resolve!(await deskResponse(cid, "employee", "final answer text"));
    await fx.settle(20);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("final answer text");
    expect(fx.q<HTMLButtonElement>("#cp-send").disabled).toBe(false);
    fx.unmount();
  });

  it("Desk stop control replaces send during generation", async () => {
    const { fx, cid } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "generating...",
    });
    await fx.settle(5);
    const send = fx.q<HTMLButtonElement>("#cp-send");
    expect(send.classList.contains("cp-stop")).toBe(true);
    expect(send.disabled).toBe(false);
    fx.unmount();
  });

  it("Desk stop discards the in-flight view", async () => {
    const { fx, cid } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "generating...",
    });
    await fx.settle(5);
    fx.q<HTMLButtonElement>("#cp-send").click();
    await fx.settle(5);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).not.toContain("generating");
    expect(html).toContain("Generation stopped.");
    expect(
      fx.q("#cp-send").classList.contains("cp-stop"),
    ).toBe(false);
    fx.unmount();
  });

  it("Desk late response after stop is not rendered", async () => {
    const { fx, cid, resolve } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "generating...",
    });
    await fx.settle(5);
    fx.q<HTMLButtonElement>("#cp-send").click();
    await fx.settle(5);
    resolve!(await deskResponse(cid, "employee", "late answer"));
    await fx.settle(20);
    expect(fx.q("#cp-messages").innerHTML).not.toContain("late answer");
    fx.unmount();
  });

  it("Desk provider error keeps the partial and explains the code", async () => {
    let rejectAsk: ((reason: Error) => void) | null = null;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        return jsonResp({ message: { conversation_id: "NM-00S11" } });
      }
      if (url === apiUrl("ask")) {
        return new Promise<ResponseLike>((_resolve, reject) => {
          rejectAsk = reject;
        });
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    const cid = fx.store.state.conversationId as string;
    fx.send("drop mid-answer");
    await fx.settle(5);
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial answer",
    });
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "provider_error",
      code: "invalid_key",
    });
    await fx.settle(5);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("partial answer");
    expect(html).toContain("rejected the saved key");
    expect(html).toContain("Retry");
    rejectAsk!(new Error("invalid_key"));
    await fx.settle(20);
    expect(fx.q("#cp-messages").innerHTML).toContain("partial answer");
    expect(fx.q("#cp-send").classList.contains("cp-stop")).toBe(false);
    fx.unmount();
  });

  it("Desk renders a valid final even after a stale provider error event", async () => {
    const { fx, cid, resolve } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial ",
    });
    // A provider_error that belongs to an earlier turn in the same
    // conversation cannot be told apart from this turn's: the event carries
    // only a conversation id. The validated final response must still win.
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "provider_error",
      code: "invalid_key",
    });
    await fx.settle(5);
    resolve!(await deskResponse(cid, "employee", "authoritative final"));
    await fx.settle(20);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("authoritative final");
    expect(html).not.toContain("rejected the saved key");
    fx.unmount();
  });

  it("Desk keeps the partial when a dropped stream returns a buffered final", async () => {
    const { fx, cid, resolve } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial answer",
    });
    // The gateway emits `interrupted` for THIS turn, then returns the buffered
    // authoritative answer for the same request. The maintained contract keeps
    // the partial and must not paint that final over it.
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "interrupted",
    });
    await fx.settle(5);
    resolve!(await deskResponse(cid, "employee", "buffered final answer"));
    await fx.settle(20);
    const text = fx.q("#cp-messages").textContent || "";
    expect(text).toContain("partial answer");
    expect(text).not.toContain("buffered final answer");
    expect(text).toContain("Retry");
    fx.unmount();
  });

  it("Desk renders a valid final after a stale error event", async () => {
    const { fx, cid, resolve } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial ",
    });
    // `error` is a terminal contract failure: the gateway throws after
    // publishing it, so this request cannot also return a successful final.
    // A final that arrives anyway is stale for the current turn.
    fx.emit("nexmate_chat_delta", { conversation_id: cid, kind: "error" });
    await fx.settle(5);
    resolve!(await deskResponse(cid, "employee", "current answer"));
    await fx.settle(20);
    const text = fx.q("#cp-messages").textContent || "";
    expect(text).toContain("current answer");
    fx.unmount();
  });

  it("Desk clears a stale interruption when a replacement arrives", async () => {
    const { fx, cid, resolve } = await streamingFixture();
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "interrupted",
    });
    await fx.settle(5);
    // A corrective replacement means this turn is streaming again; the stale
    // interruption must not suppress the final response that follows.
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "replace",
      text: "corrected text",
    });
    await fx.settle(5);
    resolve!(await deskResponse(cid, "employee", "reconciled answer"));
    await fx.settle(20);
    const text = fx.q("#cp-messages").textContent || "";
    expect(text).toContain("reconciled answer");
    fx.unmount();
  });

  it("Desk keeps a buffered delta when the request rejects before the flush", async () => {
    let rejectAsk: ((reason: Error) => void) | null = null;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        return jsonResp({ message: { conversation_id: "NM-00S21" } });
      }
      if (url === apiUrl("ask")) {
        return new Promise<ResponseLike>((_resolve, reject) => {
          rejectAsk = reject;
        });
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    const cid = fx.store.state.conversationId as string;
    fx.send("reject before flush");
    await fx.settle(5);
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "buffered text",
    });
    // Reject inside the same task, before the rAF/timeout flush runs.
    rejectAsk!(new Error("transport died"));
    await fx.settle(0);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("buffered text");
    // Reconciled exactly once: the flush empties the buffer before the
    // interrupted view is rendered.
    expect((html.match(/buffered text/g) || []).length).toBe(1);
    expect(fx.q("#cp-send").classList.contains("cp-stop")).toBe(false);
    fx.unmount();
  });

  it("Desk failed turn still offers Retry after cleanup", async () => {
    let rejectAsk: ((reason: Error) => void) | null = null;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        return jsonResp({ message: { conversation_id: "NM-00S11" } });
      }
      if (url === apiUrl("ask")) {
        return new Promise<ResponseLike>((_resolve, reject) => {
          rejectAsk = reject;
        });
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    const cid = fx.store.state.conversationId as string;
    fx.send("drop mid-answer");
    await fx.settle(5);
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial answer",
    });
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "provider_error",
      code: "invalid_key",
    });
    await fx.settle(5);
    rejectAsk!(new Error("invalid_key"));
    await fx.settle(20);
    expect(fx.q("#cp-messages").innerHTML).toContain("partial answer");
    expect(fx.q("#cp-messages").innerHTML).toContain("Retry");
    expect(fx.q("#cp-send").classList.contains("cp-stop")).toBe(false);
    fx.unmount();
  });

  it("Desk Retry re-sends and renders the recovered answer", async () => {
    let rejectAsk: ((reason: Error) => void) | null = null;
    let askCalls = 0;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        return jsonResp({ message: { conversation_id: "NM-00S11" } });
      }
      if (url === apiUrl("ask")) {
        askCalls += 1;
        if (askCalls === 1) {
          return new Promise<ResponseLike>((_resolve, reject) => {
            rejectAsk = reject;
          });
        }
        return deskResponse("NM-00S11", "employee", "retried answer");
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    const cid = fx.store.state.conversationId as string;
    fx.send("drop mid-answer");
    await fx.settle(5);
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "partial answer",
    });
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "provider_error",
      code: "invalid_key",
    });
    await fx.settle(5);
    rejectAsk!(new Error("invalid_key"));
    await fx.settle(20);
    fx.q<HTMLButtonElement>(".cp-interrupted button").click();
    await fx.settle(30);
    expect(askCalls).toBe(2);
    expect(fx.q("#cp-messages").innerHTML).toContain("retried answer");
    fx.unmount();
  });

  it("Desk gate off hides saved models from the composer selector", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        get_model_configuration: () =>
          jsonResp({
            message: {
              allow_user_configs: false,
              providers: {
                ollama: {
                  key: "ollama",
                  label: "Ollama (local)",
                  local: true,
                  consent_required: false,
                  key_required: false,
                  base_required: false,
                  base_configured: true,
                  endpoint: "Inference default",
                },
              },
              connections: [
                {
                  id: "NMC-00009",
                  label: "Hidden",
                  provider: "ollama",
                  has_key: false,
                  cloud_consent: false,
                  active_model: "qwen",
                  models: [
                    {
                      model_id: "qwen",
                      label: "",
                      enabled: true,
                      source: "synced",
                    },
                  ],
                },
              ],
              active: {
                connection: "NMC-00009",
                label: "Hidden",
                provider: "ollama",
                model: "qwen",
              },
            },
          }),
        ask: (_url, init) =>
          deskResponse(
            String((init.body ? JSON.parse(String(init.body)) : {}).conversation_id),
            "employee",
            "default answer",
          ),
      }),
    );
    await fx.settle(30);
    const select = fx.q<HTMLSelectElement>("#cp-model-select");
    expect(select.innerHTML).toContain("Server default");
    expect(select.innerHTML).not.toContain("Hidden");
    expect(select.value).toBe("");
    fx.unmount();
  });

  it("Desk gate off explains the administrator disabled models", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        get_model_configuration: () =>
          jsonResp({
            message: {
              allow_user_configs: false,
              providers: {},
              connections: [],
              active: null,
            },
          }),
      }),
    );
    await fx.settle(30);
    fx.q<HTMLButtonElement>("#cp-settings-btn").click();
    await fx.settle(30);
    expect(fx.q("#cp-settings").innerHTML).toContain(
      "disabled by the administrator",
    );
    fx.unmount();
  });

  it("Desk without realtime falls back to the buffered answer", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        ask: () => deskResponse("NM-00S10", "employee", "buffered answer"),
      }),
      { noRealtime: true },
    );
    await fx.settle(30);
    fx.send("no realtime here");
    await fx.settle(20);
    expect(fx.q("#cp-messages").innerHTML).toContain("buffered answer");
    expect(Object.keys(fx.realtimeHandlers)).toHaveLength(0);
    fx.unmount();
  });

  it("streaming batch flush preserves order through one rAF batch", async () => {
    const queue: FrameRequestCallback[] = [];
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
      queue.push(callback);
      return queue.length;
    });
    vi.stubGlobal("cancelAnimationFrame", () => undefined);

    let resolveAsk: ((value: ResponseLike) => void) | null = null;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        return jsonResp({ message: { conversation_id: "NM-00BAT" } });
      }
      if (url === apiUrl("ask")) {
        return new Promise<ResponseLike>((resolve) => {
          resolveAsk = resolve;
        });
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    const cid = fx.store.state.conversationId as string;
    fx.send("batch me");
    for (const text of ["one ", "two ", "three"]) {
      fx.emit("nexmate_chat_delta", {
        conversation_id: cid,
        kind: "delta",
        text,
      });
    }
    await flushPromises();
    await nextTick();
    expect(queue).toHaveLength(1);
    expect(fx.q("#cp-messages").innerHTML).not.toContain("one two three");
    queue.shift()!(performance.now());
    await nextTick();
    expect(fx.q("#cp-messages").innerHTML).toContain("one two three");
    resolveAsk!(await deskResponse(cid, "employee", "done"));
    await fx.settle(20);
    fx.unmount();
  });

  it("stalled rAF still flushes buffered deltas within the fallback bound", async () => {
    vi.stubGlobal("requestAnimationFrame", () => 1);
    vi.stubGlobal("cancelAnimationFrame", () => undefined);

    let resolveAsk: ((value: ResponseLike) => void) | null = null;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        return jsonResp({ message: { conversation_id: "NM-00STL" } });
      }
      if (url === apiUrl("ask")) {
        return new Promise<ResponseLike>((resolve) => {
          resolveAsk = resolve;
        });
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    const cid = fx.store.state.conversationId as string;
    fx.send("fallback me");
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: "fallback delta",
    });
    await fx.settle(150);
    expect(fx.q("#cp-messages").innerHTML).toContain("fallback delta");
    resolveAsk!(await deskResponse(cid, "employee", "done"));
    await fx.settle(20);
    fx.unmount();
  });

  it("long-answer streaming records zero per-delta Markdown parses", async () => {
    const chunks = Array.from(
      { length: 120 },
      (_, index) =>
        `## Step ${index}\n\nParagraph ${index} with **bold**, ` +
        `\`code_${index}\` and a [link](https://example.com/${index}).\n\n`,
    );
    const renderSpy = vi.spyOn(markdown, "renderMarkdown");
    const { fx, cid, resolve } = await streamingFixture();

    for (const chunk of chunks) {
      fx.emit("nexmate_chat_delta", {
        conversation_id: cid,
        kind: "delta",
        text: chunk,
      });
      await fx.settle(2);
    }
    await fx.settle(10);

    expect(renderSpy).toHaveBeenCalledTimes(0);
    expect(fx.q(".cp-stream-plain")).not.toBeNull();
    expect(fx.q("#cp-messages").textContent).toContain("Paragraph 119");

    resolve?.(await deskResponse(cid, "employee", chunks.join("")));
    await fx.settle(10);
    expect(renderSpy).toHaveBeenCalledTimes(1);
    expect(document.querySelector(".cp-stream-plain")).toBeNull();
    console.log(
      "[perf] store path: per-delta renderMarkdown calls=0; final/replace calls=1",
    );
    fx.unmount();
  });
});
