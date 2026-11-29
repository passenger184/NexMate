import { ref, type App } from "vue";

export const DEFAULT_UI_ERROR =
  "NexMate hit a display error. Reopen the drawer to continue.";

/** One bounded error surface shared by captured errors and app-level errors. */
export const uiError = ref<string | null>(null);

export function reportUiError(error?: unknown): void {
  if (error !== undefined) {
    console.error("NexMate UI error", error);
  }
  uiError.value = DEFAULT_UI_ERROR;
}

export function setUiError(message: string): void {
  uiError.value = message;
}

export function clearUiError(): void {
  uiError.value = null;
}

/** Installed by the bootstrap so app.config.errorHandler uses the same UI. */
export function installAppErrorHandler(app: App): void {
  app.config.errorHandler = (error) => reportUiError(error);
}
