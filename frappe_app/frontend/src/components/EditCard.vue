<script setup lang="ts">
import { ref } from "vue";
import type { EditProposal } from "../lib/types";
import ApprovalBar from "./ApprovalBar.vue";
import DiffViewer from "./DiffViewer.vue";

const props = defineProps<{ proposal: EditProposal }>();
const applied = ref(false);
const memoryPath = ref<string | null>(null);

function onApplied(result: Record<string, unknown>): void {
  applied.value = true;
  const memory = result.memory;
  if (
    memory &&
    typeof memory === "object" &&
    (memory as { indexed?: boolean }).indexed
  ) {
    memoryPath.value = String(
      (memory as { url_or_path?: string }).url_or_path || "",
    );
  }
}
</script>

<template>
  <div class="cp-card" :class="{ 'cp-applied': applied, 'cp-sweep': applied }">
    <div class="cp-card-title">
      Proposed fix — <code>{{ props.proposal.path }}</code>
    </div>
    <DiffViewer :diff="props.proposal.diff" />
    <ApprovalBar
      apply-path="/tools/apply_edit"
      :apply-body="{ proposal_id: props.proposal.proposal_id, confirmed: true }"
      @applied="onApplied"
    />
    <div v-if="memoryPath" class="cp-memorynote">
      Indexed as project memory ({{ memoryPath }})
    </div>
  </div>
</template>
