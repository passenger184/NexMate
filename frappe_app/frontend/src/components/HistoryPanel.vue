<script setup lang="ts">
import { formatHistoryDate } from "../lib/format";
import { useChatStore } from "../services/chatStore";

const store = useChatStore();

function choose(id: string): void {
  void store.selectConversation(id);
}

function onKey(event: KeyboardEvent, id: string): void {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    choose(id);
  }
}
</script>

<template>
  <div
    id="cp-history"
    role="region"
    aria-label="Conversation history"
    :class="{ 'cp-show': store.state.historyOpen }"
  >
    <div class="cp-history-head">
      <input
        id="cp-history-search"
        v-model="store.state.historyQuery"
        type="text"
        placeholder="Search your conversations"
        aria-label="Search conversations"
      />
      <button
        id="cp-history-close"
        type="button"
        title="Back to chat"
        aria-label="Back to chat"
        @click="store.closeHistory()"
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
    </div>
    <div id="cp-history-list">
      <div
        v-if="store.state.historyLoading"
        class="cp-history-status"
      >
        Loading history…
      </div>
      <div
        v-else-if="store.state.historyError"
        class="cp-history-status cp-history-error"
      >
        History is unavailable right now.
      </div>
      <div
        v-else-if="!store.state.history.length"
        class="cp-history-status"
      >
        No conversations yet.
      </div>
      <div
        v-else-if="!store.filteredHistory.value.length"
        class="cp-history-status"
      >
        No conversations match.
      </div>
      <div
        v-for="entry in store.filteredHistory.value"
        :key="entry.id"
        class="cp-history-item"
        tabindex="0"
        role="button"
        :aria-label="`Open conversation: ${
          entry.snippet || entry.created || entry.id
        }`"
        @click="choose(entry.id)"
        @keydown="onKey($event, entry.id)"
      >
        <div class="cp-history-meta">
          {{ formatHistoryDate(entry.created) || "—" }}
        </div>
        <div class="cp-history-snippet">
          {{ entry.snippet || "(empty conversation)" }}
        </div>
        <button
          class="cp-history-delete"
          type="button"
          title="Delete conversation"
          @click.stop="store.deleteConversation(entry.id)"
        >
          Delete
        </button>
      </div>
    </div>
  </div>
</template>
