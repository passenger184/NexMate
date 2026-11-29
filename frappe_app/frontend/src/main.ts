import { createApp } from "vue";
import App from "./App.vue";
import { installAppErrorHandler } from "./lib/uiErrors";
import "./styles/copilot.css";

function boot(): void {
  // A second script load (or a Frappe route re-injection) must never create
  // two drawers or two realtime subscriptions for the same page. Check the
  // mount target as well as the mounted root: a host left behind by a failed
  // mount must be reused, not duplicated.
  if (document.getElementById("cp-root")) return;
  let host = document.getElementById("cp-root-host");
  if (host) {
    host.replaceChildren();
  } else {
    host = document.createElement("div");
    host.id = "cp-root-host";
    document.body.appendChild(host);
  }
  const app = createApp(App);
  // Bounded UI owns the user-facing message; never paint a stack trace.
  installAppErrorHandler(app);
  app.mount(host);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot, { once: true });
} else {
  boot();
}
