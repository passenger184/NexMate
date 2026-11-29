import { describe, expect, it } from "vitest";
import { createFixture, deskRouter } from "./harness";

async function pill(
  bootCapability: "employee" | "developer" = "employee",
  seed: Record<string, string> | null = null,
) {
  const fx = await createFixture(false, deskRouter(), { bootCapability, seed });
  await fx.settle(30);
  return fx;
}

describe("capability pill", () => {
  it("Capability control is a visible text pill in the composer footer", async () => {
    const fx = await pill();
    const button = fx.q("#cp-cap-btn");
    expect(button).not.toBeNull();
    expect(button.getAttribute("aria-label")).toBe("NexMate capability: Employee");
    expect(fx.q("#cp-cap-label").textContent).toBe("Employee");
    expect(fx.q("#cp-header").innerHTML).not.toContain("cp-cap");
    fx.unmount();
  });

  it("Desk capability pill lives in the composer, labeled from boot", async () => {
    const fx = await pill("employee", { "copilot.mode": "developer" });
    expect(fx.q("#cp-cap")).not.toBeNull();
    expect(document.querySelector("#cp-mode-pill")).toBeNull();
    expect(
      fx.q("#cp-cap-btn").parentElement?.parentElement?.parentElement?.id,
    ).toBe("cp-composer");
    expect(fx.q("#cp-cap-btn").getAttribute("aria-label")).toBe(
      "NexMate capability: Employee",
    );
    expect(localStorage.getItem("copilot.mode")).toBe("employee");
    expect(fx.q("#cp-composer").innerHTML).toContain("cp-cap");
    fx.unmount();
  });

  it("Desk capability dropdown explains without offering a switch", async () => {
    const fx = await pill();
    fx.q<HTMLButtonElement>("#cp-cap-btn").click();
    await fx.settle();
    const menu = fx.q("#cp-cap-menu");
    expect(menu.classList.contains("cp-show")).toBe(true);
    expect(menu.innerHTML).toContain("DocType schema");
    expect(menu.innerHTML).toContain("Developer Role Rule");
    expect(menu.innerHTML).toContain("never widens");
    expect(menu.querySelector("select")).toBeNull();
    fx.unmount();
  });
});
