/// <reference types="vite/client" />

import type { FrappeClient } from "./lib/types";

declare global {
  interface Window {
    COPILOT_API_BASE?: string;
    frappe?: FrappeClient;
  }
}

export {};
