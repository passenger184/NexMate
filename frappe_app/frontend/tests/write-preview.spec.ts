import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import Message from "../src/components/Message.vue";
import WriteCard from "../src/components/WriteCard.vue";
import type { ChatMessage, WriteProposal } from "../src/lib/types";
import { source } from "./harness";

const hostileProposal: WriteProposal = {
  proposal_id: "w-hostile",
  action: "create",
  doctype: "Customer",
  name: "",
  preview: {
    body: {
      customer_name: '<img src=x onerror="alert(1)">',
      script: "<script>window.pwned = 3</script>",
    },
  },
  reason: "hostile <b>payload</b>",
  expires_minutes: 15,
  env_label: "staging",
};

describe("write preview inertness", () => {
  it("hostile write-preview payload renders as text, never HTML", () => {
    const wrapper = mount(WriteCard, {
      props: { proposal: hostileProposal },
    });
    const preview = wrapper.find(".cp-writepreview");
    expect(preview.exists()).toBe(true);
    expect(preview.text()).toContain("<img");
    expect(preview.text()).toContain("<script>");
    expect(preview.element.innerHTML).toContain("&lt;img");
    expect(preview.element.innerHTML).not.toContain("<img");
    expect(wrapper.find("img").exists()).toBe(false);
    expect(wrapper.find("script").exists()).toBe(false);
    expect((window as Window & { pwned?: number }).pwned).toBeUndefined();
    expect(wrapper.find(".cp-card-title code").text()).toBe("create");
    // The card is mounted outside the preview fixture here, so Desk must not
    // expose executable approve/reject controls.
    expect(wrapper.findAll("button")).toHaveLength(0);
    expect(wrapper.text()).toContain("unavailable in Desk");
    // The only audited raw-HTML boundary in the tree is MarkdownBody.vue.
    expect(source("frontend/src/components/WriteCard.vue")).not.toContain(
      "v-html",
    );
    wrapper.unmount();
  });

  it("keeps hostile streamed text inert in an assistant message", () => {
    const message: ChatMessage = {
      id: 1,
      role: "assistant",
      content:
        '<script>window.pwned = 4</script><img src=x onerror=alert(2)>partial',
      status: "streaming",
    };
    const wrapper = mount(Message, { props: { message } });
    expect(wrapper.text()).toContain("partial");
    expect(wrapper.find("script").exists()).toBe(false);
    expect(wrapper.find("img").exists()).toBe(false);
    expect((window as Window & { pwned?: number }).pwned).toBeUndefined();
    wrapper.unmount();
  });
});
