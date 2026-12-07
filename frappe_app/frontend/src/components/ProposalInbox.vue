<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { WriteProposalProjection } from "../lib/types";
import {
  formatProposalDate,
  proposalExpired,
  proposalStatusLabel,
} from "../lib/writeProposal";
import { useChatStore } from "../services/chatStore";
import { PROPOSAL_REASON_LIMIT } from "../services/proposals";
import WriteProposalCard from "./WriteProposalCard.vue";

const store = useChatStore();
const reason = ref("");
const reasonFor = ref<"edit" | "reject" | null>(null);
const confirmExecute = ref(false);

const detail = computed(() => store.state.proposalDetail);
const proposal = computed<WriteProposalProjection | null>(
  () => detail.value?.proposal ?? null,
);
const canDecide = computed(() => proposal.value?.can_decide === true);
const canExecute = computed(
  () =>
    proposal.value?.status === "approved" &&
    proposal.value?.can_execute === true,
);
const expired = computed(() =>
  proposal.value ? proposalExpired(proposal.value) : false,
);
const reasonReady = computed(
  () => reason.value.trim().length > 0 &&
    reason.value.trim().length <= PROPOSAL_REASON_LIMIT,
);
const audit = computed(() => detail.value?.audit_correlation || "");
const result = computed(() => detail.value?.result ?? null);

watch(
  () => proposal.value?.proposal_id,
  () => {
    reason.value = "";
    reasonFor.value = null;
    confirmExecute.value = false;
  },
);

function label(item: WriteProposalProjection): string {
  // The server's `can_decide` is authoritative. Derive an "expired" label only
  // when the server does not say the proposal is still decidable, so a client
  // clock ahead of the server cannot hide an actionable proposal.
  if (item.can_decide === true) return String(item.status || "unknown");
  return proposalStatusLabel(item);
}

function target(item: WriteProposalProjection): string {
  const docname = item.docname ? ` / ${item.docname}` : "";
  return `${item.doctype}${docname}`;
}

function flags(item: WriteProposalProjection): string[] {
  const out: string[] = [];
  if (item.can_decide) out.push("can decide");
  if (item.can_execute) out.push("can execute");
  return out;
}

function tone(item: WriteProposalProjection): string {
  switch (label(item)) {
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
}

function select(id: string): void {
  void store.selectProposal(id);
}

function decide(kind: "approve" | "edit" | "reject"): void {
  confirmExecute.value = false;
  if (kind === "approve") {
    reasonFor.value = null;
    reason.value = "";
    void store.decideSelectedProposal("approve");
    return;
  }
  reasonFor.value = kind;
  reason.value = "";
}

async function submitReason(): Promise<void> {
  const kind = reasonFor.value;
  if (!kind || !reasonReady.value) return;
  const text = reason.value.trim();
  reasonFor.value = null;
  reason.value = "";
  await store.decideSelectedProposal(kind, text);
}

function beginExecute(): void {
  // Execution is never implicit: the first click only reveals the
  // confirmation, and the second one is the only request.
  if (!canExecute.value) return;
  confirmExecute.value = true;
}

function cancelExecute(): void {
  confirmExecute.value = false;
}

async function executeNow(): Promise<void> {
  confirmExecute.value = false;
  await store.executeSelectedProposal();
}

function close(): void {
  reasonFor.value = null;
  reason.value = "";
  confirmExecute.value = false;
  store.closeProposals();
}
</script>

<template>
  <div
    id="cp-proposals"
    role="region"
    aria-label="Business write proposals"
    :class="{ 'cp-show': store.state.proposalsOpen }"
  >
    <div class="cp-settings-head">
      <span>Business write proposals</span>
      <span class="cp-proposal-headactions">
        <button
          id="cp-proposals-refresh"
          type="button"
          title="Refresh proposals"
          aria-label="Refresh proposals"
          :disabled="store.state.proposalsLoading"
          @click="store.refreshProposals()"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path
              d="M20 12a8 8 0 1 1-2.6-5.9M20 4v5h-5"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
        </button>
        <button
          id="cp-proposals-close"
          type="button"
          title="Back to chat"
          aria-label="Back to chat"
          @click="close"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path
              d="M6 6l12 12M18 6L6 18"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              fill="none"
            />
          </svg>
        </button>
      </span>
    </div>
    <div id="cp-proposals-body">
      <div
        v-if="store.state.proposalsLoading"
        class="cp-history-status"
      >
        Loading proposals…
      </div>
      <div
        v-else-if="store.state.proposalsError"
        class="cp-history-status cp-history-error"
      >
        {{ store.state.proposalsError }}
      </div>
      <div v-else-if="!store.state.proposals.length" class="cp-history-status">
        No pending or approved proposals.
      </div>
      <div v-else id="cp-proposals-list">
        <button
          v-for="item in store.state.proposals"
          :key="item.proposal_id"
          class="cp-proposal-row"
          :class="{
            'cp-proposal-row-active':
              item.proposal_id === proposal?.proposal_id,
          }"
          type="button"
          :aria-pressed="item.proposal_id === proposal?.proposal_id"
          :aria-label="`Open proposal ${item.proposal_id}: ${label(item)} ${item.action} ${target(item)}`"
          @click="select(item.proposal_id)"
        >
          <span class="cp-proposal-rowtop">
            <span class="cp-badge" :class="`cp-badge-${tone(item)}`">{{ label(item) }}</span>
            <code>{{ item.action }}</code>
            <code class="cp-proposal-rowid">{{ item.proposal_id }}</code>
            <span class="cp-proposal-rowflags">
              {{ flags(item).join(", ") || "no action available" }}
            </span>
          </span>
          <span class="cp-proposal-rowtarget">{{ target(item) }}</span>
          <span class="cp-proposal-rowmeta">
            Expires {{ formatProposalDate(item.expires_at) }}
          </span>
          <span v-if="item.reason" class="cp-proposal-rowreason">
            {{ item.reason }}
          </span>
        </button>
      </div>

      <div
        v-if="store.state.proposalNotice"
        class="cp-proposal-notice"
        :data-tone="store.state.proposalNoticeTone"
        role="status"
        aria-live="polite"
      >
        {{ store.state.proposalNotice }}
      </div>

      <template v-if="detail">
        <WriteProposalCard :proposal="detail.proposal" />

        <div v-if="canDecide" class="cp-proposal-controls">
          <div class="cp-proposal-control-title">Your decision</div>
          <div class="cp-proposal-actions">
            <button
              id="cp-proposal-approve"
              class="cp-proposal-primary"
              type="button"
              :disabled="store.state.proposalBusy"
              @click="decide('approve')"
            >
              Approve
            </button>
            <button
              id="cp-proposal-request-changes"
              class="cp-settings-action"
              type="button"
              :disabled="store.state.proposalBusy"
              @click="decide('edit')"
            >
              Request changes
            </button>
            <button
              id="cp-proposal-reject"
              class="cp-settings-action cp-settings-danger"
              type="button"
              :disabled="store.state.proposalBusy"
              @click="decide('reject')"
            >
              Reject
            </button>
          </div>
          <div class="cp-proposal-hint">
            Approving creates nothing; execution stays a separate step.
          </div>

          <div v-if="reasonFor" class="cp-proposal-reasonform">
            <label class="cp-settings-label" for="cp-proposal-reason">
              {{
                reasonFor === "edit"
                  ? "What should change? (required)"
                  : "Why reject this proposal? (required)"
              }}
            </label>
            <textarea
              id="cp-proposal-reason"
              v-model="reason"
              class="cp-settings-input cp-proposal-reasoninput"
              :maxlength="PROPOSAL_REASON_LIMIT"
              rows="3"
              :aria-describedby="`cp-proposal-reason-help`"
            />
            <div class="cp-proposal-hint" id="cp-proposal-reason-help">
              {{
                reasonFor === "edit"
                  ? "This supersedes the proposal. Ask for a revised proposal in chat."
                  : "The bounded reason is recorded with the rejection."
              }}
              {{ reason.trim().length }}/{{ PROPOSAL_REASON_LIMIT }}
            </div>
            <button
              id="cp-proposal-reason-submit"
              class="cp-settings-save"
              type="button"
              :disabled="!reasonReady || store.state.proposalBusy"
              @click="submitReason"
            >
              {{ reasonFor === "edit" ? "Send change request" : "Reject proposal" }}
            </button>
          </div>
        </div>

        <div v-if="canExecute" class="cp-proposal-controls">
          <div class="cp-proposal-control-title">Execute approved write</div>
          <div class="cp-proposal-hint">
            This writes to the draft target after Frappe rechecks policy,
            permission, expiry and the target version.
          </div>
          <div v-if="!confirmExecute" class="cp-proposal-actions">
            <button
              id="cp-proposal-execute"
              class="cp-proposal-primary"
              type="button"
              :disabled="store.state.proposalBusy"
              @click="beginExecute"
            >
              Execute approved write
            </button>
          </div>
          <div v-else class="cp-proposal-confirm" role="alert">
            <div>
              Confirm the write for
              <code>{{ detail.proposal.proposal_id }}</code>. This creates or
              changes the target document now.
            </div>
            <div class="cp-proposal-actions">
              <button
                id="cp-proposal-execute-confirm"
                class="cp-proposal-primary cp-proposal-danger"
                type="button"
                :disabled="store.state.proposalBusy"
                @click="executeNow"
              >
                Confirm execution
              </button>
              <button
                id="cp-proposal-execute-cancel"
                class="cp-settings-action"
                type="button"
                @click="cancelExecute"
              >
                Cancel
              </button>
            </div>
          </div>
        </div>

        <div v-if="!canDecide && !canExecute" class="cp-proposal-hint">
          {{
            expired
              ? "This proposal expired and has no available action."
              : "No decision or execution is available for this proposal."
          }}
        </div>

        <div v-if="audit" class="cp-proposal-audit">
          Audit correlation <code>{{ audit }}</code>
        </div>
        <div
          v-if="result && result.docname"
          class="cp-proposal-result"
        >
          Result <code>{{ result.docname }}</code> (docstatus
          {{ result.docstatus }}), modified {{ formatProposalDate(result.modified) }}
        </div>
        <div v-if="detail.repair_status" class="cp-proposal-hint">
          Repair status: {{ detail.repair_status }}
        </div>
      </template>
    </div>
  </div>
</template>
