import { describe, expect, it } from "vitest";
import {
  apiUrl,
  createFixture,
  deskResponse,
  deskRouter,
  jsonResp,
  routeBody,
  type FetchImpl,
} from "./harness";

const STREAM_EVENT = "nexmate_chat_delta";

function answering(mode: "employee" | "developer"): FetchImpl {
  return deskRouter({
    ask: (_url, init) => {
      const body = routeBody(init);
      return deskResponse(
        typeof body.conversation_id === "string" ? body.conversation_id : null,
        mode,
        "Desk answer",
      );
    },
  });
}

async function talk(mode: "employee" | "developer") {
  const fx = await createFixture(false, answering(mode));
  await fx.settle(30);
  const initialId = fx.store.state.conversationId;
  const before = fx.calls.length;
  fx.send("help");
  await fx.settle(20);
  const call = fx.calls[before];
  return { fx, initialId, call };
}

describe("Desk gateway contract", () => {
  for (const mode of ["employee", "developer"] as const) {
    it(`Desk ${mode} chat uses only Frappe gateway`, async () => {
      const { fx, call } = await talk(mode);
      const [url, init] = call;
      expect(url).toBe(apiUrl("ask"));
      expect(init.method).toBe("POST");
      expect(init.credentials).toBe("same-origin");
      expect(init.redirect).toBe("error");
      const headers = init.headers as Record<string, string>;
      expect(headers["X-Frappe-CSRF-Token"]).toBe("synthetic-csrf-token");
      expect(headers["Content-Type"]).toBe("application/json");
      expect("X-NexMate-Key" in headers).toBe(false);
      fx.unmount();
    });

    it(`Desk ${mode} chat sends question/conversation only`, async () => {
      const { fx, call, initialId } = await talk(mode);
      const body = routeBody(call[1]);
      expect(Object.keys(body).sort().join(",")).toBe(
        "conversation_id,question",
      );
      expect(body.question).toBe("help");
      expect(body.conversation_id).toBe(initialId);
      fx.unmount();
    });

    it(`Desk synchronizes server-derived ${mode} capability`, async () => {
      const { fx } = await talk(mode);
      expect(
        (fx.q("#cp-cap-btn").getAttribute("aria-label") || "")
          .toLowerCase()
          .endsWith(mode),
      ).toBe(true);
      expect(localStorage.getItem("copilot.mode")).toBe(mode);
      expect(fx.q("#cp-messages").innerHTML).toContain("Desk answer");
      fx.unmount();
    });
  }

  it("Desk fixture never contacts FastAPI", async () => {
    const fx = await createFixture(false, deskRouter());
    await fx.settle(30);
    fx.send("help");
    await fx.settle(20);
    expect(
      fx.calls.every(([url]) => url.startsWith(apiUrl(""))),
    ).toBe(true);
    fx.unmount();
  });

  it("scoped subscription cleanup leaves no realtime listener after switch/unmount", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        list_conversations: () =>
          jsonResp({
            message: {
              conversations: [
                { id: "NM-00001", created: "2026-11-28", snippet: "one" },
                { id: "NM-00002", created: "2026-11-27", snippet: "two" },
              ],
            },
          }),
        get_conversation: () =>
          jsonResp({ message: { turns: [] } }),
      }),
    );
    await fx.settle(30);
    expect(fx.realtimeHandlers[STREAM_EVENT]).toHaveLength(1);

    await fx.store.openHistory();
    await fx.store.selectConversation("NM-00002");
    await fx.settle();
    expect(fx.realtimeHandlers[STREAM_EVENT]).toHaveLength(1);

    fx.unmount();
    expect(fx.realtimeHandlers[STREAM_EVENT] || []).toHaveLength(0);
  });

  it("effectScope owns and disposes the realtime subscription", async () => {
    const fx = await createFixture(false, deskRouter());
    await fx.settle(30);
    expect(fx.realtimeHandlers[STREAM_EVENT]).toHaveLength(1);
    fx.store.dispose();
    expect(fx.realtimeHandlers[STREAM_EVENT] || []).toHaveLength(0);
    fx.unmount();
  });
});
