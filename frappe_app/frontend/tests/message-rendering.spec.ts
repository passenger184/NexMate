import { describe, expect, it } from "vitest";
import { formatHistoryDate } from "../src/lib/format";
import {
  createFixture,
  jsonResp,
  routeBody,
  servedSources,
  source,
  type FetchImpl,
} from "./harness";

const RICH_ANSWER =
  "Do `frappe.call` like so:\n\n```python\nfrappe.call()\n```\nSee [1].";

const richRouter: FetchImpl = (url) =>
  url.endsWith("/orchestrate")
    ? jsonResp({
        answer: RICH_ANSWER,
        confidence: "high",
        route: "rag",
        route_how: "classifier",
        sources: [
          {
            title: "tools/search.py",
            section: "Search",
            url_or_path: "tools/search.py",
          },
          {
            title: "ARCHITECTURE.md",
            section: "Target",
            url_or_path: "https://docs.example.com/a",
          },
        ],
        version_info: {
          status: "live",
          frappe: "16.31.0",
          erpnext: "16.32.3",
        },
      })
    : jsonResp({}, false, 500);

async function ask(router: FetchImpl = richRouter, question = "how?") {
  const fx = await createFixture(true, router);
  fx.send(question);
  await fx.settle(15);
  return fx;
}

describe("answer rendering", () => {
  it("history dates render human-readable, never raw ISO", () => {
    const sample = formatHistoryDate("2026-11-28T17:51:49.327090");
    expect(typeof formatHistoryDate).toBe("function");
    expect(sample).not.toBe("");
    expect(sample).not.toBe("2026-11-28T17:51:49.327090");
    expect(sample).not.toContain("T17");
    expect(formatHistoryDate("")).toBe("");
    expect(formatHistoryDate("not-a-date")).toBe("not-a-date");
  });

  it("confidence is checkmark row, not badge or banner", async () => {
    const fx = await ask();
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain('class="cp-conf cp-conf-high"');
    expect(html).toContain('class="cp-check"');
    expect(html).toContain("high confidence");
    expect(html).not.toContain("cp-badge");
    expect(html).not.toContain("cp-callout");
    fx.unmount();
  });

  it("route chip has no middle dot", async () => {
    const fx = await ask();
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("via rag (classifier)");
    expect(html).not.toContain("rag ·");
    fx.unmount();
  });

  it("no middle dots anywhere", async () => {
    const fx = await ask();
    expect(fx.q("#cp-messages").innerHTML).not.toContain(" · ");
    fx.unmount();
  });

  it("pills carry [n] path in mono", async () => {
    const fx = await ask();
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("cp-pill-path");
    expect(html).toContain("[1]");
    expect(html).toContain("tools/search.py");
    fx.unmount();
  });

  it("http pill renders as link", async () => {
    const fx = await ask();
    const html = fx.q("#cp-messages").innerHTML;
    expect(/<a[^>]*class="cp-pill"/.test(html)).toBe(true);
    const link = fx.q<HTMLAnchorElement>('a.cp-pill[href="https://docs.example.com/a"]');
    expect(link.target).toBe("_blank");
    expect(link.rel).toContain("noopener");
    fx.unmount();
  });

  it("version line comma-joined", async () => {
    const fx = await ask();
    const text = (fx.q(".cp-versionline").textContent || "").replace(/\s+/g, " ").trim();
    expect(text).toBe("live: Frappe 16.31.0, ERPNext 16.32.3");
    fx.unmount();
  });

  it("code block has copy button", async () => {
    const fx = await ask();
    expect(fx.q("#cp-messages").innerHTML).toContain('class="cp-copy"');
    expect(fx.q(".cp-code-head").textContent).toContain("python");
    fx.unmount();
  });

  it("no uppercase-tracking styles inline", async () => {
    const fx = await ask();
    expect(/text-transform/i.test(fx.q("#cp-messages").innerHTML)).toBe(false);
    fx.unmount();
  });

  it("pills precede confidence row in DOM order", async () => {
    const fx = await ask();
    const html = fx.q("#cp-messages").innerHTML;
    expect(html.indexOf("cp-pills")).toBeGreaterThan(-1);
    expect(html.indexOf("cp-pills")).toBeLessThan(html.indexOf("cp-conf"));
    fx.unmount();
  });

  it("answer actions row offers copy and regenerate", async () => {
    const fx = await ask();
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("cp-actionrow");
    expect(html).toContain("Regenerate");
    expect(html).toContain("Copy");
    fx.unmount();
  });

  it("diff rows carry gutter spans", async () => {
    const fx = await createFixture(true, (url) =>
      url.endsWith("/tools/propose_edit")
        ? jsonResp({
            proposal_id: "abc123",
            path: "x.py",
            diff: "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old()\n+new()\n",
            expires_minutes: 15,
          })
        : jsonResp({}, false, 500),
    );
    fx.send("/edit x.py :: old() :: new() :: reason here ok");
    await fx.settle(15);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain('class="cp-gutter"');
    expect(html).toContain("cp-diff-add");
    expect(html).toContain("cp-diff-del");
    fx.unmount();
  });

  it("write-card title not uppercased", async () => {
    const fx = await createFixture(true, (url) =>
      url.endsWith("/tools/erpnext_write/propose")
        ? jsonResp({
            proposal_id: "w1",
            action: "create",
            doctype: "Customer",
            name: "",
            preview: { body: { a: 1 } },
            reason: "r",
            expires_minutes: 15,
            env_label: "staging",
          })
        : jsonResp({}, false, 500),
    );
    fx.send('/newdoc Customer {"a": 1} :: reason here ok');
    await fx.settle(15);
    const title = fx.q(".cp-card-title");
    expect(title.textContent).toContain("Proposed");
    expect(title.textContent).not.toContain("PROPOSED");
    const rule = (source("frontend/src/styles/copilot.css").match(
      /#cp-root \.cp-card-title\s*\{[\s\S]*?\}/,
    ) || [""])[0];
    expect(rule).not.toMatch(/text-transform/i);
    fx.unmount();
  });

  it("approve adds sweep + committed ref", async () => {
    const fx = await createFixture(true, (url, init) => {
      if (url.endsWith("/tools/propose_edit")) {
        return jsonResp({
          proposal_id: "abc123",
          path: routeBody(init).path,
          diff: "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old()\n+new()\n",
          expires_minutes: 15,
        });
      }
      if (url.endsWith("/tools/apply_edit")) {
        return jsonResp({ commit_hash: "a1b2c3d" });
      }
      return jsonResp({}, false, 500);
    });
    fx.send("/edit x.py :: old() :: new() :: reason here ok");
    await fx.settle(15);
    fx.q<HTMLButtonElement>(".cp-btn-primary").click();
    await fx.settle(15);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("cp-sweep");
    expect(html).toContain("a1b2c3d");
    fx.unmount();
  });

  it("write card shows lowercase mono action", async () => {
    const fx = await createFixture(true, (url) =>
      url.endsWith("/tools/erpnext_write/propose")
        ? jsonResp({
            proposal_id: "w1",
            action: "create",
            doctype: "Customer",
            name: "",
            preview: { body: { a: 1 } },
            reason: "r",
            expires_minutes: 15,
            env_label: "staging",
          })
        : jsonResp({}, false, 500),
    );
    fx.send('/newdoc Customer {"a": 1} :: reason here ok');
    await fx.settle(15);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("<code>create</code>");
    expect(html).not.toContain("CREATE");
    fx.unmount();
  });

  it("server error shows HTTP detail only", async () => {
    const fx = await createFixture(true, () =>
      jsonResp({ detail: "No such file inside the project: 'x'" }, false, 404),
    );
    fx.send("another question here");
    await fx.settle(15);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("Request failed (HTTP 404)");
    expect(html).toContain("No such file");
    expect(html).not.toContain("Can’t reach");
    fx.unmount();
  });

  it("send is icon-only accent arrow, not a filled Send button", async () => {
    const fx = await createFixture(true, richRouter);
    const sendHtml = fx.q("#cp-send").innerHTML;
    expect(sendHtml).toContain("<svg");
    expect(sendHtml).not.toContain(">Send<");
    fx.unmount();
  });

  it("header title shows the NexMate product name", async () => {
    const fx = await createFixture(true, richRouter);
    const header = fx.q("#cp-header").innerHTML;
    expect(header).toContain(">NexMate<");
    expect(/ERPNext copilot/i.test(header)).toBe(false);
    fx.unmount();
  });

  it("no orange/teal/rust hexes or second accent anywhere served", async () => {
    const served = servedSources();
    expect(/#E3A23C|#4FA989|#D9764A|#2490ef/i.test(served)).toBe(false);
  });

  it("low confidence is quiet inline danger row", async () => {
    const fx = await createFixture(true, (url) =>
      url.endsWith("/orchestrate")
        ? jsonResp({
            answer: "I don't have a confident answer.",
            confidence: "low",
            route: "rag",
            route_how: "classifier",
            sources: [{ title: "x.py", section: "s", url_or_path: "x.py" }],
            version_info: { status: "unknown" },
          })
        : jsonResp({}, false, 500),
    );
    fx.send("vague thing here");
    await fx.settle(15);
    const html = fx.q("#cp-messages").innerHTML;
    expect(html).toContain("cp-conf-low");
    expect(html).toContain("low confidence");
    expect(html).not.toContain("cp-callout");
    expect(html).not.toContain("cp-error-banner");
    fx.unmount();
  });

  const nestedRouter: FetchImpl = (url) =>
    url.endsWith("/orchestrate")
      ? jsonResp({
          answer:
            "Steps:\n1. create it\n   - pick a type\n   - set a name\n2. save it\n\nDone [1].",
          confidence: "high",
          route: "rag",
          route_how: "classifier",
          sources: [{ title: "x", section: "s", url_or_path: "x" }],
          version_info: { status: "unknown" },
        })
      : jsonResp({}, false, 500);

  async function nestedHtml(): Promise<string> {
    const fx = await ask(nestedRouter, "how do I nest things here");
    const html = fx.q("#cp-messages").innerHTML;
    fx.unmount();
    return html;
  }

  it("nested bullets produce a nested list, not a flat one", async () => {
    const html = await nestedHtml();
    expect((html.match(/<ul>/g) || []).length).toBeGreaterThanOrEqual(1);
    expect(/<li>[^<]*<ul>/.test(html)).toBe(true);
  });

  it("no blank filler paragraphs around lists", async () => {
    expect(await nestedHtml()).not.toContain("<p></p>");
  });

  it("ordered items keep their order in one list", async () => {
    const html = await nestedHtml();
    expect(
      /<ol>[\s\S]*<li>create it[\s\S]*<li>save it<\/li>[\s\S]*<\/ol>/.test(
        html.replace(/<ul>[\s\S]*?<\/ul>/g, ""),
      ),
    ).toBe(true);
  });

  it("short input is sent to the backend, not blocked", async () => {
    let fetched: Record<string, unknown> | null = null;
    const fx = await createFixture(true, (url, init) => {
      if (!url.endsWith("/orchestrate")) return jsonResp({}, false, 500);
      fetched = routeBody(init);
      return jsonResp({
        answer: "Hey there!",
        confidence: "high",
        route: "smalltalk",
        route_how: "classifier",
        sources: [],
        version_info: { status: "unknown" },
      });
    });
    fx.send("hi");
    await fx.settle(15);
    expect(fetched).not.toBeNull();
    expect(fetched!.question).toBe("hi");
    fx.unmount();
  });

  it("no length-validation note appears", async () => {
    const fx = await createFixture(true, richRouter);
    const before = fx.qa(".cp-systemnote").length;
    fx.send("hi");
    await fx.settle(15);
    expect(fx.qa(".cp-systemnote")).toHaveLength(before);
    fx.unmount();
  });
});
