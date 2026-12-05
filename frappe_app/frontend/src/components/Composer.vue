<script setup lang="ts">
import { nextTick, useId, useTemplateRef, watch } from "vue";
import { useChatStore } from "../services/chatStore";
import CapabilityPill from "./CapabilityPill.vue";

defineProps<{ capabilityOpen: boolean }>();
const emit = defineEmits<{
  capability: [];
  mode: [mode: "developer" | "employee"];
  settings: [];
}>();
const store = useChatStore();
const inputEl = useTemplateRef<HTMLTextAreaElement>("input");
const hintId = useId();
const sendLabelId = useId();

function autoGrow(): void {
  const element = inputEl.value;
  if (!element) return;
  element.style.height = "auto";
  element.style.height = `${Math.min(element.scrollHeight, 140)}px`;
}

function sendOrStop(): void {
  if (store.state.streaming) {
    store.stopStreaming();
    return;
  }
  void store.submit();
}

// Enter is a send attempt, never a stop: submit() is busy-guarded, so a
// pending generation ignores it while the send button stays the stop control.
function submitFromKeyboard(): void {
  void store.submit();
}

async function changeModel(event: Event): Promise<void> {
  const select = event.target as HTMLSelectElement;
  const value = select.value || "";
  if (value === "__configure__") {
    select.value = store.activeModelValue.value;
    emit("settings");
    return;
  }
  if (store.state.busy || store.state.streaming) {
    select.value = store.activeModelValue.value;
    return;
  }
  const parts = value ? value.split("::") : [""];
  const connection = parts[0] || null;
  const model = parts.length > 1 ? parts.slice(1).join("::") : null;
  await store.activateModel(connection, model);
  select.value = store.activeModelValue.value;
}

watch(
  () => store.input.value,
  () => {
    void nextTick(autoGrow);
  },
);

watch(
  () => store.state.focusTick,
  () => {
    void nextTick(() => inputEl.value?.focus());
  },
);
</script>

<template>
  <div id="cp-composer">
    <textarea
      id="cp-input"
      ref="input"
      v-model="store.input.value"
      rows="1"
      placeholder="Ask anything about ERPNext..."
      aria-label="Message NexMate"
      :aria-describedby="hintId"
      @input="autoGrow"
      @keydown.enter.exact.prevent="submitFromKeyboard"
    />
    <p :id="hintId" class="cp-sr-only">
      Enter sends. Shift+Enter adds a new line.
    </p>
    <div class="cp-composer-row">
      <CapabilityPill
        :open="capabilityOpen"
        @toggle="emit('capability')"
        @mode="emit('mode', $event)"
      />
      <select
        v-if="!store.isPreview"
        id="cp-model-select"
        class="cp-modelselect"
        :title="`Active model: ${store.activeLabel.value}`"
        aria-label="Active model"
        :value="store.activeModelValue.value"
        @change="changeModel"
      >
        <option value="">Server default</option>
        <optgroup
          v-for="group in store.groupedModels.value"
          :key="group.id"
          :label="group.label"
        >
          <option
            v-for="model in group.models"
            :key="model.model_id"
            :value="`${group.id}::${model.model_id}`"
          >
            {{ model.label ? `${model.label} · ${model.model_id}` : model.model_id }}
          </option>
        </optgroup>
        <option value="__configure__">Configure providers…</option>
      </select>
      <span
        v-if="store.activeConsentLabel.value"
        class="cp-cloudstate"
        :title="store.activeConsentLabel.value"
      >
        {{ store.activeConsentLabel.value }}
      </span>
      <button
        id="cp-fresh"
        class="cp-freshbtn"
        type="button"
        title="New chat"
        aria-label="New chat"
        @click="store.freshChat()"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M12 5v14M5 12h14"
            stroke="currentColor"
            stroke-width="2"
            stroke-linecap="round"
            fill="none"
          />
        </svg>
      </button>
      <button
        id="cp-send"
        type="button"
        :class="{ 'cp-stop': store.state.streaming }"
        :title="store.state.streaming ? 'Stop generating' : 'Send'"
        :aria-labelledby="sendLabelId"
        :disabled="store.state.busy && !store.state.streaming"
        @click="sendOrStop"
      >
        <svg
          v-if="store.state.streaming"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <rect
            x="6.5"
            y="6.5"
            width="11"
            height="11"
            rx="2"
            fill="currentColor"
          />
        </svg>
        <svg v-else viewBox="0 0 24 24" aria-hidden="true">
          <path d="M3 11.5 21 3l-7.5 18-2.3-7.2z" fill="currentColor" />
        </svg>
      </button>
      <span :id="sendLabelId" class="cp-sr-only">
        {{ store.state.streaming ? "Stop generating" : "Send" }}
      </span>
    </div>
  </div>
</template>
