import { describe, expect, it } from "vitest";
import { createFixture, deskRouter } from "./harness";

const COMMANDS = ["/read", "/search", "/explain", "/edit", "/newdoc", "/editdoc"];

async function refuse(command: string, suffix: string) {
  const fx = await createFixture(false, deskRouter());
  await fx.settle(30);
  const before = fx.calls.length;
  fx.send(command + suffix);
  await fx.settle(20);
  const last = fx.q("#cp-messages").lastElementChild;
  return { fx, before, last };
}

describe("Desk slash-command refusal", () => {
  for (const command of COMMANDS) {
    it(`Desk refuses ${command} bare locally`, async () => {
      const { fx, before, last } = await refuse(command, "");
      expect(fx.calls.length).toBe(before);
      expect(last?.innerHTML).toContain("unavailable in Desk");
      expect(last?.textContent).toContain(
        "This action is unavailable in Desk. Chat is available.",
      );
      fx.unmount();
    });

    it(`Desk refuses ${command} with arguments locally`, async () => {
      const { fx, before, last } = await refuse(
        command,
        " synthetic arguments",
      );
      expect(fx.calls.length).toBe(before);
      expect(last?.innerHTML).toContain("unavailable in Desk");
      expect(last?.textContent).toContain(
        "This action is unavailable in Desk. Chat is available.",
      );
      fx.unmount();
    });
  }
});
