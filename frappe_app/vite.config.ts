import { defineConfig, type Plugin } from "vite";
import vue from "@vitejs/plugin-vue";
import {
  copyFileSync,
  cpSync,
  existsSync,
  lstatSync,
  mkdirSync,
  readdirSync,
  realpathSync,
} from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import {
  APP_NAME,
  assertViteManifest,
  clearFrappeAssetCache,
  mergeAssetsManifest,
  readManifest,
  writeJsonAtomic,
} from "./build/frappe-assets.ts";

const appRoot = fileURLToPath(new URL(".", import.meta.url));
const frontendRoot = resolve(appRoot, "frontend");
const publicRoot = resolve(appRoot, "erpnext_ai_copilot/public");
const distRoot = resolve(publicRoot, "dist");
const previewRoot = resolve(publicRoot, "preview");
function benchRoot(): string | null {
  const configured = process.env.FRAPPE_BENCH_ROOT;
  if (configured && existsSync(configured)) return resolve(configured);
  const candidate = resolve(appRoot, "../../");
  return existsSync(join(candidate, "sites")) ? candidate : null;
}

function copyToBenchAssets(root: string): void {
  const sitesAssets = join(root, "sites/assets");
  if (!existsSync(sitesAssets)) return;
  const appAssets = join(sitesAssets, APP_NAME);
  if (existsSync(appAssets) && lstatSync(appAssets).isSymbolicLink()) {
    try {
      if (realpathSync(appAssets) === realpathSync(publicRoot)) return;
    } catch {
      /* broken link: fall through to a real copy */
    }
  }
  mkdirSync(appAssets, { recursive: true });
  for (const [source, destination] of [
    [distRoot, join(appAssets, "dist")],
    [previewRoot, join(appAssets, "preview")],
  ]) {
    if (!existsSync(source)) continue;
    cpSync(source, destination, { recursive: true, force: true });
  }
}

function frappeAssetsPlugin(): Plugin {
  return {
    name: "nexmate-frappe-assets",
    apply: "build",
    closeBundle() {
      if (!existsSync(distRoot)) {
        throw new Error("NexMate asset assertion failed: dist output is missing");
      }
      const output = readdirSync(distRoot);
      const jsFile = output.find((name) =>
        /^copilot\.bundle\.[^.]+\.js$/.test(name),
      );
      const cssFile = output.find((name) =>
        /^copilot\.bundle\.[^.]+\.css$/.test(name),
      );
      if (!jsFile || !cssFile) {
        throw new Error(
          "NexMate asset assertion failed: expected hashed JS and CSS",
        );
      }

      mkdirSync(previewRoot, { recursive: true });
      copyFileSync(join(distRoot, jsFile), join(previewRoot, "copilot.js"));
      copyFileSync(join(distRoot, cssFile), join(previewRoot, "copilot.css"));

      // Always prove the two Frappe hook names resolve to Vite hashes. This
      // runs even for a host-only build with no Bench/site manifest.
      assertViteManifest(mergeAssetsManifest({}, jsFile, cssFile));

      const root = benchRoot();
      if (!root) return;
      const manifestPath = join(root, "sites/assets/assets.json");
      if (!existsSync(manifestPath)) return;
      const manifest = mergeAssetsManifest(
        readManifest(manifestPath),
        jsFile,
        cssFile,
      );
      assertViteManifest(manifest);
      writeJsonAtomic(manifestPath, manifest);
      copyToBenchAssets(root);
      clearFrappeAssetCache(root);
    },
  };
}

export default defineConfig({
  root: frontendRoot,
  base: "./",
  publicDir: false,
  define: {
    "process.env.NODE_ENV": JSON.stringify("production"),
  },
  plugins: [vue(), frappeAssetsPlugin()],
  build: {
    outDir: distRoot,
    emptyOutDir: true,
    cssCodeSplit: false,
    lib: {
      entry: resolve(frontendRoot, "src/main.ts"),
      name: "NexMate",
      formats: ["iife"],
    },
    rollupOptions: {
      output: {
        // Vite sets codeSplitting:false for a single-entry IIFE build, which
        // already inlines dynamic imports; setting inlineDynamicImports too
        // only produces a build warning.
        entryFileNames: "copilot.bundle.[hash].js",
        assetFileNames: "copilot.bundle.[hash][extname]",
      },
    },
  },
});
