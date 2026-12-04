import { describe, expect, it } from "vitest";
import {
  apiUrl,
  createFixture,
  deskRouter,
  jsonResp,
  routeBody,
  type FetchImpl,
} from "./harness";

const SYNTHETIC_KEY = "synthetic-provider-key";

const providers = {
  ollama: {
    key: "ollama",
    label: "Ollama (local)",
    local: true,
    consent_required: false,
    key_required: false,
    base_required: false,
    base_configured: true,
    endpoint: "Inference default",
  },
  anthropic: {
    key: "anthropic",
    label: "Anthropic",
    local: false,
    consent_required: true,
    key_required: true,
    base_required: false,
    base_configured: true,
    endpoint: "https://api.anthropic.com",
  },
  openai: {
    key: "openai",
    label: "OpenAI",
    local: false,
    consent_required: true,
    key_required: true,
    base_required: false,
    base_configured: true,
    endpoint: "https://api.openai.com/v1",
  },
  litellm_proxy: {
    key: "litellm_proxy",
    label: "LiteLLM Proxy",
    local: false,
    consent_required: true,
    key_required: true,
    base_required: true,
    base_configured: true,
    endpoint: "http://localhost:4000",
  },
};

const modelConfiguration = () => ({
  allow_user_configs: true,
  providers,
  connections: [
    {
      id: "NMC-00001",
      label: "Local DeepSeek",
      provider: "litellm_proxy",
      has_key: true,
      cloud_consent: true,
      consent: {
        master: true,
        prompt: true,
        history: false,
        company_content: true,
        live_result: false,
      },
      data_classes: ["prompt", "company_content"],
      active_model: "deepseek-chat",
      last_test_status: "connected",
      last_test_at: "2026-11-28T00:00:00",
      last_sync_at: "2026-11-28T00:00:00",
      models: [
        {
          model_id: "deepseek-chat",
          label: "",
          enabled: true,
          source: "synced",
        },
        {
          model_id: "deepseek-reasoner",
          label: "",
          enabled: false,
          source: "manual",
        },
      ],
    },
  ],
  active: {
    connection: "NMC-00001",
    label: "Local DeepSeek",
    provider: "litellm_proxy",
    model: "deepseek-chat",
  },
});

function providerRouter(overrides: Record<string, FetchImpl> = {}): FetchImpl {
  return deskRouter(
    {
      get_model_configuration: () =>
        jsonResp({ message: modelConfiguration() }),
      save_provider_connection: (_url, init) => {
        const body = routeBody(init);
        return jsonResp({
          message: {
            connection: {
              id: "NMC-00002",
              label: body.label || "Saved",
              provider: body.provider,
              has_key: !!body.api_key,
              cloud_consent: !!body.cloud_consent,
              active_model: "",
              models: [],
              last_test_status: "",
            },
          },
        });
      },
      set_active_model: (_url, init) =>
        jsonResp({ message: { active: routeBody(init).config_id ? {} : null } }),
      sync_provider_models: () =>
        jsonResp({
          message: {
            ok: true,
            code: "connected",
            detail: "",
            models: ["deepseek-chat", "deepseek-reasoner"],
          },
        }),
      test_provider_connection: () =>
        jsonResp({
          message: { ok: true, code: "connected", detail: "", models: [] },
        }),
      save_provider_model: (_url, init) => {
        const body = routeBody(init);
        return jsonResp({
          message: {
            model: {
              model_id: body.model_id,
              label: body.label || "",
              enabled: !!body.enabled,
              source: "manual",
            },
          },
        });
      },
      delete_provider_model: () => jsonResp({ message: { deleted: true } }),
      delete_provider_connection: () => jsonResp({ message: { deleted: true } }),
      ...overrides,
    },
  );
}

async function desk(router: FetchImpl = providerRouter()) {
  const fx = await createFixture(false, router);
  await fx.settle(30);
  return fx;
}

async function openSettings(
  fx: Awaited<ReturnType<typeof desk>>,
): Promise<void> {
  fx.q<HTMLButtonElement>("#cp-settings-btn").click();
  await fx.settle(30);
}

async function openAnthropicForm(
  fx: Awaited<ReturnType<typeof desk>>,
): Promise<void> {
  await openSettings(fx);
  const cards = fx.qa(".cp-provider-card");
  const anthropic = cards.find((card) =>
    (card.textContent || "").includes("Anthropic"),
  );
  expect(anthropic).toBeDefined();
  anthropic!.click();
  await fx.settle(30);
}

function typeInto(element: Element, value: string): void {
  (element as HTMLInputElement).value = value;
  element.dispatchEvent(new Event("input", { bubbles: true }));
}

describe("provider settings (BYOK)", () => {
  it("Desk settings icon opens the provider settings panel", async () => {
    const fx = await desk();
    await openSettings(fx);
    expect(fx.q("#cp-settings").classList.contains("cp-show")).toBe(true);
    fx.unmount();
  });

  it("Desk settings lists provider connections and no key", async () => {
    const fx = await desk();
    await openSettings(fx);
    const html = fx.q("#cp-settings").innerHTML;
    expect(html).toContain("Local DeepSeek");
    expect(html).toContain("Key saved");
    expect(html).not.toContain(SYNTHETIC_KEY);
    fx.unmount();
  });

  it("Desk model selector groups enabled models by connection", async () => {
    const fx = await desk();
    const select = fx.q<HTMLSelectElement>("#cp-model-select");
    expect(select).not.toBeNull();
    expect(select.value).toBe("NMC-00001::deepseek-chat");
    expect(select.innerHTML).toContain("optgroup");
    expect(select.innerHTML).toContain("Configure providers");
    fx.unmount();
  });

  it("Desk disabled model is absent from the composer selector", async () => {
    const fx = await desk();
    expect(fx.q("#cp-model-select").innerHTML).not.toContain(
      "deepseek-reasoner",
    );
    fx.unmount();
  });

  it("Desk provider picker offers the full preset matrix", async () => {
    const fx = await desk();
    await openSettings(fx);
    const cards = fx.qa(".cp-provider-card");
    expect(cards).toHaveLength(4);
    expect(
      cards.some((card) => (card.textContent || "").includes("Anthropic")),
    ).toBe(true);
    fx.unmount();
  });

  it("Desk provider card opens a fixed-provider connection form", async () => {
    const fx = await desk();
    await openAnthropicForm(fx);
    const form = fx.q(".cp-settings-form");
    expect(form).not.toBeNull();
    expect(form.innerHTML).toContain("Add Anthropic");
    expect(form.innerHTML).not.toContain("<select");
    fx.unmount();
  });

  it("Desk settings key field is write-only and empty", async () => {
    const fx = await desk();
    await openAnthropicForm(fx);
    const inputs = fx.qa<HTMLInputElement>(
      ".cp-settings-form .cp-settings-input",
    );
    const key = inputs[1];
    expect(key).toBeDefined();
    expect(key.type).toBe("password");
    expect(key.value).toBe("");
    fx.unmount();
  });

  it("Desk save sends the key only to the Frappe save method", async () => {
    const fx = await desk();
    await openAnthropicForm(fx);
    const form = fx.q(".cp-settings-form");
    const inputs = form.querySelectorAll<HTMLInputElement>(".cp-settings-input");
    typeInto(inputs[0], "Claude");
    typeInto(inputs[1], SYNTHETIC_KEY);
    const consent = form.querySelector<HTMLInputElement>(
      ".cp-settings-consent input",
    );
    expect(consent).not.toBeNull();
    consent!.checked = true;
    consent!.dispatchEvent(new Event("change", { bubbles: true }));
    const before = fx.calls.length;
    fx.q<HTMLButtonElement>(".cp-settings-save").click();
    await fx.settle(30);
    const save = fx.calls
      .slice(before)
      .find(([url]) => url === apiUrl("save_provider_connection"));
    expect(save).toBeDefined();
    const body = routeBody(save![1]);
    expect(body.api_key).toBe(SYNTHETIC_KEY);
    expect(body.provider).toBe("anthropic");
    expect(body.cloud_consent).toBe(true);
    fx.unmount();
  });

  it("Desk key is not sent by listing or chat later", async () => {
    const fx = await desk();
    await openAnthropicForm(fx);
    const form = fx.q(".cp-settings-form");
    const inputs = form.querySelectorAll<HTMLInputElement>(".cp-settings-input");
    typeInto(inputs[0], "Claude");
    typeInto(inputs[1], SYNTHETIC_KEY);
    const consent = form.querySelector<HTMLInputElement>(
      ".cp-settings-consent input",
    );
    consent!.checked = true;
    consent!.dispatchEvent(new Event("change", { bubbles: true }));
    fx.q<HTMLButtonElement>(".cp-settings-save").click();
    await fx.settle(30);
    expect(
      fx.calls
        .filter(([url]) => url !== apiUrl("save_provider_connection"))
        .every(
          ([, init]) =>
            !init.body || !String(init.body).includes(SYNTHETIC_KEY),
        ),
    ).toBe(true);
    expect(fx.q("#cp-settings").innerHTML).not.toContain(SYNTHETIC_KEY);
    fx.unmount();
  });

  it("Desk connection offers Test & Sync Models", async () => {
    const fx = await desk();
    await openSettings(fx);
    const item = fx.qa(".cp-settings-item")[1];
    expect(item).toBeDefined();
    const actions = Array.from(
      item.querySelectorAll<HTMLButtonElement>(".cp-settings-action"),
    );
    expect(
      actions.some((action) => action.textContent === "Test & Sync Models"),
    ).toBe(true);
    fx.unmount();
  });

  it("Desk Test & Sync reports Connected and model count", async () => {
    const fx = await desk();
    await openSettings(fx);
    const item = fx.qa(".cp-settings-item")[1];
    const button = Array.from(
      item.querySelectorAll<HTMLButtonElement>(".cp-settings-action"),
    ).find((action) => action.textContent === "Test & Sync Models");
    expect(button).toBeDefined();
    button!.click();
    await fx.settle(30);
    const message = fx.q("#cp-settings-message").textContent || "";
    expect(message).toContain("Connected");
    expect(message).toContain("2 models");
    expect(fx.q("#cp-settings").innerHTML).not.toContain(SYNTHETIC_KEY);
    fx.unmount();
  });

  it("Desk model selector calls the owner-checked activate method", async () => {
    const fx = await desk();
    await openSettings(fx);
    const before = fx.calls.length;
    const select = fx.q<HTMLSelectElement>("#cp-model-select");
    select.value = "";
    select.dispatchEvent(new Event("change", { bubbles: true }));
    await fx.settle(30);
    const call = fx.calls
      .slice(before)
      .find(([url]) => url === apiUrl("set_active_model"));
    expect(call).toBeDefined();
    const body = routeBody(call![1]);
    expect(body.config_id).toBeNull();
    expect(body.model_id).toBeNull();
    fx.unmount();
  });

it("Desk cloud consent defaults to off and disables every class", async () => {
    const fx = await desk();
    await openAnthropicForm(fx);
    const form = fx.q(".cp-settings-form");
    const master = form.querySelector<HTMLInputElement>(
      ".cp-consent-section > .cp-settings-consent input",
    );
    expect(master).not.toBeNull();
    expect(master!.checked).toBe(false);
    const classes = Array.from(
      form.querySelectorAll<HTMLInputElement>(".cp-consent-grid input"),
    );
    expect(classes).toHaveLength(4);
    expect(classes.every((input) => !input.checked)).toBe(true);
    expect(classes.every((input) => input.disabled)).toBe(true);
    expect(form.textContent).toContain("Cloud data consent");
    expect(form.textContent).toContain("Anthropic");
    expect(form.textContent).toContain("Secrets are never sent");
    fx.unmount();
  });

  it("Desk saves a cloud connection with consent off", async () => {
    const fx = await desk();
    await openAnthropicForm(fx);
    const form = fx.q(".cp-settings-form");
    const inputs = form.querySelectorAll<HTMLInputElement>(".cp-settings-input");
    typeInto(inputs[0], "Claude");
    typeInto(inputs[1], SYNTHETIC_KEY);
    const before = fx.calls.length;
    fx.q<HTMLButtonElement>(".cp-settings-save").click();
    await fx.settle(30);
    const save = fx.calls
      .slice(before)
      .find(([url]) => url === apiUrl("save_provider_connection"));
    expect(save).toBeDefined();
    const body = routeBody(save![1]);
    expect(body.cloud_consent).toBe(false);
    expect(body.consent_prompt).toBe(false);
    expect(body.consent_history).toBe(false);
    expect(body.consent_company_content).toBe(false);
    expect(body.consent_live_result).toBe(false);
    fx.unmount();
  });

  it("Desk cloud consent sends the selected classes only", async () => {
    const fx = await desk();
    await openAnthropicForm(fx);
    const form = fx.q(".cp-settings-form");
    const inputs = form.querySelectorAll<HTMLInputElement>(".cp-settings-input");
    typeInto(inputs[0], "Claude");
    typeInto(inputs[1], SYNTHETIC_KEY);
    const master = form.querySelector<HTMLInputElement>(
      ".cp-consent-section > .cp-settings-consent input",
    );
    master!.checked = true;
    master!.dispatchEvent(new Event("change", { bubbles: true }));
    await fx.settle();
    const classes = Array.from(
      form.querySelectorAll<HTMLInputElement>(".cp-consent-grid input"),
    );
    expect(classes.every((input) => !input.disabled)).toBe(true);
    classes[0].checked = true;
    classes[0].dispatchEvent(new Event("change", { bubbles: true }));
    classes[2].checked = true;
    classes[2].dispatchEvent(new Event("change", { bubbles: true }));
    const before = fx.calls.length;
    fx.q<HTMLButtonElement>(".cp-settings-save").click();
    await fx.settle(30);
    const save = fx.calls
      .slice(before)
      .find(([url]) => url === apiUrl("save_provider_connection"));
    expect(save).toBeDefined();
    const body = routeBody(save![1]);
    expect(body.cloud_consent).toBe(true);
    expect(body.consent_prompt).toBe(true);
    expect(body.consent_history).toBe(false);
    expect(body.consent_company_content).toBe(true);
    expect(body.consent_live_result).toBe(false);
    fx.unmount();
  });

  it("Desk edit form restores the saved class selection", async () => {
    const fx = await desk();
    await openSettings(fx);
    const item = fx.qa(".cp-settings-item")[1];
    const edit = Array.from(
      item.querySelectorAll<HTMLButtonElement>(".cp-settings-action"),
    ).find((action) => (action.textContent || "").trim() === "Edit");
    expect(edit).toBeDefined();
    edit!.click();
    await fx.settle(30);
    const form = fx.q(".cp-settings-form");
    const master = form.querySelector<HTMLInputElement>(
      ".cp-consent-section > .cp-settings-consent input",
    );
    expect(master!.checked).toBe(true);
    const classes = Array.from(
      form.querySelectorAll<HTMLInputElement>(".cp-consent-grid input"),
    );
    expect(classes.map((input) => input.checked)).toEqual([
      true,
      false,
      true,
      false,
    ]);
    fx.unmount();
  });

  it("Desk shows the active cloud data state in chat", async () => {
    const fx = await desk();
    const label = fx.q(".cp-cloudstate");
    expect(label).not.toBeNull();
    expect(label.textContent).toContain("Cloud: prompts + company docs/code");
    fx.unmount();
  });

  it("Desk connection badge shows the per-class cloud state", async () => {
    const fx = await desk();
    await openSettings(fx);
    const item = fx.qa(".cp-settings-item")[1];
    expect(item.textContent).toContain("Cloud: prompts + company docs/code");
    fx.unmount();
  });

  it("Desk settings close returns to chat", async () => {
    const fx = await desk();
    await openSettings(fx);
    fx.q<HTMLButtonElement>("#cp-settings-close").click();
    await fx.settle();
    expect(fx.q("#cp-settings").classList.contains("cp-show")).toBe(false);
    fx.unmount();
  });
});
