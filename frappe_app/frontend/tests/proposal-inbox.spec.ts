import { describe, expect, it } from "vitest";
import type { WriteProposalProjection } from "../src/lib/types";
import {
  apiUrl,
  createFixture,
  deskRouter,
  jsonResp,
  routeBody,
  type FetchImpl,
  type ResponseLike,
} from "./harness";

const EXPIRES = "2099-01-01T00:00:00+00:00";

function proposal(
  overrides: Partial<WriteProposalProjection> = {},
): WriteProposalProjection {
  return {
    proposal_id: "NMTP-00001",
    conversation_id: "NM-00001",
    schema_version: 1,
    policy_version: "2026-11-29.1",
    status: "pending",
    action: "create",
    doctype: "Customer",
    docname: null,
    reason: "Create the Acme customer for the pilot",
    expires_at: EXPIRES,
    preview: {
      fields: { customer_name: "Acme", customer_type: "Company" },
      diff: [],
      validation: { draft_only: true, field_count: 2, warnings: [] },
    },
    decision: null,
    decision_reason: null,
    can_decide: true,
    can_execute: false,
    ...overrides,
  };
}

const pending = proposal();

function approved(): WriteProposalProjection {
  return proposal({
    proposal_id: "NMTP-00002",
    status: "approved",
    decision: "approve",
    decision_reason: null,
    can_decide: false,
    can_execute: true,
  });
}

function expired(): WriteProposalProjection {
  return proposal({
    proposal_id: "NMTP-00003",
    expires_at: "2020-01-01T00:00:00+00:00",
    can_decide: false,
  });
}

function detail(
  value: WriteProposalProjection,
  overrides: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    ...value,
    decided_at: null,
    result: { docname: "", docstatus: 0, modified: "" },
    audit_correlation: "",
    repair_status: null,
    ...overrides,
  };
}

function serverError(message: string): Promise<ResponseLike> {
  // Mirrors Frappe's `frappe.throw` error body, whose message carries markup.
  return jsonResp(
    {
      exc_type: "ValidationError",
      exception: message,
      _server_messages: JSON.stringify([
        JSON.stringify({ message: `<div class="small">${message}</div>` }),
      ]),
    },
    false,
    417,
  );
}

interface InboxState {
  proposals: WriteProposalProjection[];
  decideBodies: Array<Record<string, unknown>>;
  executeBodies: Array<Record<string, unknown>>;
  getBodies: Array<Record<string, unknown>>;
  listCalls: number;
}

function inboxRouter(options: { proposals?: WriteProposalProjection[] } = {}) {
  const state: InboxState = {
    proposals: options.proposals || [pending, approved()],
    decideBodies: [],
    executeBodies: [],
    getBodies: [],
    listCalls: 0,
  };
  const fetcher: FetchImpl = deskRouter({
    list_write_proposals: () => {
      state.listCalls += 1;
      const active = state.proposals.filter(
        (item) => item.status === "pending" || item.status === "approved",
      );
      return jsonResp({ message: { proposals: active } });
    },
    get_write_proposal: (_url, init) => {
      const body = routeBody(init);
      state.getBodies.push(body);
      const found = state.proposals.find(
        (item) => item.proposal_id === body.proposal_id,
      );
      if (!found) return serverError("Proposal not found.");
      const extra: Record<string, unknown> = {};
      if (found.status === "succeeded") {
        extra.result = {
          docname: "CUST-00001",
          docstatus: 0,
          modified: "2026-12-07T10:00:00+00:00",
        };
        extra.audit_correlation = "corr-1";
      }
      return jsonResp({ message: detail(found, extra) });
    },
    decide_write_proposal: (_url, init) => {
      const body = routeBody(init);
      state.decideBodies.push(body);
      const found = state.proposals.find(
        (item) => item.proposal_id === body.proposal_id,
      );
      if (!found) return serverError("Proposal not found.");
      const reason = typeof body.reason === "string" ? body.reason : "";
      const next: WriteProposalProjection =
        body.decision === "approve"
          ? {
              ...found,
              status: "approved",
              decision: "approve",
              decision_reason: null,
              can_decide: false,
              can_execute: true,
            }
          : body.decision === "edit"
            ? {
                ...found,
                status: "superseded",
                decision: "edit",
                decision_reason: reason,
                can_decide: false,
                can_execute: false,
              }
            : {
                ...found,
                status: "rejected",
                decision: "reject",
                decision_reason: reason,
                can_decide: false,
                can_execute: false,
              };
      state.proposals = state.proposals.map((item) =>
        item.proposal_id === found.proposal_id ? next : item,
      );
      return jsonResp({
        message: {
          proposal_id: found.proposal_id,
          status: next.status,
          decision: body.decision,
          decided_at: "2026-12-07T10:00:00+00:00",
          can_execute: next.can_execute === true,
          feedback: reason,
        },
      });
    },
    execute_write_proposal: (_url, init) => {
      const body = routeBody(init);
      state.executeBodies.push(body);
      const found = state.proposals.find(
        (item) => item.proposal_id === body.proposal_id,
      );
      if (!found) return serverError("Proposal not found.");
      state.proposals = state.proposals.map((item) =>
        item.proposal_id === found.proposal_id
          ? {
              ...item,
              status: "succeeded",
              can_decide: false,
              can_execute: false,
            }
          : item,
      );
      return jsonResp({
        message: {
          proposal_id: found.proposal_id,
          status: "succeeded",
          result: {
            docname: "CUST-00001",
            docstatus: 0,
            modified: "2026-12-07T10:00:00+00:00",
          },
          audit_correlation: "corr-1",
        },
      });
    },
  });
  return { state, fetcher };
}

function proposalCalls(
  calls: Array<[string, RequestInit]>,
  method: string,
): Array<[string, RequestInit]> {
  return calls.filter(([url]) => url === apiUrl(method));
}

const has = (selector: string): boolean =>
  document.querySelector(selector) !== null;

async function openInbox(
  options: { proposals?: WriteProposalProjection[]; preview?: boolean } = {},
) {
  const { state, fetcher } = inboxRouter(options);
  const fx = await createFixture(options.preview === true, fetcher);
  await fx.settle(30);
  if (options.preview !== true) {
    fx.q<HTMLButtonElement>("#cp-proposals-btn").click();
    await fx.settle(20);
  }
  return { fx, state };
}

async function selectRow(
  fx: Awaited<ReturnType<typeof openInbox>>["fx"],
  index = 0,
) {
  fx.qa<HTMLButtonElement>(".cp-proposal-row")[index].click();
  await fx.settle(20);
}

describe("Desk business write proposal inbox", () => {
  it("lists the owner's pending and approved proposals over POST", async () => {
    const { fx, state } = await openInbox();
    expect(state.listCalls).toBe(1);
    const [url, init] = proposalCalls(fx.calls, "list_write_proposals")[0];
    expect(url).toBe(apiUrl("list_write_proposals"));
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("same-origin");
    expect(init.redirect).toBe("error");
    expect(
      (init.headers as Record<string, string>)["X-Frappe-CSRF-Token"],
    ).toBe("synthetic-csrf-token");
    expect(routeBody(init)).toEqual({});
    expect(fx.calls.some(([call]) => call === "/orchestrate")).toBe(false);

    const rows = fx.qa(".cp-proposal-row");
    expect(rows).toHaveLength(2);
    const text = fx.q("#cp-proposals").textContent || "";
    expect(text).toContain("NMTP-00001");
    expect(text).toContain("NMTP-00002");
    expect(text).toContain("pending");
    expect(text).toContain("approved");
    expect(text).toContain("Customer");
    expect(text).toContain("Create the Acme customer for the pilot");
    expect(text).toContain("can decide");
    expect(text).toContain("can execute");
    expect(text).toContain("Expires");
    fx.unmount();
  });

  it("selects a row, restores the exact projection, and keeps the card read-only", async () => {
    const { fx, state } = await openInbox();
    await selectRow(fx, 0);
    expect(state.getBodies).toEqual([{ proposal_id: "NMTP-00001" }]);
    const getCall = proposalCalls(fx.calls, "get_write_proposal")[0];
    expect(getCall[1].method).toBe("POST");
    expect(Object.keys(routeBody(getCall[1]))).toEqual(["proposal_id"]);

    const card = fx.q(".cp-proposal");
    expect(card.textContent).toContain("customer_name");
    expect(card.textContent).toContain("Acme");
    expect(card.textContent).toContain("NMTP-00001");
    expect(card.querySelectorAll("button")).toHaveLength(0);
    expect(card.querySelectorAll("form")).toHaveLength(0);
    // Decision controls live outside the card.
    expect(fx.q("#cp-proposal-approve")).toBeTruthy();
    expect(fx.q("#cp-proposal-request-changes")).toBeTruthy();
    expect(fx.q("#cp-proposal-reject")).toBeTruthy();
    expect(has("#cp-proposal-execute")).toBe(false);
    fx.unmount();
  });

  it("approve sends only the identifier and decision, then refreshes without executing", async () => {
    const { fx, state } = await openInbox();
    await selectRow(fx, 0);
    fx.q<HTMLButtonElement>("#cp-proposal-approve").click();
    await fx.settle(20);

    expect(state.decideBodies).toHaveLength(1);
    expect(Object.keys(state.decideBodies[0]).sort()).toEqual([
      "decision",
      "proposal_id",
    ]);
    expect(state.decideBodies[0].decision).toBe("approve");
    expect(state.executeBodies).toHaveLength(0);
    expect(proposalCalls(fx.calls, "execute_write_proposal")).toHaveLength(0);

    const decideCall = proposalCalls(fx.calls, "decide_write_proposal")[0];
    expect(decideCall[1].method).toBe("POST");
    expect(proposalCalls(fx.calls, "list_write_proposals")).toHaveLength(2);
    expect(proposalCalls(fx.calls, "get_write_proposal")).toHaveLength(2);
    expect(fx.q("#cp-proposals").textContent).toContain(
      "Approved. The write is not executed",
    );
    // The refreshed projection, not an optimistic local state, decides what
    // controls exist: the approved proposal now offers execution only.
    expect(fx.q(".cp-proposal").textContent).toContain("approved");
    expect(has("#cp-proposal-execute")).toBe(true);
    expect(has("#cp-proposal-approve")).toBe(false);
    fx.unmount();
  });

  it("request changes requires a bounded reason and never mutates or executes", async () => {
    const { fx, state } = await openInbox();
    await selectRow(fx, 0);
    fx.q<HTMLButtonElement>("#cp-proposal-request-changes").click();
    await fx.settle(5);
    expect(fx.q("#cp-proposal-request-changes").textContent).toContain(
      "Request changes",
    );
    const submit = fx.q<HTMLButtonElement>("#cp-proposal-reason-submit");
    submit.click();
    await fx.settle(5);
    expect(state.decideBodies).toHaveLength(0);
    expect(submit.disabled).toBe(true);

    const textarea = fx.q<HTMLTextAreaElement>("#cp-proposal-reason");
    expect(textarea.getAttribute("maxlength")).toBe("500");
    textarea.value = "Use another territory";
    textarea.dispatchEvent(new Event("input"));
    await fx.settle(5);
    expect(submit.disabled).toBe(false);
    submit.click();
    await fx.settle(20);

    expect(state.decideBodies).toHaveLength(1);
    expect(Object.keys(state.decideBodies[0]).sort()).toEqual([
      "decision",
      "proposal_id",
      "reason",
    ]);
    expect(state.decideBodies[0].decision).toBe("edit");
    expect(state.decideBodies[0].reason).toBe("Use another territory");
    expect(state.executeBodies).toHaveLength(0);
    const text = fx.q("#cp-proposals").textContent || "";
    expect(text).toContain("Request changes recorded");
    expect(text).toContain("Ask for a revised proposal in chat.");
    // The server's refreshed projection is what is shown: the proposal is
    // superseded with the bounded reason, and the approved payload is the
    // original one, not a locally edited copy.
    const card = fx.q(".cp-proposal").textContent || "";
    expect(card).toContain("superseded");
    expect(card).toContain("Use another territory");
    expect(card).toContain("Acme");
    expect(has("#cp-proposal-approve")).toBe(false);
    fx.unmount();
  });

  it("reject requires a reason and records exactly it", async () => {
    const { fx, state } = await openInbox();
    await selectRow(fx, 0);
    fx.q<HTMLButtonElement>("#cp-proposal-reject").click();
    await fx.settle(5);
    const submit = fx.q<HTMLButtonElement>("#cp-proposal-reason-submit");
    expect(submit.disabled).toBe(true);
    submit.click();
    await fx.settle(5);
    expect(state.decideBodies).toHaveLength(0);

    const textarea = fx.q<HTMLTextAreaElement>("#cp-proposal-reason");
    textarea.value = "Wrong customer";
    textarea.dispatchEvent(new Event("input"));
    await fx.settle(5);
    submit.click();
    await fx.settle(20);

    expect(state.decideBodies).toHaveLength(1);
    expect(state.decideBodies[0]).toEqual({
      proposal_id: "NMTP-00001",
      decision: "reject",
      reason: "Wrong customer",
    });
    expect(state.executeBodies).toHaveLength(0);
    expect(fx.q("#cp-proposals").textContent).toContain("Rejected");
    expect(fx.q(".cp-proposal").textContent).toContain("Wrong customer");
    expect(has("#cp-proposal-approve")).toBe(false);
    fx.unmount();
  });

  it("hides decision controls on an expired proposal", async () => {
    const { fx } = await openInbox({ proposals: [expired()] });
    await selectRow(fx, 0);
    const text = fx.q("#cp-proposals").textContent || "";
    expect(text).toContain("expired");
    expect(has("#cp-proposal-approve")).toBe(false);
    expect(has("#cp-proposal-request-changes")).toBe(false);
    expect(has("#cp-proposal-reject")).toBe(false);
    expect(has("#cp-proposal-execute")).toBe(false);
    expect(text).toContain("This proposal expired");
    fx.unmount();
  });

  it("offers execute only for an approved executable proposal, after confirmation", async () => {
    const { fx, state } = await openInbox();
    await selectRow(fx, 0);
    expect(has("#cp-proposal-execute")).toBe(false);

    await selectRow(fx, 1);
    fx.q<HTMLButtonElement>("#cp-proposal-execute").click();
    await fx.settle(5);
    expect(state.executeBodies).toHaveLength(0);
    expect(fx.q("#cp-proposal-execute-confirm")).toBeTruthy();

    fx.q<HTMLButtonElement>("#cp-proposal-execute-cancel").click();
    await fx.settle(5);
    expect(state.executeBodies).toHaveLength(0);
    expect(has("#cp-proposal-execute-confirm")).toBe(false);

    fx.q<HTMLButtonElement>("#cp-proposal-execute").click();
    await fx.settle(5);
    fx.q<HTMLButtonElement>("#cp-proposal-execute-confirm").click();
    await fx.settle(20);

    expect(state.executeBodies).toEqual([{ proposal_id: "NMTP-00002" }]);
    expect(Object.keys(state.executeBodies[0])).toEqual(["proposal_id"]);
    const executeCall = proposalCalls(fx.calls, "execute_write_proposal")[0];
    expect(executeCall[1].method).toBe("POST");
    const text = fx.q("#cp-proposals").textContent || "";
    expect(text).toContain("Write executed: CUST-00001");
    expect(text).toContain("Audit corr-1");
    expect(text).toContain("modified");
    expect(has("#cp-proposal-execute")).toBe(false);
    fx.unmount();
  });

  it("collapses a stale, foreign or missing proposal to one message and no data", async () => {
    const { fx, state } = await openInbox();
    state.proposals = [];
    await selectRow(fx, 0);
    const text = fx.q("#cp-proposals").textContent || "";
    expect(text).toContain("Proposal not found.");
    expect(text).not.toContain("Create the Acme customer for the pilot");
    expect(fx.qa(".cp-proposal")).toHaveLength(0);
    expect(has("#cp-proposal-approve")).toBe(false);
    fx.unmount();
  });

  it("reports the compensating list failure, not the original read failure", async () => {
    const { fx } = await openInbox();
    fx.setFetch((url) => {
      if (url === apiUrl("get_write_proposal")) {
        return serverError("Proposal not found.");
      }
      if (url === apiUrl("list_write_proposals")) {
        return serverError("Proposals are unavailable right now.");
      }
      return jsonResp({ message: {} });
    });
    await selectRow(fx, 0);
    expect(proposalCalls(fx.calls, "get_write_proposal")).toHaveLength(1);
    expect(proposalCalls(fx.calls, "list_write_proposals")).toHaveLength(2);
    expect(fx.store.state.proposalsError).toBe(
      "Proposals are unavailable right now.",
    );
    const error = fx.q(".cp-history-error").textContent || "";
    expect(error).toContain("Proposals are unavailable right now.");
    expect(error).not.toContain("Proposal not found.");
    expect(fx.qa(".cp-proposal")).toHaveLength(0);
    fx.unmount();
  });

  it("keeps an actionable server label when the client clock says expired", async () => {
    const skewed: WriteProposalProjection = {
      ...expired(),
      proposal_id: "NMTP-00004",
      can_decide: true,
    };
    const { fx } = await openInbox({ proposals: [skewed] });
    const row = fx.q(".cp-proposal-row").textContent || "";
    expect(row).toContain("pending");
    expect(row).not.toContain("expired");
    await selectRow(fx, 0);
    // The server still allows the decision, so the control remains offered.
    expect(has("#cp-proposal-approve")).toBe(true);
    fx.unmount();
  });

  it("shows nothing when the list response is not the exact contract", async () => {
    const { fx } = await openInbox({
      proposals: [
        {
          ...pending,
          // Raw internal fields must never reach the row.
          actor: "Administrator",
          site: "other-site",
          payload: "secret",
        } as unknown as WriteProposalProjection,
        pending,
      ],
    });
    expect(fx.qa(".cp-proposal-row")).toHaveLength(1);
    const text = fx.q("#cp-proposals").textContent || "";
    expect(text).not.toContain("Administrator");
    expect(text).not.toContain("other-site");
    expect(text).not.toContain("secret");
    fx.unmount();
  });

  it("is absent from the standalone preview page", async () => {
    const { fx } = await openInbox({ preview: true });
    expect(document.querySelector("#cp-proposals-btn")).toBeNull();
    expect(document.querySelector("#cp-proposals")).toBeNull();
    expect(
      fx.calls.some(([url]) => url.includes("list_write_proposals")),
    ).toBe(false);
    fx.unmount();
  });
});
