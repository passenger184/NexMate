/// <reference types="vite/client" />

// Minimal Node surface for the test harness and the extracted asset helpers.
// @types/node is not part of the approved dependency set, so only the APIs
// actually used are declared here.
declare module "node:fs" {
  export function existsSync(path: string): boolean;
  export function readFileSync(path: string, encoding: "utf8"): string;
  export function writeFileSync(
    path: string,
    data: string,
    encoding: "utf8",
  ): void;
  export function mkdirSync(
    path: string,
    options?: { recursive?: boolean },
  ): void;
  export function renameSync(oldPath: string, newPath: string): void;
  export function readdirSync(path: string): string[];
  export function readdirSync(
    path: string,
    options: { withFileTypes: true },
  ): Array<{ name: string; isDirectory(): boolean }>;
  export function statSync(path: string): {
    isFile(): boolean;
    isSymbolicLink(): boolean;
  };
  export function mkdtempSync(prefix: string): string;
  export function rmSync(
    path: string,
    options?: { recursive?: boolean; force?: boolean },
  ): void;
}

declare module "node:path" {
  export function join(...parts: string[]): string;
  export function resolve(...parts: string[]): string;
  export function basename(path: string): string;
}

declare module "node:child_process" {
  export function spawnSync(
    command: string,
    args: string[],
    options: { cwd: string; encoding: "utf8"; timeout: number },
  ): { status: number | null };
}

declare module "node:os" {
  export function tmpdir(): string;
}

declare module "node:vm" {
  export class Script {
    constructor(code: string);
  }
}

declare module "node:url" {
  export function fileURLToPath(url: URL | string): string;
}

declare const process: {
  cwd(): string;
  pid: number;
  env: Record<string, string | undefined>;
};
