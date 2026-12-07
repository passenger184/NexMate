<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onErrorCaptured,
  onMounted,
  ref,
  useTemplateRef,
  watch,
} from "vue";
import Composer from "./components/Composer.vue";
import HeaderActions from "./components/HeaderActions.vue";
import HistoryPanel from "./components/HistoryPanel.vue";
import Message from "./components/Message.vue";
import ProposalInbox from "./components/ProposalInbox.vue";
import ProviderSettings from "./components/ProviderSettings.vue";
import {
  clearUiError,
  reportUiError,
  setUiError,
  uiError,
} from "./lib/uiErrors";
import { useChatStore } from "./services/chatStore";

const store = useChatStore();
const root = useTemplateRef<HTMLElement>("root");
const messagesEl = useTemplateRef<HTMLElement>("messages");
const capabilityOpen = ref(false);
let lastFocus: HTMLElement | null = null;
let scrollTimer: ReturnType<typeof setTimeout> | null = null;
let themeObserver: MutationObserver | null = null;
let resizeCleanup: (() => void) | null = null;

const suggestions = computed(() =>
  store.isPreview
    ? [
        "How do I create a Sales Invoice?",
        "What fields does Customer have?",
        "How does hybrid retrieval fuse results?",
        "/explain KeyError when parsing read_file responses",
      ]
    : ["How do I create a Sales Invoice?", "What is a DocType?"],
);
const launcherVisible = computed(() => !store.state.drawerOpen);
const panelStyle = computed(() => ({
  // While expanded, the inline width is omitted so the .cp-expanded class
  // rule (min(80vw, 1024px)) can take effect — inline styles would
  // otherwise always win over the class.
  width: store.state.expanded ? undefined : `${store.state.width}px`,
  height: store.state.height ? `${store.state.height}px` : undefined,
}));

onErrorCaptured((error) => {
  reportUiError(error);
  return false;
});

function seedTheme(): void {
  if (root.value) store.seedFrappeTokens(root.value);
}

function setCapability(open: boolean): void {
  capabilityOpen.value = open;
}

function toggleDrawer(opener?: EventTarget | null): void {
  if (store.state.drawerOpen) {
    store.state.drawerOpen = false;
    capabilityOpen.value = false;
    void restoreCloseFocus();
    return;
  }
  lastFocus =
    opener instanceof HTMLElement
      ? opener
      : document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
  store.state.drawerOpen = true;
  store.state.focusTick += 1;
}

async function restoreCloseFocus(): Promise<void> {
  const target = lastFocus;
  lastFocus = null;
  await nextTick();
  if (!target || !target.isConnected) return;
  if (target.style.display === "none") return;
  try {
    target.focus();
  } catch {
    /* gone */
  }
}

async function retryAfterError(): Promise<void> {
  clearUiError();
  try {
    await store.init();
  } catch {
    setUiError("NexMate could not finish loading. The chat remains available.");
  }
}

function openHistory(): void {
  setCapability(false);
  void store.openHistory();
}

function openSettings(): void {
  setCapability(false);
  void store.openModelSettings();
}

function openProposals(): void {
  setCapability(false);
  void store.openProposals();
}

function toggleTheme(): void {
  store.toggleTheme();
}

function setMode(mode: "developer" | "employee"): void {
  store.setMode(mode);
  store.note(`Switched to ${mode} mode.`);
}

function chooseSuggestion(suggestion: string): void {
  store.input.value = suggestion;
  void store.submit();
}

function onClickOutside(event: MouseEvent): void {
  const target = event.target as HTMLElement | null;
  if (!target) return;
  if (
    capabilityOpen.value &&
    !target.closest("#cp-cap-btn, #cp-cap-menu")
  ) {
    setCapability(false);
  }
  if (
    store.state.pinned ||
    !store.state.drawerOpen ||
    target.closest("#cp-root, #cp-entry, #cp-toggle")
  ) {
    return;
  }
  if (target.closest(".modal-backdrop, .modal")) return;
  toggleDrawer();
}

function nativeModalOpen(): boolean {
  try {
    return !!document.querySelector(
      ".modal-backdrop.in, .modal.show, .modal-dialog",
    );
  } catch {
    return false;
  }
}

function onKeyDown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    if (nativeModalOpen()) return;
    if (store.state.settingsOpen) {
      store.closeModelSettings();
      return;
    }
    if (capabilityOpen.value) {
      setCapability(false);
      return;
    }
    if (store.state.proposalsOpen) {
      store.closeProposals();
      return;
    }
    if (store.state.historyOpen) {
      store.closeHistory();
      return;
    }
    if (store.state.drawerOpen) toggleDrawer();
    return;
  }
  if (!event.altKey || !(event.key === "/" || event.code === "Slash")) return;
  if (nativeModalOpen()) return;
  event.preventDefault();
  toggleDrawer();
}

function startResize(
  mode: "width" | "height" | "both",
  event: PointerEvent,
): void {
  event.preventDefault();
  const startX = event.clientX;
  const startY = event.clientY;
  const panel = messagesEl.value?.closest<HTMLElement>("#cp-panel") ?? null;
  // An expanded drawer renders wider than the stored width (the class rule
  // wins while expanded), so a drag must start from what is on screen —
  // the first setWidth() then releases the expanded state and clamps.
  const renderedWidth = store.state.expanded
    ? (panel?.getBoundingClientRect().width ?? 0)
    : 0;
  const startWidth = renderedWidth > 0 ? renderedWidth : store.state.width;
  const startHeight = store.state.height ?? panel?.clientHeight ?? 0;

  const move = (moveEvent: PointerEvent): void => {
    if (mode === "width" || mode === "both") {
      store.setWidth(startWidth + (startX - moveEvent.clientX));
    }
    if (mode === "height" || mode === "both") {
      store.setHeight(startHeight + (startY - moveEvent.clientY));
    }
  };
  const up = (): void => {
    if (mode === "width" || mode === "both") store.persistWidth();
    if (mode === "height" || mode === "both") store.persistHeight();
    document.removeEventListener("pointermove", move);
    document.removeEventListener("pointerup", up);
    document.removeEventListener("pointercancel", up);
  };
  document.addEventListener("pointermove", move);
  document.addEventListener("pointerup", up);
  document.addEventListener("pointercancel", up);
  resizeCleanup = () => {
    document.removeEventListener("pointermove", move);
    document.removeEventListener("pointerup", up);
    document.removeEventListener("pointercancel", up);
  };
}

function onScroll(): void {
  if (scrollTimer) return;
  scrollTimer = setTimeout(() => {
    scrollTimer = null;
    if (messagesEl.value) {
      store.rememberCurrentScroll(messagesEl.value.scrollTop);
    }
  }, 250);
}

function onWindowResize(): void {
  // While expanded the width follows the viewport through the .cp-expanded
  // rule; re-clamping here would also release the expanded state.
  if (!store.state.expanded) store.setWidth(store.state.width);
  if (store.state.height !== null) store.setHeight(store.state.height);
}

watch(
  () => store.state.theme,
  () => {
    void nextTick(seedTheme);
  },
);

watch(
  () => store.state.scrollTick,
  async () => {
    await nextTick();
    if (!messagesEl.value) return;
    const target = store.state.scrollTarget;
    messagesEl.value.scrollTop =
      target === null
        ? messagesEl.value.scrollHeight
        : Math.min(target, messagesEl.value.scrollHeight);
  },
);

onMounted(async () => {
  seedTheme();
  document.addEventListener("pointerdown", onClickOutside);
  document.addEventListener("keydown", onKeyDown);
  window.addEventListener("resize", onWindowResize);
  if (typeof MutationObserver === "function") {
    themeObserver = new MutationObserver(() => seedTheme());
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
  }
  try {
    await store.init();
  } catch {
    setUiError("NexMate could not finish loading. The chat remains available.");
  }
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", onClickOutside);
  document.removeEventListener("keydown", onKeyDown);
  window.removeEventListener("resize", onWindowResize);
  themeObserver?.disconnect();
  themeObserver = null;
  resizeCleanup?.();
  if (scrollTimer) clearTimeout(scrollTimer);
  store.dispose();
});
</script>

<template>
  <div
    id="cp-root"
    ref="root"
    :data-nx-theme="store.state.theme"
    data-frappe-seed="0"
  >
    <Teleport to="body">
      <button
        v-if="store.isPreview"
        id="cp-toggle"
        class="cp-toggle-float"
        type="button"
        title="NexMate"
        aria-label="Open NexMate assistant"
        :style="{ display: launcherVisible ? 'inline-flex' : 'none' }"
        @click="toggleDrawer($event.currentTarget)"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="12" r="4" fill="currentColor" />
          <circle
            cx="12"
            cy="12"
            r="8.5"
            fill="none"
            stroke="currentColor"
            stroke-width="1.5"
          />
        </svg>
      </button>
      <button
        v-else
        id="cp-entry"
        class="cp-launcher"
        type="button"
        title="NexMate (Alt+/)"
        aria-label="Open NexMate assistant"
        :style="{ display: launcherVisible ? 'inline-flex' : 'none' }"
        @click="toggleDrawer($event.currentTarget)"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="12" r="4" fill="currentColor" />
          <circle
            cx="12"
            cy="12"
            r="8.5"
            fill="none"
            stroke="currentColor"
            stroke-width="1.5"
          />
        </svg>
      </button>
    </Teleport>

    <div
      id="cp-panel"
      :class="{
        'cp-closed': !store.state.drawerOpen,
        'cp-open': store.state.drawerOpen,
        'cp-expanded': store.state.expanded,
      }"
      :style="panelStyle"
      role="dialog"
      :aria-hidden="!store.state.drawerOpen"
      :inert.prop="!store.state.drawerOpen"
      aria-label="NexMate assistant"
    >
      <HeaderActions
        :pinned="store.state.pinned"
        :theme="store.state.theme"
        :expanded="store.state.expanded"
        :desk="!store.isPreview"
        @pin="store.togglePinned()"
        @proposals="openProposals"
        @history="openHistory"
        @expand="
          store.toggleExpanded();
          store.state.focusTick += 1;
        "
        @close="toggleDrawer()"
        @theme="toggleTheme"
        @settings="openSettings"
      />
      <HistoryPanel />
      <ProposalInbox v-if="!store.isPreview" />
      <ProviderSettings />
      <div
        id="cp-resize"
        @pointerdown="startResize('width', $event)"
      />
      <div
        id="cp-resize-top"
        @pointerdown="startResize('height', $event)"
      />
      <div
        id="cp-resize-corner"
        @pointerdown="startResize('both', $event)"
      />
      <div
        id="cp-messages"
        ref="messages"
        @scroll.passive="onScroll"
      >
        <div v-if="uiError" class="cp-error-banner" role="alert">
          <span>{{ uiError }}</span>
          <button class="cp-settings-action" type="button" @click="retryAfterError">
            Retry
          </button>
          <button class="cp-settings-action" type="button" @click="clearUiError">
            Reset
          </button>
        </div>
        <Message
          v-for="message in store.state.messages"
          :key="message.id"
          v-memo="[
            message.status,
            message.content,
            message.streamingPlain,
            message.meta,
            message.card,
            message.actions,
          ]"
          :message="message"
        />
        <div v-if="store.isEmpty.value" class="cp-empty">
          <div class="cp-empty-title">
            Your ERP workspace, with an AI companion.
          </div>
          <button
            v-for="suggestion in suggestions"
            :key="suggestion"
            class="cp-suggestion"
            type="button"
            @click="chooseSuggestion(suggestion)"
          >
            {{ suggestion }}
          </button>
          <div class="cp-empty-hint">
            {{
              store.isPreview
                ? "Tools: /read /search /explain /edit"
                : "Ask about ERPNext — answers cite their sources."
            }}
          </div>
        </div>
      </div>
      <Composer
        :capability-open="capabilityOpen"
        @capability="setCapability(!capabilityOpen)"
        @mode="setMode"
        @settings="openSettings"
      />
    </div>
  </div>
</template>
