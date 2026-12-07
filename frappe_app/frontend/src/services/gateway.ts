import type { AskResponse, FrappeClient, Mode } from "../lib/types";

export const PREVIEW_PATH = "/ui/preview.html";
export const DESK_UNAVAILABLE =
  "This action is unavailable in Desk. Chat is available.";
export const STREAM_EVENT = "nexmate_chat_delta";

const UNAVAILABLE = "NexMate assistant is unavailable. Please try again later.";

export function isPreviewPage(): boolean {
  return !!(
    typeof window !== "undefined" &&
    window.location &&
    window.location.pathname === "/ui/preview.html"
  );
}

export function frappeClient(): FrappeClient | undefined {
  return (window as Window & { frappe?: FrappeClient }).frappe;
}

export function apiBase(): string {
  const configured = (window as Window & { COPILOT_API_BASE?: string })
    .COPILOT_API_BASE;
  if (configured) return String(configured);
  try {
    const client = frappeClient();
    const bootBase = client?.boot?.copilot_settings?.api_base;
    if (bootBase) return String(bootBase);
  } catch {
    /* not in desk */
  }
  return "http://127.0.0.1:8000";
}

export interface HumanizedError extends Error {
  isServerError: true;
  status: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

export function humanizeError(status: number, body: unknown): string {
  const detail = isRecord(body) ? body.detail : undefined;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((entry) => {
        if (!isRecord(entry)) return JSON.stringify(entry);
        const loc = Array.isArray(entry.loc)
          ? entry.loc.slice(1).map(String).join(".")
          : "";
        const msg =
          typeof entry.msg === "string" ? entry.msg : JSON.stringify(entry);
        return (loc ? `${loc}: ` : "") + msg;
      })
      .join("; ");
  }
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  const frappeMessage = isRecord(body) ? frappeServerMessage(body) : null;
  if (frappeMessage) return frappeMessage;
  if (isRecord(body) && typeof body.message === "string") return body.message;
  return `HTTP ${status}`;
}

/**
 * Frappe reports `frappe.throw` text in `_server_messages` as a JSON string of
 * JSON entries whose `message` may contain markup. The UI only ever renders
 * this as text, so strip tags and bound the length before returning it.
 */
function frappeServerMessage(body: Record<string, unknown>): string | null {
  const raw = body._server_messages;
  let entries: unknown = raw;
  if (typeof raw === "string") {
    try {
      entries = JSON.parse(raw);
    } catch {
      return null;
    }
  }
  if (!Array.isArray(entries)) return null;
  for (const entry of entries) {
    let payload: unknown = entry;
    if (typeof entry === "string") {
      try {
        payload = JSON.parse(entry);
      } catch {
        payload = entry;
      }
    }
    const message = isRecord(payload) ? payload.message : payload;
    if (typeof message !== "string") continue;
    const text = message
      .replace(/<[^>]*>/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 300);
    if (text) return text;
  }
  return null;
}

export function serverError(status: number, body: unknown): HumanizedError {
  const err = new Error(humanizeError(status, body)) as HumanizedError;
  err.isServerError = true;
  err.status = status;
  return err;
}

export function errorKind(err: unknown): "server" | "network" {
  return err && (err as { isServerError?: boolean }).isServerError
    ? "server"
    : "network";
}

export function errorStatus(err: unknown): number | undefined {
  const status = (err as { status?: unknown } | null)?.status;
  return typeof status === "number" ? status : undefined;
}

function parseJson(response: Response): Promise<unknown> {
  return response.json().catch(() => null);
}

/**
 * Standalone-preview transport. The Desk bundle never reaches inference:
 * this function refuses before any fetch whenever it is mounted in Desk.
 */
export function post(path: string, body: unknown): Promise<unknown> {
  if (!isPreviewPage()) {
    return Promise.reject(serverError(403, { detail: DESK_UNAVAILABLE }));
  }
  return fetch(apiBase() + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then((response) =>
    parseJson(response).then((json) => {
      if (!response.ok) throw serverError(response.status, json);
      return json;
    }),
  );
}

export function frappeCall(
  method: string,
  body: Record<string, unknown> = {},
): Promise<unknown> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  const token = frappeClient()?.csrf_token;
  if (token) headers["X-Frappe-CSRF-Token"] = token;
  return fetch(`/api/method/erpnext_ai_copilot.api.${method}`, {
    method: "POST",
    credentials: "same-origin",
    redirect: "error",
    headers,
    body: JSON.stringify(body),
  }).then((response) =>
    parseJson(response).then((json) => {
      if (
        !response.ok ||
        !isRecord(json) ||
        json.message === undefined ||
        json.message === null
      ) {
        throw serverError(response.status, json);
      }
      return json.message;
    }),
  );
}

export interface ChatRequestOptions {
  mode: Mode;
  getConversationId: () => string | null;
  pendingStart: Promise<void> | null;
  abortController: AbortController | null;
  /** False when a newer chat action superseded the turn waiting on a start. */
  isCurrent?: () => boolean;
}

export function chatRequest(
  question: string,
  options: ChatRequestOptions,
): Promise<AskResponse> {
  if (isPreviewPage()) {
    return post("/orchestrate", {
      question,
      mode: options.mode,
    }) as Promise<AskResponse>;
  }

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  const token = frappeClient()?.csrf_token;
  if (token) headers["X-Frappe-CSRF-Token"] = token;

  const dispatch = (): Promise<AskResponse> => {
    const request: RequestInit = {
      method: "POST",
      credentials: "same-origin",
      redirect: "error",
      headers,
      body: JSON.stringify({
        question,
        conversation_id: options.getConversationId(),
      }),
    };
    if (options.abortController) request.signal = options.abortController.signal;
    return fetch("/api/method/erpnext_ai_copilot.api.ask", request).then(
      (response) =>
        parseJson(response).then((json) => {
          const message =
            isRecord(json) && isRecord(json.message) ? json.message : null;
          if (
            !response.ok ||
            !message ||
            typeof message.answer !== "string"
          ) {
            throw serverError(response.status, { detail: UNAVAILABLE });
          }
          return message as unknown as AskResponse;
        }),
    );
  };

  const sanitize = (err: unknown): never => {
    if (errorKind(err) === "server") throw err;
    throw new Error(UNAVAILABLE);
  };

  if (options.pendingStart) {
    // The question was typed against the conversation that was current when
    // the turn started. If a newer New chat / selection superseded it while
    // the start was pending, dispatch would send the old question into the
    // new thread, so refuse instead.
    const proceed = (): Promise<AskResponse> => {
      if (options.isCurrent && !options.isCurrent()) {
        return Promise.reject(new Error("turn superseded"));
      }
      return dispatch();
    };
    return options.pendingStart.then(proceed, proceed).catch(sanitize);
  }
  return dispatch().catch(sanitize);
}
