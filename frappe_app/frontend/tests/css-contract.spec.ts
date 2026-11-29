import { describe, expect, it } from "vitest";
import { source } from "./harness";

const raw = source("frontend/src/styles/copilot.css");
const css = raw.replace(/\/\*[\s\S]*?\*\//g, "");

describe("scoped stylesheet contract", () => {
  it("CSS defines no global element or :root selectors", () => {
    expect(/(^|[;{}])\s*(body|html|:root)\s*[,{]/m.test(css)).toBe(false);
    expect(/:root\s*\{/.test(css)).toBe(false);
  });

  it("Core drawer rules are scoped under the NexMate root", () => {
    expect(/#cp-root\s+#cp-panel\s*[,{]/.test(css)).toBe(true);
    expect(/#cp-root\s+#cp-messages\s*[,{]/.test(css)).toBe(true);
    expect(/#cp-root\s+#cp-input\s*[,{]/.test(css)).toBe(true);
  });

  it("No unscoped #cp-* rule blocks outside the root", () => {
    expect(
      /(^|[;{}])\s*#cp-(panel|messages|input|header|composer|history)\s*[,{]/.test(
        css,
      ),
    ).toBe(false);
  });

  it("Dark theme is the NexMate attribute, never the Desk theme", () => {
    expect(/#cp-root\[data-nx-theme="dark"\]/.test(css)).toBe(true);
    expect(css.includes("[data-theme")).toBe(false);
    expect(css.includes("data-theme=")).toBe(false);
  });

  it("Reduced motion is honored", () => {
    expect(/prefers-reduced-motion/.test(css)).toBe(true);
    const media = (css.match(/@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[\s\S]*?\n\}/) || [""])[0];
    expect(media).toContain(".cp-fade-enter-active");
    expect(media).toContain("transition: none");
  });

  it("Menu Transition classes are scoped under the NexMate root", () => {
    expect(/#cp-root\s+\.cp-fade-enter-active/.test(css)).toBe(true);
    expect(/#cp-root\s+\.cp-fade-enter-from/.test(css)).toBe(true);
  });

  it("Preview launcher exception uses explicit literals (it sits outside the root)", () => {
    const rule = (css.match(/#cp-toggle\s*\{[\s\S]*?\}/) || [""])[0];
    expect(rule).toContain("#1C2033");
    expect(rule).not.toContain("var(--nx-");
  });
});
