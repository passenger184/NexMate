import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import EditCard from "../src/components/EditCard.vue";
import WriteCard from "../src/components/WriteCard.vue";
import type { EditProposal, WriteProposal } from "../src/lib/types";
import { deskScope } from "./harness";

const edit: EditProposal = {
  proposal_id: "stale-edit",
  path: "synthetic.py",
  diff: "-old\n+new",
  expires_minutes: 15,
};

const write: WriteProposal = {
  proposal_id: "stale-write",
  action: "create",
  doctype: "Customer",
  name: "",
  env_label: "staging",
  preview: { body: {} },
  reason: "synthetic",
  expires_minutes: 15,
};

describe("Desk approval cards are non-executable", () => {
  it("Desk renderEditCard has no executable approve or reject controls", async () => {
    deskScope();
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    const wrapper = mount(EditCard, { props: { proposal: edit } });
    await wrapper.vm.$nextTick();
    expect(wrapper.html()).toContain("unavailable in Desk");
    expect(wrapper.findAll("button")).toHaveLength(0);
    expect(wrapper.html()).not.toContain("cp-committed");
    expect(wrapper.html()).not.toContain("cp-rejected");
    await wrapper.trigger("click");
    await wrapper.find(".cp-card").trigger("click");
    expect(fetchSpy).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("Desk renderWriteCard has no executable approve or reject controls", async () => {
    deskScope();
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    const wrapper = mount(WriteCard, { props: { proposal: write } });
    await wrapper.vm.$nextTick();
    expect(wrapper.html()).toContain("unavailable in Desk");
    expect(wrapper.findAll("button")).toHaveLength(0);
    expect(wrapper.html()).not.toContain("cp-committed");
    expect(wrapper.html()).not.toContain("cp-rejected");
    await wrapper.trigger("click");
    await wrapper.find(".cp-card").trigger("click");
    expect(fetchSpy).not.toHaveBeenCalled();
    wrapper.unmount();
  });
});
