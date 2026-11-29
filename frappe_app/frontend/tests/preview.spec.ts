import { describe, expect, it } from "vitest";
import { createFixture, jsonResp } from "./harness";

const previewRouter = () =>
  jsonResp({ answer: "answer", confidence: "high", route: "rag", sources: [] });

describe("preview fixture shell", () => {
  it("panel starts closed", async () => {
    const fx = await createFixture(true, previewRouter);
    const panel = fx.q("#cp-panel");
    expect(panel.classList.contains("cp-closed")).toBe(true);
    expect(panel.classList.contains("cp-open")).toBe(false);
    fx.unmount();
  });

  it("toggle opens panel", async () => {
    const fx = await createFixture(true, previewRouter);
    fx.q<HTMLButtonElement>("#cp-toggle").click();
    await fx.settle();
    const panel = fx.q("#cp-panel");
    expect(panel.classList.contains("cp-open")).toBe(true);
    expect(panel.classList.contains("cp-closed")).toBe(false);
    fx.unmount();
  });

  it("empty state chips present", async () => {
    const fx = await createFixture(true, previewRouter);
    expect(fx.qa(".cp-suggestion")).toHaveLength(4);
    expect(fx.q(".cp-empty-title").textContent).toContain(
      "Your ERP workspace, with an AI companion.",
    );
    fx.unmount();
  });
});
