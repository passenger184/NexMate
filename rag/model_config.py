"""Per-request model configuration (BYOK) for the inference service.

Frappe owns the provider connection, key and active model; this object only
carries the bounded, server-derived values for one turn. It is dependency-free
apart from the provider registry so it can be unit-tested offline.
"""

from dataclasses import dataclass

from rag.providers import (
    CLOUD_PROVIDERS,
    CONSENT_DATA_CLASSES,
    LOCAL_PROVIDERS,
    PROVIDER_KEYS,
    PROVIDER_PRESETS,
    provider_for,
)


@dataclass(frozen=True)
class ModelConfig:
    provider: str
    model: str
    base_url: str | None = None
    api_key: str | None = None
    cloud_consent: bool = False
    data_classes: tuple[str, ...] = ()

    @classmethod
    def from_payload(cls, payload: dict) -> "ModelConfig":
        return cls(
            provider=payload["provider"],
            model=payload["model"],
            base_url=payload.get("base_url") or None,
            api_key=payload.get("api_key") or None,
            cloud_consent=bool(payload.get("cloud_consent")),
            data_classes=tuple(payload.get("data_classes") or ()),
        )

    def litellm_model(self) -> str:
        return provider_for(self.provider).model_string(self.model)

    def completion_kwargs(self) -> dict:
        from rag.providers import completion_kwargs
        return completion_kwargs(provider_for(self.provider), self)

    def egress_grant(self) -> dict:
        if self.provider in LOCAL_PROVIDERS:
            return {"provider": self.provider, "local": True}
        return {
            "provider": self.provider,
            "local": False,
            "cloud_consent": self.cloud_consent,
            "data_classes": list(self.data_classes),
        }


__all__ = [
    "CLOUD_PROVIDERS", "LOCAL_PROVIDERS", "PROVIDER_KEYS", "PROVIDER_PRESETS",
    "ModelConfig", "provider_for",
]
