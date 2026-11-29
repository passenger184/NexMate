import vue from "@vitejs/plugin-vue";
import { mkdtempSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { Script } from "node:vm";
import { build } from "vite";
import { afterEach, describe, expect, it, vi } from "vitest";

const frontendRoot = resolve(process.cwd(), "frontend");
const dirs: string[] = [];

afterEach(() => {
  vi.unstubAllGlobals();
  for (const path of dirs.splice(0)) {
    rmSync(path, { recursive: true, force: true });
  }
});

describe("single-IIFE production artifact", () => {
  it("builds, compiles as a classic script, and mounts once", async () => {
    const outDir = mkdtempSync(join(tmpdir(), "nexmate-iife-"));
    dirs.push(outDir);
    await build({
      configFile: false,
      root: frontendRoot,
      publicDir: false,
      define: {
        "process.env.NODE_ENV": JSON.stringify("production"),
      },
      plugins: [vue()],
      logLevel: "silent",
      build: {
        outDir,
        emptyOutDir: true,
        cssCodeSplit: false,
        lib: {
          entry: resolve(frontendRoot, "src/main.ts"),
          name: "NexMate",
          formats: ["iife"],
        },
        rollupOptions: {
          output: {
            // Vite's single-entry IIFE build already inlines dynamic imports.
            entryFileNames: "copilot.bundle.[hash].js",
            assetFileNames: "copilot.bundle.[hash][extname]",
          },
        },
      },
    });

    const output = readdirSync(outDir);
    expect(output.filter((name) => name.endsWith(".js"))).toHaveLength(1);
    expect(output.filter((name) => name.endsWith(".css"))).toHaveLength(1);
    const code = readFileSync(
      join(outDir, output.find((name) => name.endsWith(".js")) as string),
      "utf8",
    );
    expect(code).not.toMatch(/^\s*(import|export)\s/m);
    expect(code).not.toContain("process.env");
    expect(() => new Script(code)).not.toThrow();

    document.body.innerHTML = "";
    (window as unknown as { frappe: unknown }).frappe = {
      csrf_token: "test",
      boot: { copilot_settings: { capability: "employee" } },
    };
    vi.stubGlobal("fetch", () => new Promise(() => undefined));

    const run = (window as unknown as { eval(source: string): void }).eval;
    run.call(window, code);
    expect(document.querySelectorAll("#cp-root")).toHaveLength(1);
    expect(document.getElementById("cp-entry")).not.toBeNull();

    // A second Frappe route injection must not mount a second drawer.
    run.call(window, code);
    expect(document.querySelectorAll("#cp-root")).toHaveLength(1);

    // A host left behind by a failed mount is reused, not duplicated: the
    // guard must cover the mount target, not only the mounted root.
    document.getElementById("cp-root")?.remove();
    run.call(window, code);
    expect(document.querySelectorAll("#cp-root-host")).toHaveLength(1);
    expect(document.querySelectorAll("#cp-root")).toHaveLength(1);
  });
});
