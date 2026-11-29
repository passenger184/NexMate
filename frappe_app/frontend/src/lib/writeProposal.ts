/** Read-only helpers for the durable `write_proposal` projection.
 *
 * The server owns proposal state; this module only accepts the exact bounded
 * contract the UI renders and derives display labels. Nothing here can approve
 * or execute. An unsupported shape renders no card at all.
 */
import type { WriteProposalProjection } from "./types";

const STATUSES = new Set([
  "pending", "approved", "rejected", "superseded", "expired", "executing",
  "succeeded", "failed", "denied", "uncertain", "reconciled", "audit_pending",
  "conflicting",
]);
const ACTIONS = new Set(["create", "update"]);
const DECISIONS = new Set(["approve", "edit", "reject"]);
const READ_ONLY_STATUSES = new Set(["pending", "approved"]);
const PROJECTION_KEYS = [
  "proposal_id", "conversation_id", "schema_version", "policy_version",
  "status", "action", "doctype", "docname", "reason", "expires_at", "preview",
  "decision", "decision_reason", "can_decide", "can_execute",
].sort();
const PREVIEW_KEYS = ["fields", "diff", "validation"].sort();
const VALIDATION_KEYS = ["draft_only", "field_count", "warnings"].sort();
const DIFF_KEYS = ["fieldname", "from", "to"].sort();

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function hasExactKeys(value: Record<string, unknown>, keys: string[]): boolean {
  const actual = Object.keys(value);
  if (actual.length !== keys.length) return false;
  const expected = new Set(keys);
  return actual.every((key) => expected.has(key));
}

function isStringOrNull(value: unknown): boolean {
  return typeof value === "string" || value === null;
}

function isFields(value: unknown): boolean {
  return isRecord(value);
}

function isDiff(value: unknown): boolean {
  return (
    Array.isArray(value) &&
    value.every(
      (row) => isRecord(row) && hasExactKeys(row, DIFF_KEYS) &&
        typeof row.fieldname === "string",
    )
  );
}

function isValidation(value: unknown): boolean {
  return (
    isRecord(value) &&
    hasExactKeys(value, VALIDATION_KEYS) &&
    typeof value.draft_only === "boolean" &&
    Number.isInteger(value.field_count) &&
    Array.isArray(value.warnings) &&
    value.warnings.every((warning) => typeof warning === "string")
  );
}

function isPreview(value: unknown): boolean {
  return (
    isRecord(value) &&
    hasExactKeys(value, PREVIEW_KEYS) &&
    isFields(value.fields) &&
    isDiff(value.diff) &&
    isValidation(value.validation)
  );
}

export function asWriteProposal(value: unknown): WriteProposalProjection | null {
  if (!isRecord(value) || !hasExactKeys(value, PROJECTION_KEYS)) return null;
  if (typeof value.proposal_id !== "string" || !value.proposal_id.trim()) {
    return null;
  }
  if (!isStringOrNull(value.conversation_id)) return null;
  if (!Number.isInteger(value.schema_version)) return null;
  if (typeof value.policy_version !== "string") return null;
  if (typeof value.status !== "string" || !STATUSES.has(value.status)) {
    return null;
  }
  if (typeof value.action !== "string" || !ACTIONS.has(value.action)) {
    return null;
  }
  if (typeof value.doctype !== "string" || !value.doctype.trim()) return null;
  if (!isStringOrNull(value.docname)) return null;
  if (typeof value.reason !== "string") return null;
  if (!isStringOrNull(value.expires_at)) return null;
  if (!isPreview(value.preview)) return null;
  if (value.decision !== null &&
      (typeof value.decision !== "string" || !DECISIONS.has(value.decision))) {
    return null;
  }
  if (!isStringOrNull(value.decision_reason)) return null;
  if (typeof value.can_decide !== "boolean") return null;
  if (typeof value.can_execute !== "boolean") return null;
  return value as unknown as WriteProposalProjection;
}

export function proposalExpired(
  proposal: WriteProposalProjection,
  now: number = Date.now(),
): boolean {
  if (!READ_ONLY_STATUSES.has(String(proposal.status || ""))) return false;
  const expires = Date.parse(String(proposal.expires_at || ""));
  return Number.isFinite(expires) && expires < now;
}

export function proposalStatusLabel(proposal: WriteProposalProjection): string {
  return proposalExpired(proposal) ? "expired" : String(proposal.status || "unknown");
}

export function formatProposalValue(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "\u2014";
  try {
    return JSON.stringify(value) ?? String(value);
  } catch {
    return String(value);
  }
}

export function formatProposalDate(value: unknown): string {
  const raw = typeof value === "string" ? value : "";
  const parsed = Date.parse(raw);
  if (!Number.isFinite(parsed)) return raw || "\u2014";
  return new Date(parsed).toLocaleString();
}
