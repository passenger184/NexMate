## Why

The BYOK connection's single `cloud_consent` boolean conflated "a key is
saved" with "send every private data class to this provider." `SECURITY.md`
already says provider configuration is not consent, but the inference default
granted every data class to the configured provider, and the UI offered one
broad checkbox. The owner approved a per-connection, per-class consent model:
default off, easy one-click enable, local providers unaffected, enforced at
the single egress boundary.

## What Changes

- A cloud connection has a master consent switch and four independent class
  switches: prompt text, conversation history, company documents/code, and
  live ERP results. All default off.
- The provider key is not consent. A cloud connection may be saved with the
  master off; using it is refused until the master and the needed class are
  enabled.
- The gateway sends only the selected classes in the server-derived
  `model_config`; inference validates the closed set and enforces it for
  generation, corrective retries, NLU, condensation, embeddings and judges.
- A grant is provider-scoped, class-scoped and request-scoped. Revocation
  affects the next call; an in-flight call is not retroactively blocked.
- Local providers (Ollama, LM Studio) need no cloud consent. The
  server-default cloud provider has no implicit grant.
- The UI gains a Cloud data consent section with a master switch, four class
  switches, a provider-naming warning, a connection badge and a compact chat
  label (`Cloud: off`, `Local`, or the enabled classes).
- Secrets are excluded regardless of consent; the active BYOK key is included
  in the egress secret scan.
- Existing connections migrate with their master value and every class off;
  no automatic all-on migration.

## Impact

- `frappe_app/erpnext_ai_copilot/provider_config.py`, `api.py`, the
  `NexMate Provider Connection` DocType, `service/auth.py`,
  `rag/egress.py`, `rag/model_config.py`, `rag/generator.py`.
- `frappe_app/frontend/src/components/ProviderSettings.vue`,
  `Composer.vue`, `services/chatStore.ts`, `lib/types.ts`, `styles/copilot.css`.
- `SECURITY.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `README.md`,
  `DEVELOPMENT.md` and the OpenSpec specs.
- No production write, production migration, shared tenancy, remote
  embedding or server-default cloud grant is authorized.
