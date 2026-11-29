export interface ProviderBadge {
  text: string;
  cls: string;
}

export function statusFor(code?: string | null): ProviderBadge {
  if (code === "connected") return { text: "Connected", cls: "cp-badge cp-badge-ok" };
  if (code === "invalid_key") return { text: "Invalid key", cls: "cp-badge cp-badge-danger" };
  if (code === "unreachable") return { text: "Unreachable", cls: "cp-badge cp-badge-danger" };
  if (code === "rate_limited") return { text: "Rate limited", cls: "cp-badge cp-badge-warn" };
  if (code === "model_not_found") return { text: "Model not found", cls: "cp-badge cp-badge-warn" };
  if (code === "bad_base_url") return { text: "Endpoint not configured", cls: "cp-badge cp-badge-warn" };
  if (code) return { text: "Provider error", cls: "cp-badge cp-badge-warn" };
  return { text: "Not tested", cls: "cp-badge" };
}

export function errorText(code?: string | null): string {
  if (code === "invalid_key") return "The provider rejected the saved key.";
  if (code === "model_not_found") return "The provider does not recognise this model.";
  if (code === "rate_limited") return "The provider is rate limiting requests. Try again shortly.";
  if (code === "unreachable") return "The provider could not be reached.";
  if (code === "bad_base_url") return "The provider endpoint is missing or incorrect.";
  if (code === "provider_error") return "The provider returned an error.";
  return "The connection dropped mid-answer.";
}

export const CAPABILITY_TEXT = {
  developer:
    "Developer: everything Employee has, plus DocType schema inspection " +
    "(subject to this site's metadata access policy). Code and file tools " +
    "and business writes stay unavailable in Desk chat.",
  employee:
    "Employee: documentation answers with citations, and authorized " +
    "ERPNext record lookups — your own Frappe permissions decide what you " +
    "can read. Developer additionally adds DocType schema inspection.",
} as const;
