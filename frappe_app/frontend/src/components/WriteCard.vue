<script setup lang="ts">
import { computed, ref } from "vue";
import type { WriteProposal } from "../lib/types";
import ApprovalBar from "./ApprovalBar.vue";

const props = defineProps<{ proposal: WriteProposal }>();
const applied = ref(false);

const action = computed(() => String(props.proposal.action || "").toLowerCase());
const target = computed(
  () =>
    String(props.proposal.doctype || "") +
    (props.proposal.name ? `/${props.proposal.name}` : ""),
);
const previewBody = computed(() => {
  const body = props.proposal.preview?.body;
  return body === undefined ? "" : JSON.stringify(body, null, 2);
});
</script>

<template>
  <div class="cp-card" :class="{ 'cp-applied': applied, 'cp-sweep': applied }">
    <div class="cp-card-title">
      Proposed <code>{{ action }}</code> on live ERPNext —
      <code>{{ target }}</code>
      <span class="cp-envlabel">{{ props.proposal.env_label }}</span>
    </div>
    <!-- Text interpolation only: a hostile preview payload is inert. -->
    <pre class="cp-writepreview">{{ previewBody }}</pre>
    <div class="cp-reasonline">Reason: {{ props.proposal.reason }}</div>
    <ApprovalBar
      apply-path="/tools/erpnext_write/apply"
      :apply-body="{ proposal_id: props.proposal.proposal_id, confirmed: true }"
      @applied="applied = true"
    />
  </div>
</template>
