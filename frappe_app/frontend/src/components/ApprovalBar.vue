<script setup lang="ts">
import { ref } from "vue";
import { DESK_UNAVAILABLE, post } from "../services/gateway";
import { useChatStore } from "../services/chatStore";

const props = defineProps<{
  applyPath: string;
  applyBody: Record<string, unknown>;
}>();

const emit = defineEmits<{
  applied: [result: Record<string, unknown>];
}>();
const store = useChatStore();

const applying = ref(false);
const committed = ref<string | null>(null);
const rejected = ref(false);
const error = ref<string | null>(null);

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

async function approve(): Promise<void> {
  if (applying.value) return;
  applying.value = true;
  error.value = null;
  try {
    const result = await post(props.applyPath, props.applyBody);
    const record = isRecord(result) ? result : {};
    committed.value = String(
      record.commit_hash || record.name || record.proposal_id || "?",
    );
    emit("applied", record);
  } catch (err) {
    applying.value = false;
    error.value = String((err as Error | null)?.message || err);
  }
}

function reject(): void {
  rejected.value = true;
}
</script>

<template>
  <div v-if="!store.isPreview" class="cp-error-inline">{{ DESK_UNAVAILABLE }}</div>
  <div v-else-if="committed" class="cp-approvebar">
    <span class="cp-committed">✓ committed as <code>{{ committed }}</code></span>
  </div>
  <div v-else-if="rejected" class="cp-approvebar">
    <span class="cp-committed">✕ rejected — nothing applied</span>
  </div>
  <div v-else class="cp-approvebar">
    <button
      class="cp-btn cp-btn-primary"
      type="button"
      :disabled="applying"
      @click="approve"
    >
      {{ applying ? "Applying…" : "Approve" }}
    </button>
    <button
      class="cp-btn"
      type="button"
      :disabled="applying"
      @click="reject"
    >
      Reject
    </button>
    <div v-if="error" class="cp-error-inline">{{ error }}</div>
  </div>
</template>
