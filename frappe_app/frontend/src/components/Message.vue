<script setup lang="ts">
import { computed, ref } from "vue";
import type { ChatMessage, SourceRef } from "../lib/types";
import { useChatStore } from "../services/chatStore";
import EditCard from "./EditCard.vue";
import MarkdownBody from "./MarkdownBody.vue";
import StreamStatus from "./StreamStatus.vue";
import WriteProposalCard from "./WriteProposalCard.vue";

const props = defineProps<{ message: ChatMessage }>();
const store = useChatStore();
const editCard = computed(() =>
  props.message.card?.kind === "edit" ? props.message.card.proposal : null,
);
const writeProposal = computed(() =>
  props.message.card?.kind === "write_proposal"
    ? props.message.card.proposal
    : null,
);
const copyLabel = ref("Copy");

const isAssistant = computed(() => props.message.role === "assistant");
const renderPlain = computed(
  () =>
    isAssistant.value &&
    props.message.status === "streaming" &&
    props.message.streamingPlain !== false,
);
const isTyping = computed(
  () =>
    isAssistant.value &&
    !props.message.content &&
    !props.message.card &&
    (props.message.status === "typing" ||
      props.message.status === "streaming"),
);
const confidence = computed(() => {
  const value = props.message.meta?.confidence;
  return value === "high"
    ? {
        icon: "✓",
        label: "high confidence",
        cls: "cp-conf cp-conf-high",
      }
    : value === "no_match"
      ? {
          icon: "⚠",
          label: "no confident answer",
          cls: "cp-conf cp-conf-nomatch",
        }
      : {
          icon: "⚠",
          label: "low confidence",
          cls: "cp-conf cp-conf-low",
        };
});
const sources = computed(() => props.message.meta?.sources || []);
const routeLabel = computed(() => {
  const route = props.message.meta?.route;
  if (!route) return "";
  const how = props.message.meta?.route_how;
  return `, via ${route}${how ? ` (${how})` : ""}`;
});
const showMetaRow = computed(
  () =>
    !!props.message.meta?.confidence ||
    !!props.message.meta?.route ||
    !!props.message.meta?.route_how,
);
const showVersionLine = computed(
  () => props.message.meta?.versions?.status === "live",
);

function sourceDetail(source: SourceRef): string {
  return [
    source.title,
    source.section && source.section !== "(top)" ? source.section : null,
    typeof source.line_start === "number"
      ? `lines ${source.line_start}-${source.line_end}`
      : null,
    source.source_type === "resolved_issue" ? "past fix" : null,
  ]
    .filter(Boolean)
    .join(", ");
}

function copyText(text: string): void {
  const done = (): void => {
    copyLabel.value = "Copied";
    setTimeout(() => {
      copyLabel.value = "Copy";
    }, 1200);
  };
  if (navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(text).then(done, done);
  } else {
    done();
  }
}

function regenerate(): void {
  const question = props.message.actions?.question;
  if (question) void store.regenerate(question);
}
</script>

<template>
  <div v-if="message.role === 'user'" class="cp-msg cp-msg-user">
    <div class="cp-bubble">{{ message.content }}</div>
  </div>

  <div v-else-if="message.role === 'note'" class="cp-systemnote">
    {{ message.content }}
  </div>

  <div v-else-if="message.role === 'error'" class="cp-msg cp-msg-a">
    <div
      class="cp-error-banner"
      :class="{ 'cp-error-app': message.error?.kind === 'server' }"
    >
      <template v-if="message.error?.kind === 'server'">
        <strong>
          Request failed (HTTP {{ message.error.status || "?" }}).
        </strong>
        {{ message.error.detail }}
      </template>
      <template v-else>
        Can’t reach the assistant right now. Is the service running?
        <span class="cp-error-detail">{{ message.error?.detail }}</span>
      </template>
    </div>
  </div>

  <div
    v-else
    class="cp-msg cp-msg-a"
    :class="{ 'cp-streaming': message.status === 'streaming' }"
  >
    <div v-if="isTyping" class="cp-typing">
      <span /><span /><span />
    </div>

    <template v-else-if="editCard">
      <div v-if="message.meta?.route" class="cp-meta-row">
        <span class="cp-route">
          {{ message.meta.route }}, one-shot, expires in
          {{ message.meta.expiresMinutes }} min
        </span>
      </div>
      <EditCard :proposal="editCard" />
    </template>

    <template v-else>
      <template v-if="message.content">
        <div v-if="renderPlain" class="cp-answer cp-stream-plain">
          {{ message.content }}
        </div>
        <MarkdownBody v-else :source="message.content" />
      </template>

      <div v-if="sources.length" class="cp-pills">
        <template v-for="(source, index) in sources" :key="index">
          <a
            v-if="
              source.url_or_path && /^https?:/.test(source.url_or_path)
            "
            class="cp-pill"
            :href="source.url_or_path"
            target="_blank"
            rel="noopener"
            :title="sourceDetail(source)"
          >
            [{{ index + 1 }}]
            <span class="cp-pill-path">
              {{ source.title || source.url_or_path }}
            </span>
          </a>
          <span v-else class="cp-pill" :title="sourceDetail(source)">
            [{{ index + 1 }}]
            <span class="cp-pill-path">
              {{ source.title || source.url_or_path }}
            </span>
          </span>
        </template>
      </div>

      <div v-if="showMetaRow" class="cp-meta-row">
        <span v-if="message.meta?.confidence" :class="confidence.cls">
          <span class="cp-check">{{ confidence.icon }}</span>
          {{ confidence.label }}
        </span>
        <span v-if="message.meta?.route" class="cp-route">
          {{ routeLabel }}
        </span>
      </div>

      <div v-if="showVersionLine" class="cp-versionline">
        live: Frappe {{ message.meta?.versions?.frappe }}, ERPNext
        {{ message.meta?.versions?.erpnext }}
      </div>

      <WriteProposalCard v-if="writeProposal" :proposal="writeProposal" />

      <div v-if="message.actions" class="cp-actionrow">
        <button
          v-if="message.actions.question"
          class="cp-act"
          type="button"
          title="Ask this again"
          @click="regenerate"
        >
          Regenerate
        </button>
        <button
          class="cp-act"
          type="button"
          title="Copy answer"
          @click="copyText(message.content)"
        >
          {{ copyLabel }}
        </button>
      </div>

      <StreamStatus
        v-if="message.status === 'interrupted'"
        :code="message.interruptedCode ?? null"
        @retry="store.retryAnswer(message.id)"
      />
    </template>
  </div>
</template>
