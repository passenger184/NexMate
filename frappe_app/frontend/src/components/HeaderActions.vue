<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{
  pinned: boolean;
  theme: "light" | "dark";
  moreOpen: boolean;
  expanded: boolean;
}>();

const emit = defineEmits<{
  pin: [];
  history: [];
  expand: [];
  fresh: [];
  more: [];
  close: [];
  theme: [];
  settings: [];
}>();

const pinTitle = computed(() =>
  props.pinned ? "Unpin (click outside minimizes)" : "Pin the drawer open",
);
const themeLabel = computed(() =>
  props.theme === "dark" ? "Switch to light mode" : "Dark mode",
);
const expandTitle = computed(() =>
  props.expanded ? "Restore width" : "Expand drawer",
);
</script>

<template>
  <div id="cp-header">
    <span class="cp-logo">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="3.2" fill="currentColor" />
        <circle cx="5.5" cy="6.5" r="2" fill="currentColor" />
        <circle cx="18.5" cy="6.5" r="2" fill="currentColor" />
        <circle cx="5.5" cy="17.5" r="2" fill="currentColor" />
        <circle cx="18.5" cy="17.5" r="2" fill="currentColor" />
        <path
          d="M6.8 7.8 10.5 10.5M17.2 7.8 13.5 10.5M6.8 16.2 10.5 13.5M17.2 16.2 13.5 13.5"
          stroke="currentColor"
          stroke-width="1.1"
          fill="none"
        />
      </svg>
    </span>
    <span class="cp-title">NexMate</span>
    <button
      id="cp-pin"
      class="cp-pinbtn"
      :class="{ 'cp-pinned': pinned }"
      type="button"
      :aria-pressed="pinned ? 'true' : 'false'"
      :title="pinTitle"
      :aria-label="pinTitle"
      @click="emit('pin')"
    >
      <svg class="cp-pin-icon" viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M12 17v5"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
        <path
          d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
      </svg>
      <svg class="cp-pin-off" viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M12 17v5"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
        <path
          d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
        <path
          d="M2 2l20 20"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
      </svg>
    </button>
    <button
      id="cp-history-btn"
      type="button"
      title="History"
      aria-label="Conversation history"
      @click="emit('history')"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle
          cx="12"
          cy="12"
          r="9"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
        />
        <path
          d="M12 7v5l3.5 3"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
      </svg>
    </button>
    <button
      id="cp-expand"
      type="button"
      :title="expandTitle"
      :aria-label="expandTitle"
      @click="emit('expand')"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
        />
      </svg>
    </button>
    <button
      id="cp-fresh"
      type="button"
      title="New chat"
      aria-label="New chat"
      @click="emit('fresh')"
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
      id="cp-more-btn"
      type="button"
      title="More"
      aria-label="More options"
      aria-haspopup="true"
      :aria-expanded="moreOpen ? 'true' : 'false'"
      @click="emit('more')"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="5" cy="12" r="1.8" fill="currentColor" />
        <circle cx="12" cy="12" r="1.8" fill="currentColor" />
        <circle cx="19" cy="12" r="1.8" fill="currentColor" />
      </svg>
    </button>
    <button
      id="cp-close"
      type="button"
      title="Close"
      aria-label="Close assistant"
      @click="emit('close')"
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

    <Transition name="cp-fade">
      <div
        v-show="moreOpen"
        id="cp-more"
        class="cp-moremenu"
        :class="{ 'cp-show': moreOpen }"
        role="menu"
        aria-label="More options"
      >
      <button
        id="cp-theme"
        role="menuitem"
        type="button"
        class="cp-moreitem"
        @click="emit('theme')"
      >
        <svg
          v-if="theme !== 'dark'"
          class="cp-theme-moon"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <path d="M20 13A8 8 0 1 1 11 4a6.5 6.5 0 0 0 9 9z" fill="currentColor" />
        </svg>
        <svg
          v-else
          class="cp-theme-sun"
          viewBox="0 0 24 24"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="4.5" fill="currentColor" />
          <path
            d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"
            stroke="currentColor"
            stroke-width="1.6"
            stroke-linecap="round"
          />
        </svg>
        <span id="cp-theme-label">{{ themeLabel }}</span>
      </button>
      <button
        id="cp-settings-btn"
        role="menuitem"
        type="button"
        class="cp-moreitem"
        @click="emit('settings')"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <circle
            cx="12"
            cy="12"
            r="3.2"
            fill="none"
            stroke="currentColor"
            stroke-width="1.8"
          />
          <path
            d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M18.5 5.5l-1.7 1.7M7.2 16.8l-1.7 1.7"
            stroke="currentColor"
            stroke-width="1.6"
            stroke-linecap="round"
          />
        </svg>
          <span>Model settings</span>
        </button>
      </div>
    </Transition>
  </div>
</template>
