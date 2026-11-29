import {
  mkdtempSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ASSET_KEYS,
  assertViteManifest,
  clearFrappeAssetCache,
  mergeAssetsManifest,
  readManifest,
  writeJsonAtomic,
} from "../../build/frappe-assets";

const dirs: string[] = [];

function tempDir(): string {
  const path = mkdtempSync(join(tmpdir(), "nexmate-assets-"));
  dirs.push(path);
  return path;
}

function site(root: string, name: string): void {
  mkdirSync(join(root, "sites", name), { recursive: true });
  writeFileSync(join(root, "sites", name, "site_config.json"), "{}", "utf8");
}

afterEach(() => {
  for (const path of dirs.splice(0)) {
    rmSync(path, { recursive: true, force: true });
  }
  delete process.env.NEXMATE_SKIP_FRAPPE_CACHE_FLUSH;
  delete process.env.FRAPPE_BENCH_BIN;
});

describe("Frappe asset manifest", () => {
  it("merges NexMate keys without dropping unrelated app entries", () => {
    const existing = {
      "app.js": "/assets/app/app.js",
      [ASSET_KEYS.js]: "/assets/erpnext_ai_copilot/legacy.js",
    };
    const merged = mergeAssetsManifest(
      existing,
      "copilot.bundle.ABC.js",
      "copilot.bundle.DEF.css",
    );
    expect(merged["app.js"]).toBe("/assets/app/app.js");
    expect(merged[ASSET_KEYS.js]).toBe(
      "/assets/erpnext_ai_copilot/dist/copilot.bundle.ABC.js",
    );
    expect(merged[ASSET_KEYS.css]).toBe(
      "/assets/erpnext_ai_copilot/dist/copilot.bundle.DEF.css",
    );
    // Input is not mutated.
    expect(existing[ASSET_KEYS.js]).toBe(
      "/assets/erpnext_ai_copilot/legacy.js",
    );
  });

  it("rejects non-Vite and legacy asset targets", () => {
    expect(() =>
      assertViteManifest(
        mergeAssetsManifest({}, "copilot.bundle.ABC.js", "copilot.bundle.DEF.css"),
      ),
    ).not.toThrow();
    expect(() =>
      assertViteManifest({
        [ASSET_KEYS.js]: "/assets/erpnext_ai_copilot/legacy/copilot.legacy.js",
        [ASSET_KEYS.css]: "/assets/erpnext_ai_copilot/dist/copilot.bundle.DEF.css",
      }),
    ).toThrow(/does not resolve to a Vite \/dist\/ hash/);
    expect(() =>
      assertViteManifest({
        [ASSET_KEYS.js]: "/assets/erpnext_ai_copilot/dist/copilot.bundle.ABC.js",
      }),
    ).toThrow(/does not resolve/);
  });

  it("writes assets.json atomically and preserves existing keys", () => {
    const root = tempDir();
    const path = join(root, "sites", "assets", "assets.json");
    mkdirSync(join(root, "sites", "assets"), { recursive: true });
    writeFileSync(
      path,
      JSON.stringify({ "app.js": "/assets/app/app.js" }),
      "utf8",
    );
    const merged = mergeAssetsManifest(
      readManifest(path),
      "copilot.bundle.ABC.js",
      "copilot.bundle.DEF.css",
    );
    writeJsonAtomic(path, merged);

    const written = JSON.parse(readFileSync(path, "utf8")) as Record<
      string,
      string
    >;
    expect(written["app.js"]).toBe("/assets/app/app.js");
    expect(written[ASSET_KEYS.js]).toContain("/dist/copilot.bundle.ABC.js");
    expect(
      readdirSync(join(root, "sites", "assets")).filter((name) =>
        name.endsWith(".tmp"),
      ),
    ).toEqual([]);
  });
});

describe("Frappe asset cache flush", () => {
  it("targets the shared assets_json key once per site", () => {
    const root = tempDir();
    site(root, "frontend");
    const spawn = vi.fn().mockReturnValue({ status: 0 });
    clearFrappeAssetCache(root, spawn);
    expect(spawn).toHaveBeenCalledTimes(1);
    const [command, args] = spawn.mock.calls[0] as [string, string[]];
    expect(command).toBe("bench");
    expect(args).toEqual([
      "--site",
      "frontend",
      "execute",
      "frappe.cache.delete_value",
      "--args",
      '["assets_json"]',
    ]);
  });

  it("falls back to clear-cache when the targeted delete fails", () => {
    const root = tempDir();
    site(root, "frontend");
    const spawn = vi
      .fn()
      .mockReturnValueOnce({ status: 1 })
      .mockReturnValueOnce({ status: 0 });
    clearFrappeAssetCache(root, spawn);
    expect(spawn).toHaveBeenCalledTimes(2);
    expect((spawn.mock.calls[1] as [string, string[]])[1]).toEqual([
      "--site",
      "frontend",
      "clear-cache",
    ]);
  });

  it("honors the explicit skip flag and a missing sites directory", () => {
    const root = tempDir();
    site(root, "frontend");
    process.env.NEXMATE_SKIP_FRAPPE_CACHE_FLUSH = "1";
    const skipped = vi.fn();
    clearFrappeAssetCache(root, skipped);
    expect(skipped).not.toHaveBeenCalled();

    delete process.env.NEXMATE_SKIP_FRAPPE_CACHE_FLUSH;
    const empty = tempDir();
    const absent = vi.fn();
    clearFrappeAssetCache(empty, absent);
    expect(absent).not.toHaveBeenCalled();
  });
});
