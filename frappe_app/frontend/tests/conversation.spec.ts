import { describe, expect, it, vi } from "vitest";
import {
  apiUrl,
  createFixture,
  deskResponse,
  deskRouter,
  jsonResp,
  routeBody,
  type FetchImpl,
  type ResponseLike,
} from "./harness";

const MARKER = "synthetic-private-upstream-detail";

function historyRouter(resets = { count: 0 }): FetchImpl {
  return deskRouter({
    start_conversation: () =>
      jsonResp({ message: { conversation_id: "NM-00B01" } }),
    list_conversations: () =>
      jsonResp({
        message: {
          conversations: [
            {
              id: "NM-00B01",
              created: "2026-11-28 10:00",
              snippet: "alpha question",
            },
            {
              id: "NM-00B02",
              created: "2026-11-27 09:00",
              snippet: "beta question",
            },
          ],
        },
      }),
    get_conversation: (_url, init) => {
      const body = routeBody(init);
      return jsonResp({
        message: {
          conversation_id: body.conversation_id,
          turns: [
            {
              role: "user",
              content:
                body.conversation_id === "NM-00B02"
                  ? "beta question"
                  : "alpha question",
            },
            { role: "assistant", content: "answer" },
          ],
        },
      });
    },
    reset_conversation: () => {
      resets.count += 1;
      return jsonResp({ message: { reset: true } });
    },
  });
}

async function openHistory(fx: Awaited<ReturnType<typeof createFixture>>) {
  fx.q<HTMLButtonElement>("#cp-history-btn").click();
  await fx.settle(20);
}

describe("Desk conversations", () => {
  it("Desk new chat starts a new owned thread and never resets the old one", async () => {
    const fx = await createFixture(false, deskRouter());
    await fx.settle(30);
    const initialId = fx.store.state.conversationId;
    const before = fx.calls.length;
    fx.q<HTMLButtonElement>("#cp-fresh").click();
    await fx.settle(30);
    const freshUrls = fx.calls.slice(before).map(([url]) => url);
    expect(freshUrls).toHaveLength(1);
    expect(freshUrls[0]).toBe(apiUrl("start_conversation"));
    expect(fx.store.state.conversationId).not.toBe(initialId);
    expect(fx.qa(".cp-msg")).toHaveLength(0);
    expect(fx.qa(".cp-empty")).toHaveLength(1);
    expect(
      fx.calls.some(([url]) => url === apiUrl("reset_conversation")),
    ).toBe(false);
    fx.unmount();
  });

  for (const [name, response] of [
    [
      "HTTP",
      () =>
        jsonResp(
          { message: MARKER, detail: MARKER, _server_messages: MARKER },
          false,
          503,
        ),
    ],
    [
      "network",
      () => Promise.reject(new Error(MARKER)) as Promise<ResponseLike>,
    ],
    [
      "invalid JSON",
      () =>
        Promise.resolve({
          ok: true,
          status: 200,
          json: () => Promise.reject(new Error(MARKER)),
        }) as Promise<ResponseLike>,
    ],
    ["invalid envelope", () => jsonResp({ message: MARKER })],
  ] as const) {
    it(`Desk ${name} failure is sanitized without FastAPI fallback`, async () => {
      const fx = await createFixture(false, deskRouter());
      await fx.settle(30);
      fx.setFetch(response);
      const before = fx.calls.length;
      fx.send("help");
      await fx.settle(20);
      const html = fx.q("#cp-messages").lastElementChild?.innerHTML || "";
      expect(fx.calls.length).toBe(before + 1);
      expect(fx.calls[before][0]).toBe(apiUrl("ask"));
      expect(html).toContain("NexMate assistant is unavailable");
      expect(html).not.toContain(MARKER);
      fx.unmount();
    });
  }

  interface StaleCheckpoints {
    newChat: boolean;
    freshIdInBody: boolean;
    staleIgnored: boolean;
    busyGuard: boolean;
    freshUsable: boolean;
  }

  async function staleScenario(
    outcome: "success" | "failure",
  ): Promise<StaleCheckpoints> {
    let resolveOld: ((value: ResponseLike) => void) | null = null;
    let rejectOld: ((reason: Error) => void) | null = null;
    let resolveFresh: ((value: ResponseLike) => void) | null = null;
    let starts = 0;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        starts += 1;
        return jsonResp({
          message: { conversation_id: `NM-0000${starts + 1}` },
        });
      }
      if (url === apiUrl("ask")) {
        return new Promise<ResponseLike>((resolve, reject) => {
          resolveOld = resolve;
          rejectOld = reject;
        });
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    const oldId = fx.store.state.conversationId;
    fx.send("old question");
    await fx.settle(5);
    const oldShell = fx.q("#cp-messages").lastElementChild as HTMLElement;
    const oldHtml = oldShell.innerHTML;
    fx.q<HTMLButtonElement>("#cp-fresh").click();
    await fx.settle(30);
    const freshId = fx.store.state.conversationId;
    const newChat =
      freshId !== oldId &&
      !fx.q<HTMLButtonElement>("#cp-send").disabled &&
      fx.qa(".cp-empty").length === 1 &&
      !fx.calls.some(([url]) => url === apiUrl("reset_conversation"));
    fx.setFetch(
      () =>
        new Promise<ResponseLike>((resolve) => {
          resolveFresh = resolve;
        }),
    );
    fx.send("fresh question");
    const freshBody = routeBody(fx.calls[fx.calls.length - 1][1]);
    await fx.settle(5);
    const freshHtml = fx.q("#cp-messages").innerHTML;
    const freshIdInBody = freshBody.conversation_id === freshId;
    if (outcome === "success") {
      resolveOld!(await deskResponse(oldId, "employee", "stale answer"));
    } else {
      rejectOld!(new Error(MARKER));
    }
    await fx.settle(20);
    const staleIgnored =
      fx.store.state.conversationId === freshId &&
      fx.q("#cp-messages").innerHTML === freshHtml &&
      oldShell.innerHTML === oldHtml;
    const beforeDuplicate = fx.calls.length;
    const input = fx.q<HTMLTextAreaElement>("#cp-input");
    input.value = "duplicate while waiting";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Enter",
        shiftKey: false,
        bubbles: true,
        cancelable: true,
      }),
    );
    await fx.settle(5);
    const busyGuard =
      fx.calls.length === beforeDuplicate &&
      fx.q("#cp-send").classList.contains("cp-stop");
    resolveFresh!(await deskResponse(freshId, "employee", "fresh answer"));
    await fx.settle(20);
    const freshUsable =
      fx.store.state.conversationId === freshId &&
      !fx.q<HTMLButtonElement>("#cp-send").disabled &&
      fx.q("#cp-messages").innerHTML.includes("fresh answer") &&
      (fx.q("#cp-cap-btn").getAttribute("aria-label") || "")
        .toLowerCase()
        .endsWith("employee");
    fx.unmount();
    return { newChat, freshIdInBody, staleIgnored, busyGuard, freshUsable };
  }

  for (const outcome of ["success", "failure"] as const) {
    it(`Desk new chat while ${outcome} is pending starts a fresh thread without reset`, async () => {
      expect((await staleScenario(outcome)).newChat).toBe(true);
    });

    it(`Desk next chat uses fresh ID before old ${outcome} settles`, async () => {
      expect((await staleScenario(outcome)).freshIdInBody).toBe(true);
    });

    it(`Desk ignores stale ${outcome} including state, UI and busy cleanup`, async () => {
      expect((await staleScenario(outcome)).staleIgnored).toBe(true);
    });

    it(`Desk stale ${outcome} cannot unblock a pending fresh request`, async () => {
      expect((await staleScenario(outcome)).busyGuard).toBe(true);
    });

    it(`Desk fresh response remains usable after stale ${outcome}`, async () => {
      expect((await staleScenario(outcome)).freshUsable).toBe(true);
    });
  }

  it("Desk restores only the owner's thread on reload", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        start_conversation: () =>
          jsonResp({ message: { conversation_id: "NM-00009" } }),
        get_conversation: (_url, init) =>
          jsonResp({
            message: {
              conversation_id: routeBody(init).conversation_id,
              turns: [
                { role: "user", content: "earlier question" },
                { role: "assistant", content: "earlier answer" },
              ],
            },
          }),
      }),
      { seed: { "copilot.conversation": "NM-00007" } },
    );
    await fx.settle(30);
    const restored = fx.q("#cp-messages").innerHTML;
    expect(restored).toContain("earlier question");
    expect(restored).toContain("earlier answer");
    expect(restored).toContain("cp-msg-user");
    expect(restored).toContain("cp-answer");
    expect(restored).not.toContain("NM-00007");
    expect(restored).not.toContain("NM-00009");
    expect(fx.store.state.conversationId).toBe("NM-00007");
    expect(fx.qa(".cp-empty")).toHaveLength(0);
    fx.unmount();
  });

  it("Desk falls back to a fresh owned thread when restore is refused", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        get_conversation: () => jsonResp({ message: "gone" }, false, 403),
        start_conversation: () =>
          jsonResp({ message: { conversation_id: "NM-00003" } }),
      }),
      { seed: { "copilot.conversation": "NM-00002" } },
    );
    await fx.settle(30);
    expect(fx.store.state.conversationId).toBe("NM-00003");
    expect(fx.qa(".cp-empty")).toHaveLength(1);
    fx.unmount();
  });

  it("History lists only the fetched conversations with snippets", async () => {
    const fx = await createFixture(false, historyRouter());
    await fx.settle(30);
    await openHistory(fx);
    expect(fx.qa(".cp-history-item")).toHaveLength(2);
    const html = fx.q("#cp-history-list").innerHTML;
    expect(html).toContain("alpha question");
    expect(html).toContain("beta question");
    fx.unmount();
  });

  it("History entries are keyboard-selectable (focusable, Enter/Space)", async () => {
    const fx = await createFixture(false, historyRouter());
    await fx.settle(30);
    await openHistory(fx);
    const item = fx.qa<HTMLElement>(".cp-history-item")[0];
    item.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Enter",
        bubbles: true,
        cancelable: true,
      }),
    );
    await fx.settle(20);
    expect(fx.store.state.conversationId).toBe("NM-00B01");
    const selected = fx.qa<HTMLElement>(".cp-history-item")[0];
    expect(selected.getAttribute("tabindex")).toBe("0");
    expect(selected.getAttribute("role")).toBe("button");
    expect(selected.getAttribute("aria-label") || "").toContain(
      "alpha question",
    );
    fx.unmount();
  });

  it("History search filters locally without a request", async () => {
    const fx = await createFixture(false, historyRouter());
    await fx.settle(30);
    await openHistory(fx);
    const before = fx.calls.length;
    const search = fx.q<HTMLInputElement>("#cp-history-search");
    search.value = "beta";
    search.dispatchEvent(new Event("input", { bubbles: true }));
    await fx.settle();
    expect(fx.calls.length).toBe(before);
    expect(fx.qa(".cp-history-item")).toHaveLength(1);
    expect(fx.q("#cp-history-list").innerHTML).toContain("beta question");
    fx.unmount();
  });

  it("Selecting a conversation restores its transcript and becomes active", async () => {
    const fx = await createFixture(false, historyRouter());
    await fx.settle(30);
    await openHistory(fx);
    const search = fx.q<HTMLInputElement>("#cp-history-search");
    search.value = "";
    search.dispatchEvent(new Event("input", { bubbles: true }));
    await fx.settle();
    fx.qa<HTMLElement>(".cp-history-item")[1].click();
    await fx.settle(20);
    expect(fx.store.state.conversationId).toBe("NM-00B02");
    const messages = fx.q("#cp-messages").innerHTML;
    expect(messages).toContain("beta question");
    expect(messages).toContain("answer");
    expect(fx.q("#cp-history").classList.contains("cp-show")).toBe(false);
    fx.unmount();
  });

  it("Delete without confirmation issues no request", async () => {
    const resets = { count: 0 };
    const fx = await createFixture(false, historyRouter(resets));
    await fx.settle(30);
    await openHistory(fx);
    vi.spyOn(window, "confirm").mockReturnValue(false);
    const before = fx.calls.length;
    fx.q<HTMLButtonElement>(".cp-history-delete").click();
    await fx.settle(10);
    expect(fx.calls.length).toBe(before);
    expect(resets.count).toBe(0);
    fx.unmount();
  });

  it("Confirmed delete calls reset once and removes the entry", async () => {
    const resets = { count: 0 };
    const fx = await createFixture(false, historyRouter(resets));
    await fx.settle(30);
    await openHistory(fx);
    fx.qa<HTMLElement>(".cp-history-item")[1].click();
    await fx.settle(20);
    await openHistory(fx);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const before = fx.calls.length;
    fx.q<HTMLButtonElement>(".cp-history-delete").click();
    await fx.settle(20);
    expect(resets.count).toBe(1);
    expect(fx.calls.length).toBe(before + 1);
    expect(fx.qa(".cp-history-item")).toHaveLength(1);
    fx.unmount();
  });

  it("Deleting the active conversation clears the view and ensures the next thread", async () => {
    const resets = { count: 0 };
    const fx = await createFixture(false, historyRouter(resets));
    await fx.settle(30);
    await openHistory(fx);
    fx.qa<HTMLElement>(".cp-history-item")[1].click();
    await fx.settle(20);
    await openHistory(fx);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    fx.q<HTMLButtonElement>(".cp-history-delete").click();
    await fx.settle(20);
    fx.q<HTMLButtonElement>(".cp-history-delete").click();
    await fx.settle(20);
    expect(resets.count).toBe(2);
    expect(fx.qa(".cp-history-item")).toHaveLength(0);
    expect(fx.qa(".cp-empty")).toHaveLength(1);
    expect(fx.calls[fx.calls.length - 1][0]).toBe(
      apiUrl("start_conversation"),
    );
    fx.unmount();
  });

  it("race fixture boots with the first owned thread", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        start_conversation: () =>
          jsonResp({ message: { conversation_id: "NM-00R01" } }),
      }),
    );
    await fx.settle(30);
    expect(fx.store.state.conversationId).toBe("NM-00R01");
    fx.unmount();
  });

  interface RaceState {
    resolveStart: (() => void) | null;
    askBodies: Array<Record<string, unknown>>;
    oldId: string | null;
  }

  async function raceFixture(): Promise<{
    fx: Awaited<ReturnType<typeof createFixture>>;
    race: RaceState;
  }> {
    const race: RaceState = {
      resolveStart: null,
      askBodies: [],
      oldId: null,
    };
    let starts = 0;
    const router: FetchImpl = (url, init) => {
      if (url === apiUrl("start_conversation")) {
        starts += 1;
        if (starts === 1) {
          return jsonResp({ message: { conversation_id: "NM-00R01" } });
        }
        return new Promise<ResponseLike>((resolve) => {
          race.resolveStart = () =>
            resolve(jsonResp({ message: { conversation_id: "NM-00R02" } }));
        });
      }
      if (url === apiUrl("ask")) {
        const body = routeBody(init);
        race.askBodies.push(body);
        return deskResponse(
          typeof body.conversation_id === "string" ? body.conversation_id : null,
          "employee",
          "race answer",
        );
      }
      return deskRouter()(url, init);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    race.oldId = fx.store.state.conversationId;
    return { fx, race };
  }

  it("Desk send during pending new chat is deferred until the start resolves", async () => {
    const { fx, race } = await raceFixture();
    fx.q<HTMLButtonElement>("#cp-fresh").click();
    fx.send("sent before the start resolves");
    await fx.settle(5);
    expect(race.askBodies).toHaveLength(0);
    expect(localStorage.getItem("copilot.conversation")).toBeNull();
    fx.unmount();
  });

  it("Desk send during new chat targets the new thread, never the old one", async () => {
    const { fx, race } = await raceFixture();
    fx.q<HTMLButtonElement>("#cp-fresh").click();
    fx.send("sent before the start resolves");
    await fx.settle(5);
    race.resolveStart!();
    await fx.settle(30);
    expect(race.askBodies).toHaveLength(1);
    expect(race.askBodies[0].conversation_id).toBe("NM-00R02");
    expect(race.askBodies.every((body) => body.conversation_id !== race.oldId)).toBe(
      true,
    );
    fx.unmount();
  });

  it("Desk keeps the newest conversation when two starts resolve out of order", async () => {
    const pending: Array<(value: ResponseLike) => void> = [];
    let starts = 0;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        starts += 1;
        if (starts === 1) {
          return jsonResp({ message: { conversation_id: "NM-00INIT" } });
        }
        return new Promise<ResponseLike>((resolve) => pending.push(resolve));
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);
    expect(fx.store.state.conversationId).toBe("NM-00INIT");

    fx.store.freshChat();
    fx.store.freshChat();
    expect(pending).toHaveLength(2);

    // The newer start resolves first, then the superseded one: the older
    // result must not overwrite the active conversation.
    pending[1](await jsonResp({ message: { conversation_id: "NM-00NEW" } }));
    await fx.settle(10);
    expect(fx.store.state.conversationId).toBe("NM-00NEW");

    pending[0](await jsonResp({ message: { conversation_id: "NM-00OLD" } }));
    await fx.settle(10);
    expect(fx.store.state.conversationId).toBe("NM-00NEW");
    fx.unmount();
  });

  it("Desk keeps a selected thread when a superseded start resolves later", async () => {
    const pending: Array<(value: ResponseLike) => void> = [];
    let starts = 0;
    const router: FetchImpl = (url) => {
      if (url === apiUrl("start_conversation")) {
        starts += 1;
        if (starts === 1) {
          return jsonResp({ message: { conversation_id: "NM-00INIT" } });
        }
        return new Promise<ResponseLike>((resolve) => pending.push(resolve));
      }
      if (url === apiUrl("get_conversation")) {
        return jsonResp({
          message: { conversation_id: "NM-00INIT", turns: [] },
        });
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);

    fx.store.freshChat();
    expect(pending).toHaveLength(1);
    await fx.store.selectConversation("NM-00INIT");
    expect(fx.store.state.conversationId).toBe("NM-00INIT");

    pending[0](await jsonResp({ message: { conversation_id: "NM-00LATE" } }));
    await fx.settle(10);
    expect(fx.store.state.conversationId).toBe("NM-00INIT");
    fx.unmount();
  });

  it("Desk drops a question queued behind a start the user superseded", async () => {
    const pending: Array<(value: ResponseLike) => void> = [];
    const askBodies: Array<Record<string, unknown>> = [];
    let starts = 0;
    const router: FetchImpl = (url, init) => {
      if (url === apiUrl("start_conversation")) {
        starts += 1;
        if (starts === 1) {
          return jsonResp({ message: { conversation_id: "NM-00INIT" } });
        }
        return new Promise<ResponseLike>((resolve) => pending.push(resolve));
      }
      if (url === apiUrl("ask")) {
        askBodies.push(routeBody(init));
        return deskResponse(null, "employee", "queued answer");
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);

    fx.q<HTMLButtonElement>("#cp-fresh").click(); // start A
    fx.send("queued behind A");
    await fx.settle(5);
    fx.q<HTMLButtonElement>("#cp-fresh").click(); // start B supersedes A
    expect(pending).toHaveLength(2);

    pending[0](await jsonResp({ message: { conversation_id: "NM-00A" } }));
    await fx.settle(10);
    // The queued question belonged to A's superseded turn: it must not be sent
    // into B, nor into a null conversation.
    expect(askBodies).toHaveLength(0);

    pending[1](await jsonResp({ message: { conversation_id: "NM-00B" } }));
    await fx.settle(10);
    expect(fx.store.state.conversationId).toBe("NM-00B");
    expect(askBodies).toHaveLength(0);
    fx.unmount();
  });

  it("Desk consecutive failed loads allocate unique message ids (FE-01)", async () => {
    const rejects: Array<(reason: Error) => void> = [];
    const router: FetchImpl = (url) => {
      if (url === apiUrl("get_conversation")) {
        return new Promise<ResponseLike>((_resolve, reject) => {
          rejects.push(reject);
        });
      }
      return deskRouter()(url, { body: "{}" } as RequestInit);
    };
    const fx = await createFixture(false, router);
    await fx.settle(30);

    // Two thread loads in flight, both failing. The second failure lands while
    // the first error is the trailing (non-assistant) message; reusing its id
    // would give App.vue's v-for duplicate :key values.
    const firstLoad = fx.store.selectConversation("NM-00C01");
    const secondLoad = fx.store.selectConversation("NM-00C02");
    expect(rejects).toHaveLength(2);
    rejects[0](new Error("load failed"));
    await firstLoad;
    await fx.settle(5);
    rejects[1](new Error("load failed"));
    await secondLoad;
    await fx.settle(5);

    const messages = fx.store.state.messages;
    const ids = messages.map((message) => message.id);
    expect(messages).toHaveLength(2);
    expect(messages.every((message) => message.role === "error")).toBe(true);
    expect(new Set(ids).size).toBe(ids.length);
    // The message loop renders both failures once each.
    expect(fx.qa(".cp-msg")).toHaveLength(2);
    fx.unmount();
  });

  it("Desk refuses to delete the active thread while streaming (FE-02)", async () => {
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
    await fx.settle(10);
    expect(fx.store.state.streaming).toBe(true);
    expect(fx.store.state.messages.length).toBeGreaterThan(0);

    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const before = fx.calls.length;
    await fx.store.deleteConversation(cid);
    await fx.settle(10);

    // The guard runs before confirmation and before any reset request.
    expect(confirmSpy).not.toHaveBeenCalled();
    expect(fx.calls.length).toBe(before);
    expect(
      fx.calls.some(([url]) => url === apiUrl("reset_conversation")),
    ).toBe(false);
    expect(fx.store.state.conversationId).toBe(cid);
    expect(fx.store.state.messages.length).toBeGreaterThan(0);

    // Let the pending turn settle so the fixture does not leak an open request.
    resolveStream!(await deskResponse(cid, "employee", "final answer"));
    await fx.settle(20);
    expect(fx.store.state.conversationId).toBe(cid);
    confirmSpy.mockRestore();
    fx.unmount();
  });
});
