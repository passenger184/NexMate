import { STREAM_EVENT, frappeClient } from "./gateway";

export type StreamHandler = (data: unknown) => void;

/**
 * Subscribe only to the Frappe realtime channel. Desk never accepts an
 * alternate transport or a browser-supplied room.
 */
export function subscribeChatDeltas(handler: StreamHandler): () => void {
  const realtime = frappeClient()?.realtime;
  if (!realtime || typeof realtime.on !== "function") return () => undefined;
  realtime.on(STREAM_EVENT, handler);
  return () => {
    try {
      realtime.off?.(STREAM_EVENT, handler);
    } catch {
      /* already gone */
    }
  };
}
