export type Mode = "developer" | "employee";
export type Theme = "light" | "dark";

export interface SourceRef {
  title?: string;
  section?: string;
  url_or_path?: string;
  line_start?: number;
  line_end?: number;
  source_type?: string;
}

export interface VersionInfo {
  status?: string;
  frappe?: string;
  erpnext?: string;
}

export interface MessageMeta {
  sources?: SourceRef[];
  confidence?: string;
  route?: string;
  route_how?: string;
  versions?: VersionInfo;
  expiresMinutes?: number;
}

export type Role = "user" | "assistant";

export interface Turn {
  role: Role;
  content: string;
}

export interface AskResponse {
  answer: string;
  conversation_id?: string;
  mode?: Mode;
  confidence?: string;
  route?: string;
  route_how?: string;
  sources?: SourceRef[];
  version_info?: VersionInfo;
}

export interface EditProposal {
  proposal_id: string;
  path: string;
  diff: string;
  expires_minutes: number;
}

export interface WriteProposal {
  proposal_id: string;
  action: string;
  doctype: string;
  name?: string;
  preview?: { body?: unknown };
  reason?: string;
  expires_minutes: number;
  env_label?: string;
}

export type MessageCard =
  | { kind: "edit"; proposal: EditProposal }
  | { kind: "write"; proposal: WriteProposal };

export type MessageStatus =
  | "typing"
  | "streaming"
  | "done"
  | "interrupted"
  | "stopped"
  | "error";

export type ChatPhase =
  | "idle"
  | "starting"
  | "sending"
  | "streaming"
  | "interrupted"
  | "stopped"
  | "error";

export interface MessageActions {
  question?: string | null;
}

export interface ChatMessage {
  id: number;
  role: "user" | "assistant" | "note" | "error";
  content: string;
  status: MessageStatus;
  /** Deltas before a final response/replace stay unformatted display text. */
  streamingPlain?: boolean;
  meta?: MessageMeta;
  card?: MessageCard;
  actions?: MessageActions;
  error?: { kind: "server" | "network"; status?: number; detail: string };
  interruptedCode?: string | null;
}

export interface HistoryEntry {
  id: string;
  created: string;
  snippet: string;
}

export interface ProviderModel {
  model_id: string;
  label?: string;
  enabled?: boolean;
  source?: string;
}

export interface ProviderConnection {
  id: string;
  label?: string;
  provider?: string;
  has_key?: boolean;
  cloud_consent?: boolean;
  active_model?: string;
  last_test_status?: string;
  models?: ProviderModel[];
}

export interface ProviderSpec {
  key?: string;
  label?: string;
  local?: boolean;
  consent_required?: boolean;
  key_required?: boolean;
  base_required?: boolean;
  base_configured?: boolean;
  endpoint?: string;
}

export interface ModelInfo {
  allow_user_configs?: boolean;
  providers?: Record<string, ProviderSpec>;
  connections?: ProviderConnection[];
  active?: { connection?: string; model?: string } | null;
}

export interface ActiveModel {
  connection: string;
  model: string;
}

export interface GatewaySettings {
  api_base?: string;
  capability?: string;
}

export interface FrappeRealtime {
  on(event: string, handler: (data: unknown) => void): void;
  off?(event: string, handler: (data: unknown) => void): void;
}

export interface FrappeClient {
  csrf_token?: string;
  boot?: { copilot_settings?: GatewaySettings };
  realtime?: FrappeRealtime;
}
