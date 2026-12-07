/** Desk-only transport for the durable business-write proposal inbox.
 *
 * Every call is a session-authenticated Frappe POST through `frappeCall`
 * (same-origin, CSRF included). The browser sends only a proposal identifier
 * and, for a decision, the decision and a bounded reason. Actor, site, fields,
 * snapshots and validation always come from the server; this module never
 * builds or forwards them. The standalone preview transport is never used, and
 * nothing here can create or auto-execute a proposal.
 */
import type { WriteProposalProjection } from "../lib/types";
import { asWriteProposal } from "../lib/writeProposal";
import { frappeCall } from "./gateway";

export const PROPOSAL_REASON_LIMIT = 500;
export type ProposalDecision = "approve" | "edit" | "reject";

const PROPOSAL_ID = /^NMTP-[A-Za-z0-9]{1,32}$/;
const INVALID_RESPONSE = "Proposal response was not valid. Nothing changed.";
const DECISIONS = new Set<string>(["approve", "edit", "reject"]);
const PROJECTION_KEYS = [
  "action", "can_decide", "can_execute", "conversation_id", "decision",
  "decision_reason", "docname", "doctype", "expires_at", "policy_version",
  "preview", "proposal_id", "reason", "schema_version", "status",
].sort();
const DETAIL_KEYS = [
  ...PROJECTION_KEYS, "audit_correlation", "decided_at", "repair_status",
  "result",
].sort();
const DECISION_KEYS = [
  "can_execute", "decided_at", "decision", "feedback", "proposal_id", "status",
].sort();
const EXECUTION_KEYS = [
  "audit_correlation", "proposal_id", "result", "status",
].sort();
const RESULT_KEYS = ["docname", "docstatus", "modified"].sort();

export interface ProposalResult {
  docname: string;
  docstatus: number;
  modified: string;
}

export interface ProposalDetail {
  proposal: WriteProposalProjection;
  decided_at: string | null;
  result: ProposalResult;
  audit_correlation: string;
  repair_status: string | null;
}

export interface ProposalDecisionResult {
  proposal_id: string;
  status: string;
  decision: string;
  decided_at: string | null;
  can_execute: boolean;
  feedback: string;
}

export interface ProposalExecutionResult {
  proposal_id: string;
  status: string;
  result: ProposalResult;
  audit_correlation: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function hasExactKeys(value: Record<string, unknown>, keys: string[]): boolean {
  const actual = Object.keys(value);
  if (actual.length !== keys.length) return false;
  const expected = new Set(keys);
  return actual.every((key) => expected.has(key));
}

function isResult(value: unknown): value is ProposalResult {
  return (
    isRecord(value) &&
    hasExactKeys(value, RESULT_KEYS) &&
    typeof value.docname === "string" &&
    Number.isInteger(value.docstatus) &&
    typeof value.modified === "string"
  );
}

/** A bounded identifier is the only client input for read/execute. */
function proposalId(value: unknown): string {
  if (typeof value !== "string" || !PROPOSAL_ID.test(value)) {
    throw new Error("Proposal not found.");
  }
  return value;
}

function boundedReason(reason: unknown): string {
  const text = typeof reason === "string" ? reason.trim() : "";
  if (!text) throw new Error("A reason is required.");
  if (text.length > PROPOSAL_REASON_LIMIT) {
    throw new Error("Keep the reason under 500 characters.");
  }
  return text;
}

export async function listProposals(): Promise<WriteProposalProjection[]> {
  const response = await frappeCall("list_write_proposals", {});
  if (!isRecord(response) || !hasExactKeys(response, ["proposals"])) {
    throw new Error(INVALID_RESPONSE);
  }
  if (!Array.isArray(response.proposals)) throw new Error(INVALID_RESPONSE);
  // An entry that is not the exact bounded projection is dropped, never
  // rendered from a partial or extra-key payload.
  return response.proposals
    .map((entry) => asWriteProposal(entry))
    .filter((entry): entry is WriteProposalProjection => entry !== null);
}

export async function getProposal(id: string): Promise<ProposalDetail> {
  const response = await frappeCall("get_write_proposal", {
    proposal_id: proposalId(id),
  });
  if (!isRecord(response) || !hasExactKeys(response, DETAIL_KEYS)) {
    throw new Error(INVALID_RESPONSE);
  }
  const projection: Record<string, unknown> = {};
  for (const key of PROJECTION_KEYS) projection[key] = response[key];
  const proposal = asWriteProposal(projection);
  if (!proposal) throw new Error(INVALID_RESPONSE);
  if (!isResult(response.result)) throw new Error(INVALID_RESPONSE);
  const decidedAt = response.decided_at;
  const repair = response.repair_status;
  if (
    (decidedAt !== null && typeof decidedAt !== "string") ||
    (repair !== null && typeof repair !== "string") ||
    typeof response.audit_correlation !== "string"
  ) {
    throw new Error(INVALID_RESPONSE);
  }
  return {
    proposal,
    decided_at: decidedAt,
    result: response.result,
    audit_correlation: response.audit_correlation,
    repair_status: repair,
  };
}

export async function decideProposal(
  id: string,
  decision: ProposalDecision,
  reason?: string,
): Promise<ProposalDecisionResult> {
  const proposal = proposalId(id);
  if (!DECISIONS.has(decision)) throw new Error("Invalid decision.");
  const body: Record<string, unknown> = {
    proposal_id: proposal,
    decision,
  };
  // Approval deliberately carries no reason; a change request or rejection
  // does, and it is bounded to the server's accepted size.
  if (decision !== "approve") body.reason = boundedReason(reason);
  const response = await frappeCall("decide_write_proposal", body);
  if (
    !isRecord(response) ||
    !hasExactKeys(response, DECISION_KEYS) ||
    typeof response.proposal_id !== "string" ||
    typeof response.status !== "string" ||
    typeof response.decision !== "string" ||
    typeof response.can_execute !== "boolean" ||
    typeof response.feedback !== "string" ||
    (response.decided_at !== null && typeof response.decided_at !== "string")
  ) {
    throw new Error(INVALID_RESPONSE);
  }
  return response as unknown as ProposalDecisionResult;
}

export async function executeProposal(
  id: string,
): Promise<ProposalExecutionResult> {
  const response = await frappeCall("execute_write_proposal", {
    proposal_id: proposalId(id),
  });
  if (
    !isRecord(response) ||
    !hasExactKeys(response, EXECUTION_KEYS) ||
    typeof response.proposal_id !== "string" ||
    typeof response.status !== "string" ||
    typeof response.audit_correlation !== "string" ||
    !isResult(response.result)
  ) {
    throw new Error(INVALID_RESPONSE);
  }
  return response as unknown as ProposalExecutionResult;
}

/** One bounded, plain-text message for the panel; never markup. */
export function proposalErrorText(err: unknown): string {
  const message = err instanceof Error ? err.message : "";
  const text = message.replace(/\s+/g, " ").trim();
  if (!text) return "Proposals are unavailable right now.";
  return text.length > 300 ? `${text.slice(0, 299)}…` : text;
}
