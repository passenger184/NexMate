import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import HistoryPanel from "../src/components/HistoryPanel.vue";
import Message from "../src/components/Message.vue";
import { renderMarkdown } from "../src/lib/markdown";
import { useChatStore } from "../src/services/chatStore";
import type { ChatMessage } from "../src/lib/types";
import { createFixture, deskRouter, jsonResp } from "./harness";

describe("escape-first Markdown", () => {
  it("renders hostile markup as inert text", () => {
    const source =
      '<script>window.pwned = 1</script><img src=x onerror="alert(1)">bad answer';
    const html = renderMarkdown(source);
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("&lt;img");
    expect(html).not.toContain("<script");
    expect(html).not.toContain("<img");

    const wrapper = mount(Message, {
      props: {
        message: { id: 1, role: "assistant", content: source, status: "done" },
      },
    });
    expect(wrapper.find("script").exists()).toBe(false);
    expect(wrapper.find("img").exists()).toBe(false);
    expect(wrapper.text()).toContain("bad answer");
    expect((window as Window & { pwned?: number }).pwned).toBeUndefined();
    wrapper.unmount();
  });

  it("allows only HTTP(S) link targets", () => {
    const html = renderMarkdown(
      "[bad](javascript:alert(1)) [data](data:text/html,x) " +
        "[vb](vbscript:x) [file](file:///etc/passwd) " +
        "[ok](https://example.com/docs)",
    );
    expect(html).not.toContain('href="javascript:');
    expect(html).not.toContain('href="data:');
    expect(html).not.toContain('href="vbscript:');
    expect(html).not.toContain('href="file:');
    expect(html).toContain('href="https://example.com/docs"');
    expect(html).toContain('rel="noopener noreferrer"');
  });

  it("renders well-formed pipe tables inertly", () => {
    const html = renderMarkdown(
      "| Field | Value |\n|---|---|\n| name | <script>x</script> |",
    );
    expect(html).toContain("<table");
    expect(html).toContain("cp-table");
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script");
  });

  it("falls back to plain text for malformed and overbound tables", () => {
    const malformed = renderMarkdown(
      "Bad: | a | b |\n-|-|\n<script>window.pwned = 2</script>",
    );
    expect(malformed).not.toContain("<table");
    expect(malformed).not.toContain("<script");
    expect(malformed).toContain("&lt;script&gt;");

    const header = Array.from({ length: 13 }, (_, index) => `h${index}`).join(
      " | ",
    );
    const delimiter = Array.from({ length: 13 }, () => "---").join(" | ");
    const overbound = renderMarkdown(`| ${header} |\n| ${delimiter} |`);
    expect(overbound).not.toContain("<table");
    expect(overbound).toContain("h0");
  });

  it("keeps table rows bounded at 50", () => {
    const rows = Array.from({ length: 55 }, (_, index) => `| ${index} | v |`);
    const html = renderMarkdown(
      `| Field | Value |\n|---|---|\n${rows.join("\n")}`,
    );
    const body = html.match(/<tbody>[\s\S]*?<\/tbody>/)?.[0] || "";
    expect((body.match(/<tr>/g) || []).length).toBe(50);
  });

  it("preserves nested list structure", () => {
    const html = renderMarkdown(
      "Steps:\n1. create it\n   - pick a type\n   - set a name\n2. save it",
    );
    expect(html).toContain("<ol>");
    expect(html).toMatch(/<li>[^<]*<ul>/);
    expect(html).not.toContain("<p></p>");
  });

  it("neutralizes literal sentinel collisions without throwing", () => {
    const plain = "\u0000BLOCK0\u0000 literal \u0000BLOCK99\u0000 text";
    const html = renderMarkdown(plain);
    expect(html).toContain("BLOCK0");
    expect(html).toContain("BLOCK99");
    expect(html).not.toContain("\u0000");
    expect(html).not.toContain("cp-code");

    const mixed = renderMarkdown(
      "literal \u0000BLOCK0\u0000 remains\n\n```js\nconst ok = true;\n```",
    );
    expect(mixed).toContain("BLOCK0");
    expect(mixed).toContain("cp-code");
    expect(mixed).toContain("const ok = true;");
  });
});

describe("hostile channels", () => {
  it("History snippets render hostile markup inert", () => {
    const store = useChatStore();
    store.state.historyOpen = true;
    store.state.history = [
      {
        id: "NM-hostile",
        created: "2026-11-28T10:00:00",
        snippet: '<img src=x onerror="alert(1)">evil snippet',
      },
    ];
    const wrapper = mount(HistoryPanel);
    expect(wrapper.text()).toContain("evil snippet");
    expect(wrapper.html()).toContain("&lt;img");
    expect(wrapper.find("img").exists()).toBe(false);
    expect((window as Window & { pwned?: number }).pwned).toBeUndefined();
    wrapper.unmount();
  });

  it("Streamed deltas render hostile markup inert", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        ask: () => new Promise(() => undefined),
      }),
    );
    await fx.settle(30);
    const cid = fx.store.state.conversationId as string;
    fx.send("hostile delta please");
    await fx.settle(5);
    fx.emit("nexmate_chat_delta", {
      conversation_id: cid,
      kind: "delta",
      text: '<script>window.pwned=1</script><img src=x onerror=alert(2)>bad delta text',
    });
    await fx.settle(15);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("bad delta text");
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script");
    expect(html).not.toContain("<img");
    expect((window as Window & { pwned?: number }).pwned).toBeUndefined();
    fx.unmount();
  });

  it("Restored turns render hostile markup inert", async () => {
    const fx = await createFixture(
      false,
      deskRouter({
        start_conversation: () =>
          jsonResp({ message: { conversation_id: "NM-00H07" } }),
        get_conversation: () =>
          jsonResp({
            message: {
              conversation_id: "NM-00H07",
              turns: [
                { role: "user", content: "q" },
                {
                  role: "assistant",
                  content:
                    "<img src=x onerror=alert(3)>hostile answer text",
                },
              ],
            },
          }),
      }),
      { seed: { "copilot.conversation": "NM-00H07" } },
    );
    await fx.settle(30);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("hostile answer text");
    expect(html).toContain("&lt;img");
    expect(html).not.toContain("<img");
    fx.unmount();
  });
});

describe("long-answer fixture", () => {
  it("records bounded render cost for a long answer (no improvement claim)", () => {
    const paragraphs = Array.from(
      { length: 400 },
      (_, index) =>
        `Paragraph ${index} with \`inline_code_${index}\` and **bold** text for the renderer.`,
    );
    const source = `# Long answer\n\n${paragraphs.join("\n\n")}`;
    const message: ChatMessage = {
      id: 1,
      role: "assistant",
      content: source,
      status: "done",
    };

    const startRender = performance.now();
    const html = renderMarkdown(source);
    const renderMs = performance.now() - startRender;

    const startMount = performance.now();
    const wrapper = mount(Message, { props: { message } });
    const mountMs = performance.now() - startMount;

    // Recorded, not a claimed improvement over the legacy bundle.
    console.log(
      `long-answer fixture: renderMarkdown ${renderMs.toFixed(1)}ms, ` +
        `mount ${mountMs.toFixed(1)}ms, ${source.length} chars, ` +
        `${html.length} html chars`,
    );

    expect(html).toContain("Paragraph 399");
    expect(html).not.toContain("<script");
    expect(wrapper.text()).toContain("Paragraph 399");
    expect(renderMs + mountMs).toBeLessThan(3000);
    wrapper.unmount();
  });
});
