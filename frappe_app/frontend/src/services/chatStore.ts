import {
  computed,
  effectScope,
  markRaw,
  onScopeDispose,
  reactive,
  ref,
  type ComputedRef,
  type Ref,
} from "vue";
import { clampDrawerHeight, clampDrawerWidth } from "../lib/geometry";
import { errorText, statusFor } from "../lib/provider";
import {
  read,
  rememberScroll,
  remove,
  restoreScroll,
  STORAGE_KEYS,
  write,
} from "../lib/storage";
import type {
  ActiveModel,
  AskResponse,
  ChatPhase,
  ChatMessage,
  EditProposal,
  HistoryEntry,
  MessageMeta,
  Mode,
  ModelInfo,
  ProviderConnection,
  ProviderModel,
  ProviderSpec,
  Theme,
  Turn,
  WriteProposalProjection,
} from "../lib/types";
import { asWriteProposal } from "../lib/writeProposal";
import {
  DESK_UNAVAILABLE,
  chatRequest,
  errorKind,
  errorStatus,
  frappeClient,
  frappeCall,
  isPreviewPage,
  post,
} from "./gateway";
import { subscribeChatDeltas } from "./realtime";
import {
  decideProposal as decideProposalRequest,
  executeProposal as executeProposalRequest,
  getProposal,
  listProposals,
  proposalErrorText,
  type ProposalDetail,
  type ProposalDecision,
} from "./proposals";

let nextMessageId = 1;
const STREAM_FLUSH_FALLBACK_MS = 100;

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function asRecord(value: unknown): Record<string, unknown> {
  return isRecord(value) ? value : {};
}

function newMessage(
  role: ChatMessage["role"],
  content = "",
  status: ChatMessage["status"] = "done",
): ChatMessage {
  return { id: nextMessageId++, role, content, status };
}

export interface ChatState {
  conversationId: string | null;
  conversationToken: number;
  activeStreamToken: number | null;
  mode: Mode;
  theme: Theme;
  phase: ChatPhase;
  busy: boolean;
  streaming: boolean;
  streamingMessageId: number | null;
  streamText: string;
  streamQuestion: string | null;
  streamInterrupted: boolean;
  streamErrorCode: string | null;
  abortController: AbortController | null;
  messages: ChatMessage[];
  history: HistoryEntry[];
  historyOpen: boolean;
  historyLoading: boolean;
  historyError: boolean;
  historyQuery: string;
  settingsOpen: boolean;
  settingsLoading: boolean;
  settingsError: string | null;
  settingsMessage: string | null;
  proposalsOpen: boolean;
  proposalsLoading: boolean;
  proposalsError: string | null;
  proposals: WriteProposalProjection[];
  proposalDetail: ProposalDetail | null;
  proposalBusy: boolean;
  proposalNotice: string | null;
  proposalNoticeTone: "ok" | "danger" | "info";
  modelInfo: ModelInfo | null;
  connections: ProviderConnection[];
  active: ActiveModel | null;
  modelLoaded: boolean;
  drawerOpen: boolean;
  pinned: boolean;
  expanded: boolean;
  width: number;
  height: number | null;
  scrollTick: number;
  scrollTarget: number | null;
  focusTick: number;
}

interface GroupedModels {
  id: string;
  label: string;
  models: ProviderModel[];
}

export interface ChatStore {
  state: ChatState;
  input: Ref<string>;
  isPreview: boolean;
  isEmpty: ComputedRef<boolean>;
  filteredHistory: ComputedRef<HistoryEntry[]>;
  groupedModels: ComputedRef<GroupedModels[]>;
  activeModelValue: ComputedRef<string>;
  activeLabel: ComputedRef<string>;
  activeConsentLabel: ComputedRef<string>;
  init(): Promise<void>;
  dispose(): void;
  persist(): void;
  seedFrappeTokens(root: HTMLElement): void;
  toggleTheme(): void;
  setMode(mode: Mode): void;
  togglePinned(): void;
  setPinned(pinned: boolean): void;
  toggleExpanded(): void;
  setWidth(width: number): void;
  setHeight(height: number | null): void;
  persistWidth(): void;
  persistHeight(): void;
  requestScrollBottom(): void;
  requestScrollTo(top: number): void;
  rememberCurrentScroll(top: number): void;
  note(text: string): void;
  freshChat(): void;
  submit(): Promise<void>;
  stopStreaming(): void;
  retryAnswer(messageId: number): Promise<void>;
  regenerate(question: string): Promise<void>;
  openHistory(): Promise<void>;
  closeHistory(): void;
  openProposals(): Promise<void>;
  closeProposals(): void;
  refreshProposals(): Promise<void>;
  selectProposal(id: string): Promise<void>;
  decideSelectedProposal(
    decision: ProposalDecision,
    reason?: string,
  ): Promise<void>;
  executeSelectedProposal(): Promise<void>;
  selectConversation(id: string): Promise<void>;
  deleteConversation(id: string): Promise<void>;
  openModelSettings(): Promise<void>;
  closeModelSettings(): void;
  loadModelSettings(message?: string): Promise<void>;
  saveProviderConnection(payload: Record<string, unknown>): Promise<void>;
  testAndSync(id: string): Promise<string | null>;
  activateModel(connection: string | null, model: string | null): Promise<void>;
  saveProviderModel(
    connection: string,
    modelId: string,
    label: string,
    enabled: boolean,
  ): Promise<void>;
  deleteProviderModel(connection: string, modelId: string): Promise<void>;
  deleteProviderConnection(id: string): Promise<void>;
  providerSpec(provider?: string): ProviderSpec;
  providerName(provider?: string): string;
  statusFor: typeof statusFor;
  errorText: typeof errorText;
  streamEvent(data: unknown): void;
}

export function createChatStore(): ChatStore {
  const preview = isPreviewPage();
  const state = reactive<ChatState>({
    conversationId: null,
    conversationToken: 0,
    activeStreamToken: null,
    mode: "developer",
    theme: "light",
    phase: "idle",
    busy: false,
    streaming: false,
    streamingMessageId: null,
    streamText: "",
    streamQuestion: null,
    streamInterrupted: false,
    streamErrorCode: null,
    abortController: null,
    messages: [],
    history: [],
    historyOpen: false,
    historyLoading: false,
    historyError: false,
    historyQuery: "",
    settingsOpen: false,
    settingsLoading: false,
    settingsError: null,
    settingsMessage: null,
    proposalsOpen: false,
    proposalsLoading: false,
    proposalsError: null,
    proposals: [],
    proposalDetail: null,
    proposalBusy: false,
    proposalNotice: null,
    proposalNoticeTone: "info",
    modelInfo: null,
    connections: [],
    active: null,
    modelLoaded: false,
    drawerOpen: false,
    pinned: false,
    expanded: false,
    width: 440,
    height: null,
    scrollTick: 0,
    scrollTarget: null,
    focusTick: 0,
  });

  const input = ref("");
  let pendingStart: Promise<void> | null = null;
  let disposeRealtime: (() => void) | null = null;
  let flushTimer: ReturnType<typeof setTimeout> | null = null;
  let rafId: number | null = null;
  let streamBuffer = "";
  // Which event kind set the interrupted flag. A dropped stream is followed by
  // a buffered final for the SAME turn (the maintained contract keeps the
  // partial), while a provider_error makes that request throw, so a successful
  // final after one can only be a stale event from an earlier turn.
  let streamInterruptedBy: "provider" | "stream" | null = null;
  let modelRequestSeq = 0;
  let disposed = false;
  const scope = effectScope();

  const isEmpty = computed(() => state.messages.length === 0);
  const filteredHistory = computed(() => {
    const query = state.historyQuery.trim().toLowerCase();
    if (!query) return state.history;
    return state.history.filter((entry) =>
      `${entry.snippet} ${entry.created}`.toLowerCase().includes(query),
    );
  });
  const allowUserConfigs = computed(
    () => state.modelInfo?.allow_user_configs === true,
  );
  const groupedModels = computed<GroupedModels[]>(() => {
    if (!allowUserConfigs.value) return [];
    return state.connections
      .map((connection) => ({
        id: connection.id,
        label:
          `${providerName(connection.provider)} — ` +
          (connection.label || connection.id),
        models: (connection.models || []).filter((model) => model.enabled),
      }))
      .filter((group) => group.models.length > 0);
  });
  const activeModelValue = computed(() =>
    state.active ? `${state.active.connection}::${state.active.model}` : "",
  );
  const activeLabel = computed(() => {
    if (!state.active) return "Server default";
    const connection = state.connections.find(
      (candidate) => candidate.id === state.active?.connection,
    );
    if (!connection) return state.active.model || "Server default";
    const model = (connection.models || []).find(
      (candidate) => candidate.model_id === state.active?.model,
    );
    return `${model?.label || model?.model_id || state.active.model} · ${
      connection.label || connection.id
    }`;
  });

  const activeConsentLabel = computed(() => {
    if (!state.active) return "";
    const connection = state.connections.find(
      (candidate) => candidate.id === state.active?.connection,
    );
    if (!connection) return "";
    const spec = providerSpec(connection.provider);
    if (spec.local) return "Local";
    const consent = connection.consent || {};
    const labels: string[] = [];
    if (consent.prompt) labels.push("prompts");
    if (consent.history) labels.push("history");
    if (consent.company_content) labels.push("company docs/code");
    if (consent.live_result) labels.push("live ERP");
    if (!consent.master || labels.length === 0) return "Cloud: off";
    if (labels.length === 4) return "Cloud: all data";
    return `Cloud: ${labels.join(" + ")}`;
  });

  function providerSpec(provider?: string): ProviderSpec {
    if (!provider) return {};
    return state.modelInfo?.providers?.[provider] || {};
  }

  function providerName(provider?: string): string {
    return providerSpec(provider).label || provider || "Provider";
  }

  function loadState(): void {
    try {
      state.conversationId = read(STORAGE_KEYS.conversation) || null;
      state.mode =
        read(STORAGE_KEYS.mode) === "employee" ? "employee" : "developer";
      const storedTheme = read(STORAGE_KEYS.theme);
      state.theme =
        storedTheme === "dark"
          ? "dark"
          : storedTheme === "light"
            ? "light"
            : window.matchMedia?.("(prefers-color-scheme: dark)").matches
              ? "dark"
              : "light";
      const width = Number.parseInt(read(STORAGE_KEYS.width) || "", 10);
      state.width = clampDrawerWidth(Number.isNaN(width) ? 440 : width);
      const height = Number.parseInt(read(STORAGE_KEYS.height) || "", 10);
      state.height = Number.isNaN(height) ? null : clampDrawerHeight(height);
      state.pinned = read(STORAGE_KEYS.pinned) === "1";
    } catch {
      /* private mode */
    }
  }

  function persist(): void {
    if (state.conversationId) {
      write(STORAGE_KEYS.conversation, state.conversationId);
    } else {
      remove(STORAGE_KEYS.conversation);
    }
    write(STORAGE_KEYS.mode, state.mode);
    write(STORAGE_KEYS.theme, state.theme);
  }

  function applyBootCapability(): void {
    if (preview) return;
    try {
      const capability =
        frappeClient()?.boot?.copilot_settings?.capability || null;
      if (capability === "developer" || capability === "employee") {
        state.mode = capability;
      }
    } catch {
      /* stub or old bench: keep the stored value */
    }
  }

  function seedFrappeTokens(root: HTMLElement): void {
    try {
      const deskTheme = document.documentElement.getAttribute("data-theme");
      const match = !!deskTheme && deskTheme === state.theme;
      root.dataset.frappeSeed = match ? "1" : "0";
      if (!match) return;
      const styles = getComputedStyle(document.documentElement);
      const colorRe = /^(#(?:[0-9a-f]{3}|[0-9a-f]{6})|rgba?\([^)]+\))$/i;
      const pairs = [
        ["--frappe-card-bg", "--card-bg"],
        ["--frappe-border-color", "--border-color"],
        ["--frappe-text-color", "--text-color"],
        ["--frappe-bg-light-gray", "--bg-light-gray"],
      ];
      for (const [target, source] of pairs) {
        const value = (styles.getPropertyValue(source) || "").trim();
        if (value && colorRe.test(value)) {
          root.style.setProperty(target, value);
        }
      }
    } catch {
      /* stub or unusual theme: defaults remain */
    }
  }

  function toggleTheme(): void {
    state.theme = state.theme === "dark" ? "light" : "dark";
    write(STORAGE_KEYS.theme, state.theme);
  }

  function setMode(mode: Mode): void {
    state.mode = mode === "employee" ? "employee" : "developer";
    persist();
  }

  function setPinned(pinned: boolean): void {
    state.pinned = pinned;
    write(STORAGE_KEYS.pinned, pinned ? "1" : "0");
  }

  function togglePinned(): void {
    setPinned(!state.pinned);
  }

  function toggleExpanded(): void {
    state.expanded = !state.expanded;
  }

  function setWidth(width: number): void {
    // An explicit width drag takes over from the expanded class rule.
    state.expanded = false;
    state.width = clampDrawerWidth(width);
  }

  function setHeight(height: number | null): void {
    state.height = height === null ? null : clampDrawerHeight(height);
  }

  function persistWidth(): void {
    write(STORAGE_KEYS.width, String(state.width));
  }

  function persistHeight(): void {
    if (state.height !== null) {
      write(STORAGE_KEYS.height, String(state.height));
    }
  }

  function requestScrollBottom(): void {
    state.scrollTarget = null;
    state.scrollTick += 1;
  }

  function requestScrollTo(top: number): void {
    state.scrollTarget = top;
    state.scrollTick += 1;
  }

  function rememberCurrentScroll(top: number): void {
    rememberScroll(state.conversationId, top);
  }

  function pushMessage(message: ChatMessage): ChatMessage {
    state.messages.push(message);
    return state.messages[state.messages.length - 1];
  }

  function addUser(content: string): ChatMessage {
    const message = pushMessage(newMessage("user", content));
    requestScrollBottom();
    return message;
  }

  function addAssistantShell(): ChatMessage {
    const message = pushMessage(newMessage("assistant", "", "typing"));
    requestScrollBottom();
    return message;
  }

  function lastUserQuestion(): string | null {
    for (let index = state.messages.length - 1; index >= 0; index -= 1) {
      const message = state.messages[index];
      if (message.role === "user") return message.content;
    }
    return null;
  }

  function fillAssistant(
    message: ChatMessage,
    content: string,
    meta: MessageMeta = {},
    actions?: ChatMessage["actions"],
  ): void {
    message.role = "assistant";
    message.status = "done";
    message.streamingPlain = false;
    message.content = content;
    message.meta = meta;
    message.actions = actions;
    message.card = undefined;
    message.interruptedCode = null;
    state.phase = "idle";
    requestScrollBottom();
  }

  function cancelFlush(): void {
    if (flushTimer !== null) {
      clearTimeout(flushTimer);
      flushTimer = null;
    }
    if (rafId !== null && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  function flushStream(): void {
    cancelFlush();
    if (!streamBuffer) return;
    state.streamText += streamBuffer;
    streamBuffer = "";
    if (state.streamingMessageId === null) return;
    const message = state.messages.find(
      (candidate) => candidate.id === state.streamingMessageId,
    );
    if (message) {
      message.content = state.streamText;
      message.status = "streaming";
    }
    requestScrollBottom();
  }

  function scheduleFlush(): void {
    if (flushTimer !== null || rafId !== null) return;
    if (typeof requestAnimationFrame === "function") {
      rafId = requestAnimationFrame(() => {
        rafId = null;
        flushStream();
      });
      // rAF can be starved in background tabs or blocked by a long task.
      // Keep the visible delta stream bounded by a wall-clock fallback.
      flushTimer = setTimeout(() => {
        flushTimer = null;
        if (rafId !== null && typeof cancelAnimationFrame === "function") {
          cancelAnimationFrame(rafId);
          rafId = null;
        }
        flushStream();
      }, STREAM_FLUSH_FALLBACK_MS);
      return;
    }
    flushTimer = setTimeout(() => {
      flushTimer = null;
      flushStream();
    }, 60);
  }

  function showInterrupted(message: ChatMessage, code: string | null): void {
    message.status = "interrupted";
    message.interruptedCode = code;
    state.phase = "interrupted";
    requestScrollBottom();
  }

  function codeFromError(err: unknown): string | null {
    const text = String((err as Error | null)?.message || "");
    const codes = [
      "invalid_key",
      "model_not_found",
      "rate_limited",
      "unreachable",
      "bad_base_url",
      "provider_error",
    ];
    return codes.find((code) => text.includes(code)) || null;
  }

  function streamEvent(data: unknown): void {
    if (!isRecord(data)) return;
    if (data.conversation_id !== state.conversationId) return;
    if (
      state.streamingMessageId === null ||
      state.activeStreamToken !== state.conversationToken
    ) {
      return;
    }
    const message = state.messages.find(
      (candidate) => candidate.id === state.streamingMessageId,
    );
    if (!message) return;

    if (data.kind === "delta" && typeof data.text === "string") {
      streamBuffer += data.text;
      scheduleFlush();
      return;
    }
    if (data.kind === "replace" && typeof data.text === "string") {
      cancelFlush();
      // A corrective replacement means this turn is streaming normally again:
      // any interruption state (including a stale event from an earlier turn)
      // must not suppress the final response that follows.
      streamInterruptedBy = null;
      state.streamInterrupted = false;
      state.streamErrorCode = null;
      state.streamText = data.text;
      streamBuffer = "";
      message.content = state.streamText;
      message.status = "streaming";
      message.streamingPlain = false;
      requestScrollBottom();
      return;
    }
    if (data.kind === "provider_error") {
      flushStream();
      streamInterruptedBy = "provider";
      state.streamInterrupted = true;
      state.streamErrorCode =
        typeof data.code === "string" ? data.code : null;
      state.phase = "interrupted";
      showInterrupted(message, state.streamErrorCode);
      return;
    }
    if (data.kind === "error") {
      // Terminal contract failure: the gateway throws after publishing it, so
      // this request cannot produce a successful final and a later one can
      // only be stale, exactly like provider_error.
      flushStream();
      streamInterruptedBy = "provider";
      state.streamInterrupted = true;
      state.streamErrorCode = null;
      state.phase = "interrupted";
      showInterrupted(message, null);
      return;
    }
    if (data.kind === "interrupted") {
      // Dropped stream: the same turn then returns a buffered final. The
      // maintained contract keeps the partial and must not paint it over.
      flushStream();
      streamInterruptedBy = "stream";
      state.streamInterrupted = true;
      state.streamErrorCode = null;
      state.phase = "interrupted";
      showInterrupted(message, null);
      return;
    }
    if (data.kind === "reconcile") {
      // Older gateways could ask the client to discard the partial. Keep it:
      // the buffered final must not erase what the user already saw.
      return;
    }
    if (data.kind === "done") {
      // Terminal marker; the validated final response reconciles on arrival.
    }
  }

  function startRealtime(): void {
    if (preview || disposeRealtime || disposed) return;
    scope.run(() => {
      const stop = subscribeChatDeltas(streamEvent);
      disposeRealtime = stop;
      onScopeDispose(() => {
        stop();
        if (disposeRealtime === stop) disposeRealtime = null;
      });
    });
  }

  async function startDeskConversation(token?: number): Promise<void> {
    const message = asRecord(await frappeCall("start_conversation", {}));
    if (typeof message.conversation_id !== "string") {
      throw new Error("NexMate assistant is unavailable. Please try again later.");
    }
    // A newer New chat / conversation switch supersedes this in-flight start.
    // Without this guard two creations resolving out of order leave the older
    // conversation active.
    if (token !== undefined && token !== state.conversationToken) return;
    state.conversationId = message.conversation_id;
    persist();
  }

  function ensureNewConversation(): void {
    const token = state.conversationToken;
    state.conversationId = null;
    state.phase = "starting";
    persist();
    const pending = startDeskConversation(token)
      .catch(() => undefined)
      .then(() => {
        if (pendingStart === pending) pendingStart = null;
        if (token === state.conversationToken && state.phase === "starting") {
          state.phase = "idle";
        }
      });
    pendingStart = pending;
  }

  function renderTurns(turns: Turn[]): void {
    state.messages.splice(0, state.messages.length);
    for (const turn of turns) {
      if (!turn || typeof turn.content !== "string") continue;
      if (turn.role === "user") {
        pushMessage(newMessage("user", turn.content));
      } else if (turn.role === "assistant") {
        const message = pushMessage(newMessage("assistant", turn.content));
        message.actions = { question: lastUserQuestion() };
      }
    }
  }

  async function restoreDeskConversation(): Promise<void> {
    const token = state.conversationToken;
    if (!state.conversationId) {
      await startDeskConversation(token);
      return;
    }
    const storedId = state.conversationId;
    try {
      const message = asRecord(
        await frappeCall("get_conversation", { conversation_id: storedId }),
      );
      if (token !== state.conversationToken) return;
      if (state.conversationId !== storedId) return;
      const turns = Array.isArray(message.turns)
        ? (message.turns as Turn[])
        : [];
      renderTurns(turns);
      const top = restoreScroll(storedId);
      if (top !== null) requestScrollTo(top);
      else requestScrollBottom();
    } catch {
      if (token !== state.conversationToken) return;
      state.conversationId = null;
      persist();
      await startDeskConversation(token);
    }
  }

  function startNewChat(): void {
    state.conversationToken += 1;
    state.busy = false;
    state.streaming = false;
    state.phase = "starting";
    state.streamingMessageId = null;
    state.streamText = "";
    state.streamQuestion = null;
    state.streamInterrupted = false;
    state.streamErrorCode = null;
    state.abortController = null;
    streamBuffer = "";
    cancelFlush();
    state.messages.splice(0, state.messages.length);
    state.historyOpen = false;
    state.proposalsOpen = false;
    requestScrollBottom();
    if (preview) {
      state.conversationId = null;
      persist();
      state.phase = "idle";
    } else {
      ensureNewConversation();
    }
    state.focusTick += 1;
  }

  async function askOrchestrate(
    question: string,
    existingMessage?: ChatMessage,
  ): Promise<void> {
    const conversationToken = state.conversationToken;
    const message = existingMessage || addAssistantShell();
    if (existingMessage) {
      existingMessage.content = "";
      existingMessage.meta = undefined;
      existingMessage.card = undefined;
      existingMessage.actions = undefined;
      existingMessage.interruptedCode = null;
    }
    state.activeStreamToken = conversationToken;
    state.streamingMessageId = message.id;
    state.streamText = "";
    state.streamInterrupted = false;
    state.streamErrorCode = null;
    state.streamQuestion = question;
    streamBuffer = "";
    streamInterruptedBy = null;
    state.abortController =
      typeof AbortController === "function"
        ? markRaw(new AbortController())
        : null;
    state.streaming = true;
    state.phase = "streaming";
    message.status = "streaming";
    message.streamingPlain = true;

    try {
      const response = await chatRequest(question, {
        mode: state.mode,
        getConversationId: () => state.conversationId,
        pendingStart,
        abortController: state.abortController,
        isCurrent: () => conversationToken === state.conversationToken,
      });
      if (conversationToken !== state.conversationToken) return;
      state.streamingMessageId = null;
      if (response.conversation_id) {
        state.conversationId = response.conversation_id;
      }
      if (
        !preview &&
        (response.mode === "employee" || response.mode === "developer")
      ) {
        state.mode = response.mode;
      }
      // A dropped stream is followed by a buffered final for this same turn;
      // the maintained contract keeps the partial and must not paint that
      // final over it. A provider_error makes its request throw, so a
      // successful final after one can only be a stale event from an earlier
      // turn and must not discard the real answer.
      if (streamInterruptedBy === "stream") {
        showInterrupted(message, state.streamErrorCode);
        return;
      }
      state.streamInterrupted = false;
      state.streamErrorCode = null;
      persist();
      fillAssistant(
        message,
        response.answer,
        {
          confidence: response.confidence,
          route: response.route,
          route_how: response.route_how,
          sources: response.sources,
          versions: response.version_info,
        },
        { question },
      );
      // A durable proposal is display-only here: the server owns its state and
      // this card has no decision or execution control.
      const proposal = asWriteProposal(response.write_proposal);
      if (proposal) {
        message.card = { kind: "write_proposal", proposal };
      }
    } catch (err) {
      if (conversationToken !== state.conversationToken) return;
      // A delta may still be buffered behind the rAF/100 ms timer. Flush it
      // before choosing the error path so the partial the user already saw is
      // not replaced by a bare error. flushStream() clears the buffer, so the
      // text is reconciled once and never duplicated.
      flushStream();
      if (state.streamText || state.streamInterrupted) {
        state.streamInterrupted = true;
        showInterrupted(message, codeFromError(err) || state.streamErrorCode);
        return;
      }
      throw err;
    } finally {
      if (conversationToken !== state.conversationToken) return;
      state.streaming = false;
      state.streamingMessageId = null;
      state.abortController = null;
      cancelFlush();
    }
  }

  function fillCommand(
    message: ChatMessage,
    content: string,
    route: string,
    sources: MessageMeta["sources"] = [],
  ): void {
    fillAssistant(message, content, {
      confidence: "high",
      route,
      sources,
    });
  }

  async function handleCommand(text: string): Promise<void> {
    const message = addAssistantShell();
    if (!preview) {
      fillAssistant(message, DESK_UNAVAILABLE);
      return;
    }
    const space = text.indexOf(" ");
    const command = (space === -1 ? text : text.slice(0, space)).toLowerCase();
    const rest = space === -1 ? "" : text.slice(space + 1).trim();
    const route = command.slice(1);

    if (command === "/read") {
      if (!rest) {
        fillAssistant(message, "Usage: `/read <path>`");
        return;
      }
      const result = asRecord(
        await post("/tools/read_file", { path: rest }),
      );
      fillCommand(
        message,
        `\`${String(result.path || rest)}\` — ${String(
          result.line_count ?? 0,
        )} lines\n\n\`\`\`\n${String(result.content || "")}\n\`\`\``,
        route,
        [{ title: String(result.path || rest) }],
      );
      return;
    }
    if (command === "/search") {
      if (!rest) {
        fillAssistant(message, "Usage: `/search <pattern>`");
        return;
      }
      const result = asRecord(await post("/tools/search", { query: rest }));
      const matches = Array.isArray(result.matches) ? result.matches : [];
      const lines = matches
        .map((match) => {
          const row = asRecord(match);
          return `- \`${String(row.path || "")}:${String(
            row.line_number ?? "",
          )}\` ${String(row.line || "")}`;
        })
        .join("\n");
      fillCommand(
        message,
        `${String(result.total_matches ?? 0)} matches across ${String(
          result.files_searched ?? 0,
        )} files${result.truncated ? " **(truncated)**" : ""}\n\n${
          lines || "_no matches_"
        }`,
        route,
      );
      return;
    }
    if (command === "/explain") {
      const result = asRecord(
        await post("/tools/explain", { description: rest }),
      );
      if (!result.located) {
        fillAssistant(message, String(result.explanation || ""));
        return;
      }
      const sources = Array.isArray(result.sources)
        ? result.sources.map((source) => {
            const row = asRecord(source);
            return {
              title: String(row.path || ""),
              section: `lines ${String(row.line_start ?? "")}-${String(
                row.line_end ?? "",
              )}`,
            };
          })
        : [];
      fillCommand(
        message,
        String(result.explanation || ""),
        route,
        sources,
      );
      return;
    }
    if (command === "/edit") {
      const parts = rest.split("::").map((part) => part.trim());
      if (parts.length < 4) {
        fillAssistant(
          message,
          "Usage: `/edit path :: find :: replace :: reason`",
        );
        return;
      }
      const [path, find, replace, ...reasonParts] = parts;
      const reason = reasonParts.join(" :: ");
      const proposal = (await post("/tools/propose_edit", {
        path,
        find,
        replace,
        message: reason.slice(0, 200),
      })) as EditProposal;
      message.content = "";
      message.status = "done";
      message.meta = {
        route: "edit proposal",
        expiresMinutes: proposal.expires_minutes,
      };
      message.card = { kind: "edit", proposal };
      message.actions = undefined;
      requestScrollBottom();
      return;
    }
    fillAssistant(
      message,
      "Unknown command. Available: `/read /search /explain /edit`",
    );
  }

  function systemNote(text: string): void {
    const last = state.messages[state.messages.length - 1];
    if (
      last &&
      last.role === "note" &&
      last.content === text
    ) {
      requestScrollBottom();
      return;
    }
    pushMessage(newMessage("note", text));
    requestScrollBottom();
  }

  function appendError(
    detail: string,
    options: { kind: "server" | "network"; status?: number },
  ): void {
    const last = state.messages[state.messages.length - 1];
    // Reuse the id only when replacing the trailing assistant turn; otherwise
    // allocate a fresh id. Reusing a user/error id would create duplicate
    // :key values in App.vue's message loop, e.g. after consecutive failures.
    const error = {
      id: last && last.role === "assistant" ? last.id : nextMessageId++,
      role: "error" as const,
      content: "",
      status: "error" as const,
      error: {
        kind: options.kind,
        status: options.status,
        detail,
      },
    };
    if (last && last.role === "assistant") {
      Object.assign(last, error);
    } else {
      state.messages.push(error);
    }
    state.phase = "error";
    requestScrollBottom();
  }

  async function submit(): Promise<void> {
    const question = input.value.trim();
    if (!question || state.busy) return;
    if (
      preview &&
      question.startsWith("/") &&
      question.trim().split(/\s+/).length === 1 &&
      ["/read", "/search", "/explain"].includes(question.toLowerCase())
    ) {
      systemNote(
        `${question} needs an argument, e.g. ${question} <something>`,
      );
      return;
    }
    const conversationToken = state.conversationToken;
    state.busy = true;
    state.phase = "sending";
    addUser(question);
    input.value = "";
    try {
      if (question.startsWith("/")) await handleCommand(question);
      else await askOrchestrate(question);
    } catch (err) {
      if (conversationToken !== state.conversationToken) return;
      appendError(String((err as Error | null)?.message || err), {
        kind: errorKind(err),
        status: errorStatus(err),
      });
    } finally {
      if (conversationToken !== state.conversationToken) return;
      state.busy = false;
      if (state.phase === "sending" || state.phase === "streaming") {
        state.phase = "idle";
      }
      state.focusTick += 1;
    }
  }

  function stopStreaming(): void {
    if (!state.streaming) return;
    try {
      state.abortController?.abort();
    } catch {
      /* already gone */
    }
    state.conversationToken += 1;
    state.streaming = false;
    state.phase = "stopped";
    cancelFlush();
    streamBuffer = "";
    const message =
      state.streamingMessageId === null
        ? null
        : state.messages.find(
            (candidate) => candidate.id === state.streamingMessageId,
          );
    if (message) {
      message.role = "note";
      message.status = "stopped";
      message.content = "Generation stopped.";
      message.meta = undefined;
      message.card = undefined;
      message.actions = undefined;
    }
    state.streamingMessageId = null;
    state.streamText = "";
    state.streamInterrupted = false;
    state.streamErrorCode = null;
    state.abortController = null;
    state.busy = false;
    state.focusTick += 1;
    requestScrollBottom();
  }

  async function retryAnswer(messageId: number): Promise<void> {
    const message = state.messages.find(
      (candidate) => candidate.id === messageId,
    );
    const question = state.streamQuestion;
    if (!message || !question || state.busy) return;
    const conversationToken = state.conversationToken;
    state.busy = true;
    state.phase = "sending";
    try {
      await askOrchestrate(question, message);
    } catch (err) {
      if (conversationToken !== state.conversationToken) return;
      state.streamInterrupted = true;
      showInterrupted(message, codeFromError(err));
    } finally {
      if (conversationToken !== state.conversationToken) return;
      state.busy = false;
      state.focusTick += 1;
    }
  }

  async function regenerate(question: string): Promise<void> {
    if (state.busy || state.streaming) return;
    input.value = question;
    await submit();
  }

  async function openHistory(): Promise<void> {
    state.historyOpen = true;
    state.proposalsOpen = false;
    state.historyQuery = "";
    state.historyError = false;
    state.historyLoading = true;
    try {
      const result = asRecord(await frappeCall("list_conversations", {}));
      const rows = Array.isArray(result.conversations)
        ? result.conversations
        : [];
      state.history = rows
        .map((row) => asRecord(row))
        .filter((row) => typeof row.id === "string")
        .map((row) => ({
          id: String(row.id),
          created: String(row.created || ""),
          snippet: typeof row.snippet === "string" ? row.snippet : "",
        }));
      state.historyLoading = false;
    } catch {
      state.historyLoading = false;
      state.historyError = true;
    }
  }

  function closeHistory(): void {
    state.historyOpen = false;
  }

  // -- proposal inbox (Desk only) ---------------------------------------
  //
  // The inbox is a Desk surface only: every call goes through `frappeCall`,
  // and the preview page never builds a proposal request. No local state is
  // ever treated as a decision or an execution result; after every action the
  // projection and the list are read back from the server.

  function noteProposal(
    text: string,
    tone: "ok" | "danger" | "info",
  ): void {
    state.proposalNotice = text;
    state.proposalNoticeTone = tone;
  }

  async function reloadProposals(): Promise<void> {
    state.proposals = await listProposals();
  }

  async function refreshAfterProposalAction(
    id: string,
    keepDetail: boolean,
  ): Promise<boolean> {
    let complete = true;
    try {
      await reloadProposals();
    } catch {
      complete = false;
    }
    if (!keepDetail) {
      state.proposalDetail = null;
      return complete;
    }
    try {
      state.proposalDetail = await getProposal(id);
    } catch {
      state.proposalDetail = null;
      complete = false;
    }
    return complete;
  }

  async function openProposals(): Promise<void> {
    if (preview) return;
    state.historyOpen = false;
    state.settingsOpen = false;
    state.proposalsOpen = true;
    state.proposalNotice = null;
    await refreshProposals();
  }

  function closeProposals(): void {
    state.proposalsOpen = false;
  }

  async function refreshProposals(): Promise<void> {
    if (preview) return;
    state.proposalsLoading = true;
    state.proposalsError = null;
    try {
      await reloadProposals();
    } catch (err) {
      state.proposalsError = proposalErrorText(err);
    } finally {
      state.proposalsLoading = false;
    }
    const id = state.proposalDetail?.proposal.proposal_id;
    if (!id) return;
    try {
      state.proposalDetail = await getProposal(id);
    } catch {
      state.proposalDetail = null;
      noteProposal("Proposal not found.", "danger");
    }
  }

  async function selectProposal(id: string): Promise<void> {
    if (preview || state.proposalBusy) return;
    state.proposalBusy = true;
    state.proposalNotice = null;
    try {
      state.proposalDetail = await getProposal(id);
    } catch (err) {
      state.proposalDetail = null;
      noteProposal(proposalErrorText(err), "danger");
      // A proposal the server no longer returns for this owner must stop
      // showing its bounded summary too, so the list is read again. If that
      // compensating read fails, report its own error, not the first one.
      try {
        await reloadProposals();
      } catch (refreshErr) {
        state.proposalsError = proposalErrorText(refreshErr);
      }
    } finally {
      state.proposalBusy = false;
    }
  }

  async function decideSelectedProposal(
    decision: ProposalDecision,
    reason?: string,
  ): Promise<void> {
    const detail = state.proposalDetail;
    if (preview || state.proposalBusy || !detail) return;
    const proposal = detail.proposal;
    // The server owns `can_decide`; a stale or crafted client state cannot
    // decide a proposal this control is not offered for.
    if (proposal.can_decide !== true) return;
    state.proposalBusy = true;
    state.proposalNotice = null;
    try {
      const result = await decideProposalRequest(
        proposal.proposal_id,
        decision,
        reason,
      );
      const feedback = result.feedback ? `: ${result.feedback}` : "";
      if (decision === "approve") {
        noteProposal(
          "Approved. The write is not executed; execution is a separate, explicit step.",
          "ok",
        );
      } else if (decision === "edit") {
        noteProposal(
          `Request changes recorded${feedback}. Ask for a revised proposal in chat.`,
          "info",
        );
      } else {
        noteProposal(`Rejected${feedback}.`, "info");
      }
      // The decision is never terminal locally: read the decided proposal and
      // the list back from the server.
      const refreshed = await refreshAfterProposalAction(
        proposal.proposal_id,
        true,
      );
      if (!refreshed) {
        state.proposalNotice =
          `${state.proposalNotice} Refresh to see the latest state.`;
      }
    } catch (err) {
      noteProposal(proposalErrorText(err), "danger");
    } finally {
      state.proposalBusy = false;
    }
  }

  async function executeSelectedProposal(): Promise<void> {
    const detail = state.proposalDetail;
    if (preview || state.proposalBusy || !detail) return;
    const proposal = detail.proposal;
    // Execution is only ever offered for a stored approval the server says is
    // executable now; the API rechecks everything again.
    if (proposal.status !== "approved" || proposal.can_execute !== true) return;
    state.proposalBusy = true;
    state.proposalNotice = null;
    try {
      const result = await executeProposalRequest(proposal.proposal_id);
      const target = result.result.docname || "the target record";
      const audit = result.audit_correlation || "unavailable";
      if (result.status === "succeeded") {
        noteProposal(
          `Write executed: ${target} (docstatus ${result.result.docstatus}). Audit ${audit}.`,
          "ok",
        );
      } else {
        noteProposal(`Execution finished with status ${result.status}. Audit ${audit}.`, "danger");
      }
      const refreshed = await refreshAfterProposalAction(
        proposal.proposal_id,
        true,
      );
      if (!refreshed) {
        state.proposalNotice =
          `${state.proposalNotice} Refresh to see the latest state.`;
      }
    } catch (err) {
      noteProposal(proposalErrorText(err), "danger");
    } finally {
      state.proposalBusy = false;
    }
  }

  async function selectConversation(id: string): Promise<void> {
    if (state.busy || state.streaming) return;
    // Invalidates any New chat start still in flight: an older start must not
    // overwrite the thread the user just selected.
    state.conversationToken += 1;
    state.historyOpen = false;
    state.proposalsOpen = false;
    state.conversationId = id;
    persist();
    state.messages.splice(0, state.messages.length);
    try {
      const message = asRecord(
        await frappeCall("get_conversation", { conversation_id: id }),
      );
      if (state.conversationId !== id) return;
      const turns = Array.isArray(message.turns)
        ? (message.turns as Turn[])
        : [];
      renderTurns(turns);
      const top = restoreScroll(id);
      if (top !== null) requestScrollTo(top);
      else requestScrollBottom();
    } catch {
      appendError("Could not load that conversation.", {
        kind: "server",
        status: 0,
      });
    }
  }

  async function deleteConversation(id: string): Promise<void> {
    // Refuse while a turn is in flight: resetting the active thread mid-stream
    // lets the pending response rewrite conversationId and resurrect it.
    if (state.busy || state.streaming) return;
    if (
      typeof window.confirm === "function" &&
      !window.confirm("Delete this conversation? This cannot be undone.")
    ) {
      return;
    }
    try {
      await frappeCall("reset_conversation", { conversation_id: id });
      state.history = state.history.filter((entry) => entry.id !== id);
      if (state.conversationId === id) {
        state.messages.splice(0, state.messages.length);
        requestScrollBottom();
        ensureNewConversation();
      }
    } catch {
      state.historyError = true;
    }
  }

  async function loadModelSettings(message?: string): Promise<void> {
    const requestId = ++modelRequestSeq;
    state.settingsLoading = true;
    state.settingsError = null;
    try {
      const result = asRecord(await frappeCall("get_model_configuration", {}));
      if (requestId !== modelRequestSeq) return;
      state.modelInfo = result as ModelInfo;
      state.connections = Array.isArray(result.connections)
        ? (result.connections as ProviderConnection[])
        : [];
      const allow = result.allow_user_configs === true;
      const active = asRecord(result.active);
      state.active =
        allow &&
        typeof active.connection === "string" &&
        typeof active.model === "string"
          ? { connection: active.connection, model: active.model }
          : null;
      state.modelLoaded = true;
      state.settingsLoading = false;
      if (message !== undefined) state.settingsMessage = message;
    } catch {
      if (requestId !== modelRequestSeq) return;
      state.settingsLoading = false;
      state.settingsError = "Model settings are unavailable right now.";
    }
  }

  async function openModelSettings(): Promise<void> {
    state.historyOpen = false;
    state.proposalsOpen = false;
    state.settingsOpen = true;
    state.settingsMessage = null;
    state.settingsError = null;
    await loadModelSettings();
  }

  function closeModelSettings(): void {
    state.settingsOpen = false;
  }

  async function saveProviderConnection(
    payload: Record<string, unknown>,
  ): Promise<void> {
    await frappeCall("save_provider_connection", payload);
    await loadModelSettings("Provider connection saved.");
  }

  async function testAndSync(id: string): Promise<string | null> {
    try {
      const result = asRecord(
        await frappeCall("sync_provider_models", { config_id: id }),
      );
      let text = statusFor(
        typeof result.code === "string" ? result.code : null,
      ).text;
      if (result.ok && Array.isArray(result.models)) {
        text += ` — ${result.models.length} model${
          result.models.length === 1 ? "" : "s"
        } synced.`;
      }
      await loadModelSettings(text);
      return text;
    } catch (err) {
      state.settingsMessage =
        String((err as Error | null)?.message || "") ||
        "Could not test the connection.";
      return null;
    }
  }

  async function activateModel(
    connection: string | null,
    model: string | null,
  ): Promise<void> {
    try {
      await frappeCall("set_active_model", {
        config_id: connection,
        model_id: model,
      });
      state.active =
        connection && model ? { connection, model } : null;
      if (connection && model) {
        state.settingsMessage = `Active model set to ${activeLabel.value}.`;
      } else {
        state.settingsMessage = "Using the server default model.";
      }
    } catch (err) {
      state.settingsMessage =
        String((err as Error | null)?.message || "") ||
        "Could not switch the active model.";
    }
  }

  async function saveProviderModel(
    connection: string,
    modelId: string,
    label: string,
    enabled: boolean,
  ): Promise<void> {
    try {
      await frappeCall("save_provider_model", {
        config_id: connection,
        model_id: modelId,
        label: label || null,
        enabled: enabled ? 1 : 0,
      });
      await loadModelSettings();
    } catch (err) {
      state.settingsMessage =
        String((err as Error | null)?.message || "") ||
        "Could not update the model.";
    }
  }

  async function deleteProviderModel(
    connection: string,
    modelId: string,
  ): Promise<void> {
    if (
      typeof window.confirm === "function" &&
      !window.confirm("Remove this model from the connection?")
    ) {
      return;
    }
    try {
      await frappeCall("delete_provider_model", {
        config_id: connection,
        model_id: modelId,
      });
      await loadModelSettings("Model removed.");
    } catch (err) {
      state.settingsMessage =
        String((err as Error | null)?.message || "") ||
        "Could not remove the model.";
    }
  }

  async function deleteProviderConnection(id: string): Promise<void> {
    if (
      typeof window.confirm === "function" &&
      !window.confirm(
        "Delete this connection? The saved key and model list will be removed.",
      )
    ) {
      return;
    }
    try {
      await frappeCall("delete_provider_connection", { config_id: id });
      if (state.active?.connection === id) state.active = null;
      await loadModelSettings("Provider connection deleted.");
    } catch (err) {
      state.settingsMessage =
        String((err as Error | null)?.message || "") ||
        "Could not delete the connection.";
    }
  }

  async function init(): Promise<void> {
    loadState();
    applyBootCapability();
    if (!preview) {
      try {
        await restoreDeskConversation();
      } catch {
        /* the empty state remains usable */
      }
      void loadModelSettings();
      startRealtime();
    }
  }

  function dispose(): void {
    disposed = true;
    cancelFlush();
    scope.stop();
    disposeRealtime?.();
    disposeRealtime = null;
  }

  return {
    state,
    input,
    isPreview: preview,
    isEmpty,
    filteredHistory,
    groupedModels,
    activeModelValue,
    activeLabel,
    activeConsentLabel,
    init,
    dispose,
    persist,
    seedFrappeTokens,
    toggleTheme,
    setMode,
    togglePinned,
    setPinned,
    setWidth,
    toggleExpanded,
    setHeight,
    persistWidth,
    persistHeight,
    requestScrollBottom,
    requestScrollTo,
    rememberCurrentScroll,
    note: systemNote,
    freshChat: startNewChat,
    submit,
    stopStreaming,
    retryAnswer,
    regenerate,
    openHistory,
    closeHistory,
    openProposals,
    closeProposals,
    refreshProposals,
    selectProposal,
    decideSelectedProposal,
    executeSelectedProposal,
    selectConversation,
    deleteConversation,
    openModelSettings,
    closeModelSettings,
    loadModelSettings,
    saveProviderConnection,
    testAndSync,
    activateModel,
    saveProviderModel,
    deleteProviderModel,
    deleteProviderConnection,
    providerSpec,
    providerName,
    statusFor,
    errorText,
    streamEvent,
  };
}

let storeSingleton: ChatStore | null = null;

export function useChatStore(): ChatStore {
  if (!storeSingleton) storeSingleton = createChatStore();
  return storeSingleton;
}

export function resetChatStoreForTests(): void {
  storeSingleton?.dispose();
  storeSingleton = null;
  nextMessageId = 1;
}
