<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import type {
  ProviderConnection,
  ProviderModel,
  ProviderSpec,
} from "../lib/types";
import { useChatStore } from "../services/chatStore";

const store = useChatStore();
const editing = ref<ProviderConnection | null>(null);
const newProvider = ref<string | null>(null);
const testingId = ref<string | null>(null);
const saving = ref(false);
const modelFilter = reactive<Record<string, string>>({});
const addModelText = reactive<Record<string, string>>({});
const form = reactive({
  label: "",
  key: "",
  clearKey: false,
  consent: false,
});

const allow = computed(() => store.state.modelInfo?.allow_user_configs === true);
const providerCards = computed(() =>
  Object.entries(store.state.modelInfo?.providers || {}).map(
    ([key, spec]) => ({ key, spec: spec as ProviderSpec }),
  ),
);
const endpoints = computed(() =>
  [
    ["ollama", "Ollama"],
    ["lm_studio", "LM Studio"],
    ["litellm_proxy", "LiteLLM proxy"],
    ["custom_openai", "Custom OpenAI-compatible"],
  ]
    .map(([key, label]) => ({ key, label, spec: store.providerSpec(key) }))
    .filter(
      ({ key, spec }) =>
        spec && (spec.base_required || key === "ollama"),
    ),
);
const selectedProvider = computed(
  () => editing.value?.provider || newProvider.value,
);
const selectedSpec = computed(() =>
  store.providerSpec(selectedProvider.value || undefined),
);

watch(
  () => store.state.settingsOpen,
  (open) => {
    if (!open) return;
    editing.value = null;
    newProvider.value = null;
    saving.value = false;
  },
);

function providerNote(spec: ProviderSpec): string {
  if (spec.base_required) {
    return spec.base_configured
      ? "Administrator endpoint configured"
      : "Endpoint not configured";
  }
  return spec.local ? "Local" : spec.endpoint || "Cloud";
}

function beginAdd(key: string): void {
  const provider = store.providerSpec(key);
  if (provider.base_required && !provider.base_configured) return;
  editing.value = null;
  newProvider.value = key;
  form.label = provider.label || "";
  form.key = "";
  form.clearKey = false;
  form.consent = false;
}

function beginEdit(connection: ProviderConnection): void {
  editing.value = connection;
  newProvider.value = null;
  form.label = connection.label || "";
  form.key = "";
  form.clearKey = false;
  form.consent = !!connection.cloud_consent;
}

function cancelForm(): void {
  editing.value = null;
  newProvider.value = null;
  form.key = "";
  form.clearKey = false;
  form.consent = false;
}

async function saveConnection(): Promise<void> {
  const provider = selectedProvider.value;
  if (!provider || saving.value) return;
  const spec = selectedSpec.value;
  if (spec.key_required && !form.key && !editing.value?.has_key) {
    store.state.settingsMessage =
      "An API key is required for this provider.";
    return;
  }
  if (spec.consent_required && !form.consent) {
    store.state.settingsMessage =
      "Cloud consent is required for this provider.";
    return;
  }
  saving.value = true;
  try {
    await store.saveProviderConnection({
      config_id: editing.value?.id || null,
      label: form.label,
      provider,
      api_key: form.key || null,
      cloud_consent: !!form.consent,
      clear_key: !!form.clearKey,
    });
    cancelForm();
  } catch (err) {
    store.state.settingsMessage =
      String((err as Error | null)?.message || "") ||
      "Could not save the connection.";
  } finally {
    saving.value = false;
  }
}

async function runTest(id: string): Promise<void> {
  if (testingId.value) return;
  testingId.value = id;
  try {
    await store.testAndSync(id);
  } finally {
    testingId.value = null;
  }
}

function isActive(connection: ProviderConnection, model: ProviderModel): boolean {
  return (
    store.state.active?.connection === connection.id &&
    store.state.active?.model === model.model_id
  );
}

function filteredModels(connection: ProviderConnection): ProviderModel[] {
  const needle = (modelFilter[connection.id] || "").trim().toLowerCase();
  const models = connection.models || [];
  if (!needle) return models;
  return models.filter((model) =>
    `${model.model_id} ${model.label || ""}`.toLowerCase().includes(needle),
  );
}

async function toggleModel(
  connection: ProviderConnection,
  model: ProviderModel,
  event: Event,
): Promise<void> {
  const enabled = (event.target as HTMLInputElement).checked;
  await store.saveProviderModel(
    connection.id,
    model.model_id,
    model.label || "",
    enabled,
  );
}

async function addModel(connection: ProviderConnection): Promise<void> {
  const value = (addModelText[connection.id] || "").trim();
  if (!value) return;
  await store.saveProviderModel(connection.id, value, "", true);
  addModelText[connection.id] = "";
}
</script>

<template>
  <div
    id="cp-settings"
    role="region"
    aria-label="Model settings"
    :class="{ 'cp-show': store.state.settingsOpen }"
  >
    <div class="cp-settings-head">
      <span>Model settings</span>
      <button
        id="cp-settings-close"
        type="button"
        title="Back to chat"
        aria-label="Back to chat"
        @click="store.closeModelSettings()"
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
    <div id="cp-settings-body">
      <div v-if="store.state.settingsLoading" class="cp-settings-status">
        Loading model settings…
      </div>
      <template v-else>
        <div v-if="store.state.settingsError" class="cp-settings-status cp-settings-error">
          {{ store.state.settingsError }}
        </div>
        <template v-else>
          <div class="cp-settings-note">
            <p>
              Connections store one encrypted key per provider and any number
              of models. The key is never shown again.
            </p>
          </div>
          <div
            id="cp-settings-message"
            class="cp-settings-status"
            :style="{ display: store.state.settingsMessage ? '' : 'none' }"
          >
            {{ store.state.settingsMessage }}
          </div>
          <div class="cp-settings-endpoints">
            <div
              v-for="endpoint in endpoints"
              :key="endpoint.key"
              class="cp-settings-endpoint"
            >
              <span class="cp-settings-endpoint-name">{{ endpoint.label }}</span>
              <span class="cp-settings-endpoint-url">
                {{
                  endpoint.key === "ollama"
                    ? endpoint.spec.endpoint || "Inference default"
                    : endpoint.spec.base_configured
                      ? endpoint.spec.endpoint || "Configured"
                      : "Not configured"
                }}
              </span>
            </div>
          </div>

          <div
            v-if="!allow"
            class="cp-settings-status cp-settings-warn"
          >
            Model configuration is disabled by the administrator. Chat uses
            the server default.
          </div>
          <template v-else>
            <div
              class="cp-settings-item"
              :class="{ 'cp-settings-active': !store.state.active }"
            >
              <div class="cp-settings-item-title">Server default</div>
              <div class="cp-settings-item-meta">
                Administrator-configured model
              </div>
              <button
                class="cp-settings-action"
                type="button"
                :disabled="!store.state.active"
                @click="store.activateModel(null, null)"
              >
                {{ store.state.active ? "Use" : "Active" }}
              </button>
            </div>

            <div class="cp-settings-list">
              <div
                v-for="connection in store.state.connections"
                :key="connection.id"
                class="cp-settings-item"
                :class="{
                  'cp-settings-active':
                    store.state.active?.connection === connection.id,
                }"
              >
                <div class="cp-settings-item-title">
                  {{ connection.label || connection.id }}
                </div>
                <div class="cp-settings-item-meta">
                  <span class="cp-badge">
                    {{ store.providerName(connection.provider) }}
                  </span>
                  <span class="cp-badge">
                    {{
                      connection.has_key
                        ? "Key saved"
                        : store.providerSpec(connection.provider).key_required
                          ? "No key"
                          : "No key needed"
                    }}
                  </span>
                  <span v-if="connection.cloud_consent" class="cp-badge">
                    Cloud consent
                  </span>
                  <span
                    :class="
                      store.statusFor(connection.last_test_status).cls
                    "
                  >
                    {{ store.statusFor(connection.last_test_status).text }}
                  </span>
                </div>
                <div class="cp-settings-item-meta">
                  {{
                    connection.active_model
                      ? `Active model: ${connection.active_model}`
                      : "No active model"
                  }}
                </div>
                <div class="cp-settings-item-actions">
                  <button
                    class="cp-settings-action"
                    type="button"
                    :disabled="testingId === connection.id"
                    @click="runTest(connection.id)"
                  >
                    {{
                      testingId === connection.id
                        ? "Testing…"
                        : "Test & Sync Models"
                    }}
                  </button>
                  <button
                    class="cp-settings-action"
                    type="button"
                    @click="beginEdit(connection)"
                  >
                    Edit
                  </button>
                  <button
                    class="cp-settings-action cp-settings-danger"
                    type="button"
                    @click="store.deleteProviderConnection(connection.id)"
                  >
                    Delete
                  </button>
                </div>

                <template v-if="connection.models?.length">
                  <input
                    v-model="modelFilter[connection.id]"
                    class="cp-settings-input"
                    type="text"
                    placeholder="Search models"
                    :aria-label="`Search models for ${
                      connection.label || connection.id
                    }`"
                  />
                  <div class="cp-model-list">
                    <div
                      v-for="model in filteredModels(connection)"
                      :key="model.model_id"
                      class="cp-model-row"
                    >
                      <input
                        type="checkbox"
                        :checked="!!model.enabled"
                        title="Enable this model"
                        @change="toggleModel(connection, model, $event)"
                      />
                      <span class="cp-model-name">
                        <strong>{{ model.label || model.model_id }}</strong>
                        <span v-if="model.label" class="cp-model-id">
                          {{ model.model_id }}
                        </span>
                        <span v-if="model.source === 'manual'" class="cp-badge">
                          manual
                        </span>
                      </span>
                      <button
                        class="cp-settings-action"
                        type="button"
                        :disabled="isActive(connection, model) || !model.enabled"
                        @click="
                          store.activateModel(connection.id, model.model_id)
                        "
                      >
                        {{ isActive(connection, model) ? "Active" : "Use" }}
                      </button>
                      <button
                        class="cp-settings-action cp-settings-danger"
                        type="button"
                        @click="
                          store.deleteProviderModel(
                            connection.id,
                            model.model_id,
                          )
                        "
                      >
                        Remove
                      </button>
                    </div>
                  </div>
                </template>

                <div class="cp-model-add">
                  <input
                    v-model="addModelText[connection.id]"
                    class="cp-settings-input"
                    type="text"
                    maxlength="140"
                    placeholder="Add a model ID manually"
                  />
                  <button
                    class="cp-settings-action"
                    type="button"
                    @click="addModel(connection)"
                  >
                    Add model
                  </button>
                </div>
              </div>
              <div
                v-if="!store.state.connections.length"
                class="cp-settings-status"
              >
                No provider connections yet.
              </div>
            </div>

            <div v-if="!editing" class="cp-provider-picker">
              <div class="cp-settings-form-title">
                Add a provider connection
              </div>
              <div class="cp-provider-grid">
                <button
                  v-for="card in providerCards"
                  :key="card.key"
                  class="cp-provider-card"
                  :class="{ 'cp-provider-selected': newProvider === card.key }"
                  type="button"
                  :disabled="
                    !!(card.spec.base_required && !card.spec.base_configured)
                  "
                  @click="beginAdd(card.key)"
                >
                  <span class="cp-provider-name">
                    {{ card.spec.label || card.key }}
                  </span>
                  <span class="cp-provider-note">
                    {{ providerNote(card.spec) }}
                  </span>
                </button>
              </div>
            </div>

            <div v-if="selectedProvider" class="cp-settings-form">
              <div class="cp-settings-form-title">
                {{
                  editing
                    ? "Edit connection"
                    : `Add ${selectedSpec.label || selectedProvider}`
                }}
              </div>
              <label class="cp-settings-field">
                <span class="cp-settings-label">Label</span>
                <input
                  v-model="form.label"
                  class="cp-settings-input"
                  type="text"
                  maxlength="120"
                  placeholder="e.g. Office Ollama, My OpenAI key"
                />
              </label>
              <label
                v-if="selectedSpec.key_required"
                class="cp-settings-field"
              >
                <span class="cp-settings-label">API key (write-only)</span>
                <input
                  v-model="form.key"
                  class="cp-settings-input"
                  type="password"
                  autocomplete="new-password"
                  maxlength="500"
                  :placeholder="
                    editing?.has_key
                      ? 'Key saved — leave blank to keep'
                      : 'Paste the provider key'
                  "
                />
              </label>
              <label
                v-if="editing?.has_key && selectedSpec.key_required"
                class="cp-settings-consent"
              >
                <input
                  type="checkbox"
                  :checked="form.clearKey"
                  @change="
                    form.clearKey = ($event.target as HTMLInputElement).checked
                  "
                />
                <span>
                  Remove the saved key and stop using this connection.
                </span>
              </label>
              <label
                v-if="selectedSpec.consent_required"
                class="cp-settings-consent"
              >
                <input
                  type="checkbox"
                  :checked="form.consent"
                  @change="
                    form.consent = ($event.target as HTMLInputElement).checked
                  "
                />
                <span>
                  I understand my questions, conversation history and retrieved
                  company content will be sent to this provider using my key.
                  This may leave my network. Deleting or clearing the key
                  revokes it for later requests.
                </span>
              </label>
              <div class="cp-settings-form-note">
                {{
                  selectedSpec.base_required
                    ? `Uses the administrator-configured endpoint: ${
                        selectedSpec.base_configured
                          ? selectedSpec.endpoint || "configured"
                          : "not configured."
                      }`
                    : selectedSpec.local
                      ? "Uses the local provider endpoint configured by the administrator."
                      : `Uses ${
                          selectedSpec.endpoint || "the provider's fixed endpoint"
                        }.`
                }}
              </div>
              <div class="cp-settings-form-actions">
                <button
                  class="cp-settings-save"
                  type="button"
                  :disabled="saving"
                  @click="saveConnection"
                >
                  {{ saving ? "Saving…" : "Save connection" }}
                </button>
                <button
                  class="cp-settings-action"
                  type="button"
                  @click="cancelForm"
                >
                  Cancel
                </button>
              </div>
            </div>
          </template>
        </template>
      </template>
    </div>
  </div>
</template>
