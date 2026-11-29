import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import Message from "../src/components/Message.vue";
import WriteProposalCard from "../src/components/WriteProposalCard.vue";
import type {
  ChatMessage,
  WriteProposalProjection,
} from "../src/lib/types";
import { asWriteProposal } from "../src/lib/writeProposal";
import { createFixture, deskRouter, jsonResp } from "./harness";

const pending: WriteProposalProjection = {
  proposal_id: "NMTP-00001",
  conversation_id: "NM-00001",
  schema_version: 1,
  policy_version: "2026-11-29.1",
  status: "pending",
  action: "create",
  doctype: "Customer",
  docname: null,
  reason: "Create the Acme customer for the pilot",
  expires_at: "2099-01-01T00:00:00+00:00",
  preview: {
    fields: { customer_name: "Acme", customer_type: "Company" },
    diff: [],
    validation: { draft_only: true, field_count: 2, warnings: [] },
  },
  decision: null,
  decision_reason: null,
  can_decide: true,
  can_execute: false,
};

function cardHtml(proposal: WriteProposalProjection): string {
  return mount(WriteProposalCard, { props: { proposal } }).html();
}

describe("durable write proposal card", () => {
  it("renders the server projection read-only, with no controls", async () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    const wrapper = mount(WriteProposalCard, { props: { proposal: pending } });
    const text = wrapper.text();
    expect(text).toContain("Draft business proposal");
    expect(text).toContain("pending");
    expect(text).toContain("create");
    expect(text).toContain("Customer");
    expect(text).toContain("Create the Acme customer for the pilot");
    expect(text).toContain("NMTP-00001");
    expect(text).toContain("customer_name");
    expect(text).toContain("Acme");
    expect(text).toContain("Nothing is written from this card");
    expect(wrapper.findAll("button")).toHaveLength(0);
    expect(wrapper.findAll("form")).toHaveLength(0);
    expect(fetchSpy).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("escapes hostile field values and never renders HTML", () => {
    const hostile: WriteProposalProjection = {
      ...pending,
      reason: "hostile <b>reason</b>",
      preview: {
        fields: {
          customer_name: '<img src=x onerror="alert(1)">',
          notes: "<script>window.pwned = 1</script>",
        },
        diff: [],
        validation: { draft_only: true, field_count: 2, warnings: [] },
      },
    };
    const wrapper = mount(WriteProposalCard, { props: { proposal: hostile } });
    const html = wrapper.html();
    expect(html).toContain("&lt;img");
    expect(html).toContain("&lt;script&gt;");
    expect(wrapper.find("img").exists()).toBe(false);
    expect(wrapper.find("script").exists()).toBe(false);
    expect((window as Window & { pwned?: number }).pwned).toBeUndefined();
    wrapper.unmount();
  });

  it("renders update diffs and derives expiry for an undecided proposal", () => {
    const expired: WriteProposalProjection = {
      ...pending,
      status: "pending",
      action: "update",
      docname: "CUST-1",
      expires_at: "2020-01-01T00:00:00+00:00",
      preview: {
        fields: {},
        diff: [{ fieldname: "customer_name", from: "Old", to: "New" }],
        validation: { draft_only: true, field_count: 1, warnings: ["w"] },
      },
    };
    const html = cardHtml(expired);
    expect(html).toContain("expired");
    expect(html).toContain("CUST-1");
    expect(html).toContain("customer_name");
    expect(html).toContain("Old");
    expect(html).toContain("New");
    expect(html).toContain("w");
  });

  it("labels approved and superseded states without controls", () => {
    const approved: WriteProposalProjection = {
      ...pending,
      status: "approved",
      decision: "approve",
      can_decide: false,
      can_execute: true,
    };
    const approvedWrapper = mount(WriteProposalCard, { props: { proposal: approved } });
    expect(approvedWrapper.attributes("role")).toBe("group");
    expect(approvedWrapper.attributes("aria-label")).toContain("NMTP-00001");
    expect(approvedWrapper.text()).toContain("approved");
    expect(approvedWrapper.findAll("button")).toHaveLength(0);
    approvedWrapper.unmount();

    const superseded: WriteProposalProjection = {
      ...pending,
      status: "superseded",
      can_decide: false,
    };
    const supersededWrapper = mount(WriteProposalCard, { props: { proposal: superseded } });
    expect(supersededWrapper.text()).toContain("superseded");
    expect(supersededWrapper.findAll("button")).toHaveLength(0);
    supersededWrapper.unmount();
  });

  it("shows a rejection reason without offering another decision", () => {
    const rejected: WriteProposalProjection = {
      ...pending,
      status: "rejected",
      decision: "reject",
      decision_reason: "Not the right customer",
      can_decide: false,
    };
    const wrapper = mount(WriteProposalCard, { props: { proposal: rejected } });
    expect(wrapper.text()).toContain("Not the right customer");
    expect(wrapper.text()).toContain("rejected");
    expect(wrapper.findAll("button")).toHaveLength(0);
    wrapper.unmount();
  });

  it("accepts only the exact bounded projection from the server", () => {
    expect(asWriteProposal(null)).toBeNull();
    expect(asWriteProposal([])).toBeNull();
    expect(asWriteProposal({})).toBeNull();
    expect(asWriteProposal(pending)).toEqual(pending);
  });

  it("rejects incomplete, extra-key and malformed projections", () => {
    const { decision: _decision, ...missingKey } = pending;
    const preview = pending.preview!;
    const validation = preview.validation!;
    const cases: unknown[] = [
      missingKey,
      { ...pending, unexpected: true },
      { ...pending, proposal_id: "" },
      { ...pending, status: "made_up" },
      { ...pending, action: "delete" },
      { ...pending, schema_version: "1" },
      { ...pending, conversation_id: 7 },
      { ...pending, decision: "execute" },
      { ...pending, can_decide: "yes" },
      { ...pending, preview: { ...preview, fields: [] } },
      { ...pending, preview: { ...preview, diff: [{}] } },
      { ...pending, preview: { ...preview, diff: [{ fieldname: "x", from: 1 }] } },
      // Comma-containing key names must not fool the exact-key comparison.
      { ...pending, preview: { ...preview, diff: [{ fieldname: "x", "from,to": 1 }] } },
      { ...pending, preview: { ...preview, diff: [{ "fieldname,from,to": 1 }] } },
      { ...pending, preview: { ...preview, validation: { ...validation, warnings: [1] } } },
      { ...pending, preview: { ...preview, validation: { ...validation, draft_only: "true" } } },
      { ...pending, preview: { ...preview, validation: { ...validation, field_count: 1.5 } } },
    ];
    for (const [index, value] of cases.entries()) {
      expect(asWriteProposal(value), `case ${index}`).toBeNull();
    }
  });
});

describe("assistant message proposal integration", () => {
  it("renders the projection returned by an authenticated Desk answer", async () => {
    const fixture = await createFixture(
      false,
      deskRouter({
        ask: () =>
          jsonResp({
            message: {
              answer: "A draft proposal is ready.",
              conversation_id: "NM-00001",
              mode: "employee",
              confidence: "high",
              route: "rag",
              sources: [],
              version_info: { status: "unavailable" },
              write_proposal: pending,
            },
          }),
      }),
    );
    fixture.send("create a customer named Acme");
    await fixture.settle(20);
    expect(fixture.q(".cp-proposal")).toBeTruthy();
    expect(fixture.q(".cp-proposal").textContent).toContain("NMTP-00001");
    expect(fixture.q("#cp-messages").textContent).toContain(
      "A draft proposal is ready.",
    );
    expect(fixture.q("#cp-messages").querySelectorAll("button.cp-btn").length).toBe(0);
    fixture.unmount();
  });

  it("renders no card when the server sends none", async () => {
    const fixture = await createFixture(false, deskRouter());
    fixture.send("how do I create a Sales Invoice?");
    await fixture.settle(20);
    expect(fixture.q("#cp-messages").querySelector(".cp-proposal")).toBeNull();
    fixture.unmount();
  });

  it("Message renders the card kind through the shared component", () => {
    const message: ChatMessage = {
      id: 1,
      role: "assistant",
      content: "Draft ready.",
      status: "done",
      card: { kind: "write_proposal", proposal: pending },
    };
    const wrapper = mount(Message, { props: { message } });
    expect(wrapper.find(".cp-proposal").exists()).toBe(true);
    expect(wrapper.findAll("button")).toHaveLength(0);
    wrapper.unmount();
  });
});
