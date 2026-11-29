<script setup lang="ts">
import { computed } from "vue";
import type { WriteProposalProjection } from "../lib/types";
import {
  formatProposalDate,
  formatProposalValue,
  proposalStatusLabel,
} from "../lib/writeProposal";

const props = defineProps<{ proposal: WriteProposalProjection }>();

const status = computed(() => proposalStatusLabel(props.proposal));

const tone = computed(() => {
  switch (status.value) {
    case "succeeded":
    case "reconciled":
      return "ok";
    case "failed":
    case "denied":
      return "danger";
    case "uncertain":
    case "expired":
      return "warn";
    case "rejected":
    case "superseded":
      return "muted";
    default:
      return "info";
  }
});

const notice = computed(() => {
  switch (status.value) {
    case "pending":
      return "Awaiting a decision in Frappe. No document has been created or changed.";
    case "approved":
      return "Approved in Frappe. Execution is a separate authorized step.";
    case "succeeded":
    case "reconciled":
      return "Frappe reports this proposal succeeded.";
    case "failed":
      return "Frappe reports this proposal failed.";
    case "denied":
      return "Frappe refused this proposal.";
    case "uncertain":
      return "The outcome is uncertain and needs explicit reconciliation in Frappe.";
    case "expired":
      return "This proposal expired before a decision; it cannot be executed.";
    case "rejected":
      return "This proposal was rejected.";
    case "superseded":
      return "This proposal was superseded by a newer one.";
    default:
      return "Status reported by Frappe.";
  }
});

const action = computed(() => String(props.proposal.action || "unknown").toLowerCase());
const target = computed(() => {
  const doctype = String(props.proposal.doctype || "");
  const docname = props.proposal.docname ? ` / ${props.proposal.docname}` : "";
  return `${doctype}${docname}`;
});

const fields = computed<Array<[string, unknown]>>(() => {
  const source = props.proposal.preview?.fields;
  if (!source || typeof source !== "object" || Array.isArray(source)) return [];
  return Object.entries(source as Record<string, unknown>);
});

const diff = computed(() => {
  const source = props.proposal.preview?.diff;
  if (!Array.isArray(source)) return [];
  return source.filter(
    (row): row is { fieldname?: string; from?: unknown; to?: unknown } =>
      !!row && typeof row === "object",
  );
});

const warnings = computed<string[]>(() => {
  const source = props.proposal.preview?.validation?.warnings;
  if (!Array.isArray(source)) return [];
  return source.filter((warning): warning is string => typeof warning === "string");
});

const decided = computed(() => {
  const decision = props.proposal.decision;
  if (!decision) return "";
  const reason = props.proposal.decision_reason;
  return reason ? `${decision} — ${reason}` : String(decision);
});
</script>

<template>
  <div
    class="cp-card cp-proposal"
    :data-status="status"
    :data-tone="tone"
    role="group"
    :aria-label="`Draft business proposal ${proposal.proposal_id}`"
  >
    <div class="cp-card-title">
      Draft business proposal
      <span class="cp-envlabel">{{ status }}</span>
    </div>
    <div class="cp-proposal-target">
      <code>{{ action }}</code>
      <code>{{ target }}</code>
    </div>
    <div class="cp-reasonline">{{ notice }}</div>

    <dl v-if="fields.length" class="cp-proposal-fields">
      <template v-for="[field, value] in fields" :key="field">
        <dt>{{ field }}</dt>
        <dd>{{ formatProposalValue(value) }}</dd>
      </template>
    </dl>

    <div v-if="diff.length" class="cp-proposal-diff">
      <div v-for="(row, index) in diff" :key="index" class="cp-proposal-diffrow">
        <code>{{ row.fieldname }}</code>
        <span class="cp-diff-del">- {{ formatProposalValue(row.from) }}</span>
        <span class="cp-diff-add">+ {{ formatProposalValue(row.to) }}</span>
      </div>
    </div>

    <div v-if="warnings.length" class="cp-proposal-warnings">
      <div v-for="warning in warnings" :key="warning">{{ warning }}</div>
    </div>

    <div class="cp-reasonline">Reason: {{ proposal.reason || "—" }}</div>
    <div class="cp-reasonline">Expires: {{ formatProposalDate(proposal.expires_at) }}</div>
    <div v-if="decided" class="cp-reasonline">Decision: {{ decided }}</div>
    <div class="cp-reasonline">
      Proposal <code>{{ proposal.proposal_id }}</code>
    </div>
    <div class="cp-proposal-note">
      Nothing is written from this card. Review and execution happen only through
      the authenticated Frappe flow.
    </div>
  </div>
</template>
