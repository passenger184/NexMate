import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import Message from "../src/components/Message.vue";
import type { ChatMessage } from "../src/lib/types";

describe("assistant message inertness", () => {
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
