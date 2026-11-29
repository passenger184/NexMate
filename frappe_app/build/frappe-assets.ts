/** Pure Frappe asset-manifest helpers used by the Vite build plugin.
 *
 * Kept separate from `vite.config.ts` so the merge, assertion, atomic write
 * and cache-flush behavior can be unit-tested without running a build.
 */
import { spawnSync } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  renameSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { basename, join, resolve } from "node:path";

export const APP_NAME = "erpnext_ai_copilot";
export const ASSET_KEYS = {
  js: "copilot.bundle.js",
  css: "copilot.bundle.css",
} as const;

export interface Manifest {
  [key: string]: string;
}

export function mergeAssetsManifest(
  existing: unknown,
  jsFile: string,
  cssFile: string,
): Manifest {
  const merged: Manifest =
    existing && typeof existing === "object" && !Array.isArray(existing)
      ? { ...(existing as Manifest) }
      : {};
  merged[ASSET_KEYS.js] = `/assets/${APP_NAME}/dist/${jsFile}`;
  merged[ASSET_KEYS.css] = `/assets/${APP_NAME}/dist/${cssFile}`;
  return merged;
}

export function assertViteManifest(manifest: Manifest): void {
  for (const key of Object.values(ASSET_KEYS)) {
    const value = manifest[key];
    if (
      typeof value !== "string" ||
      !value.startsWith(`/assets/${APP_NAME}/dist/`) ||
      value.includes("/legacy/")
    ) {
      throw new Error(
        `NexMate asset assertion failed: ${key} does not resolve to a Vite /dist/ hash`,
      );
    }
  }
}

export function readManifest(path: string): unknown {
  if (!existsSync(path)) return {};
  const text = readFileSync(path, "utf8").trim();
  return text ? JSON.parse(text) : {};
}

export function writeJsonAtomic(path: string, value: unknown): void {
  mkdirSync(resolve(path, ".."), { recursive: true });
  const temp = join(
    resolve(path, ".."),
    `.${basename(path)}.${process.pid}.tmp`,
  );
  writeFileSync(temp, `${JSON.stringify(value, null, 2)}\n`, "utf8");
  renameSync(temp, path);
}

export type SpawnResult = { status: number | null };

export function clearFrappeAssetCache(
  root: string,
  spawn: (
    command: string,
    args: string[],
    options: { cwd: string; encoding: "utf8"; timeout: number },
  ) => SpawnResult = spawnSync,
): void {
  if (process.env.NEXMATE_SKIP_FRAPPE_CACHE_FLUSH === "1") return;
  const sites = join(root, "sites");
  if (!existsSync(sites)) return;
  const siteNames = readdirSync(sites).filter((name) => {
    try {
      return statSync(join(sites, name, "site_config.json")).isFile();
    } catch {
      return false;
    }
  });
  if (!siteNames.length) return;
  const bench = process.env.FRAPPE_BENCH_BIN || "bench";
  for (const site of siteNames) {
    const targeted = spawn(
      bench,
      [
        "--site",
        site,
        "execute",
        "frappe.cache.delete_value",
        "--args",
        '["assets_json"]',
      ],
      { cwd: root, encoding: "utf8", timeout: 30_000 },
    );
    if (targeted.status === 0) continue;
    spawn(bench, ["--site", site, "clear-cache"], {
      cwd: root,
      encoding: "utf8",
      timeout: 30_000,
    });
  }
}
