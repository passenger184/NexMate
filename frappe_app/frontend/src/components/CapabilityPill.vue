<script setup lang="ts">
import { computed } from "vue";
import { CAPABILITY_TEXT } from "../lib/provider";
import { useChatStore } from "../services/chatStore";

defineProps<{ open: boolean }>();
const emit = defineEmits<{
  toggle: [];
  mode: [mode: "developer" | "employee"];
}>();
const store = useChatStore();

const label = computed(() =>
  store.state.mode === "developer" ? "Developer" : "Employee",
);
const description = computed(() => CAPABILITY_TEXT[store.state.mode]);

function changeMode(event: Event): void {
  const value = (event.target as HTMLSelectElement).value;
  emit("mode", value === "employee" ? "employee" : "developer");
}
</script>

<template>
  <div id="cp-cap" class="cp-cap">
    <button
      id="cp-cap-btn"
      class="cp-capbtn"
      type="button"
      aria-haspopup="true"
      :aria-expanded="open ? 'true' : 'false'"
      :aria-label="`NexMate capability: ${label}`"
      :title="`NexMate capability: ${label}`"
      @click="emit('toggle')"
    >
      <span id="cp-cap-label">{{ label }}</span>
      <svg class="cp-capchev" viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M6 9l6 6 6-6"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
      </svg>
    </button>
    <Transition name="cp-fade">
      <div
        v-show="open"
        id="cp-cap-menu"
        class="cp-capmenu"
        :class="{ 'cp-show': open }"
        role="region"
        aria-label="NexMate capability"
      >
      <div class="cp-capline">
        Your capability: <strong id="cp-cap-current">{{ label }}</strong>
      </div>
      <div id="cp-cap-desc" class="cp-capdesc">{{ description }}</div>
      <div v-if="store.isPreview" class="cp-capswitch">
        <span class="cp-capswitch-label">Preview persona:</span>
        <select
          id="cp-mode"
          title="Preview persona"
          :value="store.state.mode"
          @change="changeMode"
        >
          <option value="developer">developer</option>
          <option value="employee">employee</option>
        </select>
      </div>
        <div class="cp-capnote">
          Assigned by your Frappe roles — an administrator changes it in
          NexMate Settings (Developer Role Rule). It never widens your ERPNext
          permissions.
        </div>
      </div>
    </Transition>
  </div>
</template>
