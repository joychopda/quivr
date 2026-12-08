"""Route assistant traffic to an LLM endpoint chosen from the organization's model registry.

The registry of approved chat models is maintained by the platform team and
shipped to every deployment as a JSON file (path in QUIVR_MODEL_REGISTRY_PATH).
A workspace may ask for any model by name, but an endpoint is only built for
entries that appear in that registry.
"""

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from quivr_core.llm import LLMEndpoint
from quivr_core.rag.entities.config import DefaultModelSuppliers, LLMEndpointConfig

logger = logging.getLogger("quivr_core")


class ModelNotApprovedError(ValueError):
    """Raised when a requested model is not present in the approved registry."""


@dataclass(frozen=True)
class ApprovedModel:
    supplier: DefaultModelSuppliers
    model: str
    base_url: str | None
    env_variable_name: str


def load_approved_models(path: str | None = None) -> dict[str, ApprovedModel]:
    registry_path = Path(path or os.environ["QUIVR_MODEL_REGISTRY_PATH"])
    raw = json.loads(registry_path.read_text(encoding="utf-8"))
    approved: dict[str, ApprovedModel] = {}
    for entry in raw["approved_models"]:
        approved[entry["model"]] = ApprovedModel(
            supplier=DefaultModelSuppliers(entry["supplier"]),
            model=entry["model"],
            base_url=entry.get("base_url"),
            env_variable_name=entry["env_variable_name"],
        )
    if not approved:
        raise RuntimeError(f"Model registry at {registry_path} lists no approved models")
    return approved


class ApprovedModelRouter:
    def __init__(self, approved_models: dict[str, ApprovedModel], default_model: str):
        if default_model not in approved_models:
            raise ModelNotApprovedError(
                f"Default model '{default_model}' is not in the approved registry"
            )
        self._approved = approved_models
        self._default_model = default_model

    @classmethod
    def from_environment(cls) -> "ApprovedModelRouter":
        approved = load_approved_models()
        return cls(approved, os.environ.get("QUIVR_DEFAULT_MODEL", "gpt-4o"))

    def resolve(self, requested_model: str | None) -> ApprovedModel:
        name = (requested_model or self._default_model).strip()
        entry = self._approved.get(name)
        if entry is None:
            logger.warning("Rejected request for unapproved model %r", name)
            raise ModelNotApprovedError(
                f"Model '{name}' is not approved. Choose one of: {sorted(self._approved)}"
            )
        return entry

    def endpoint_for(self, requested_model: str | None = None) -> LLMEndpoint:
        entry = self.resolve(requested_model)
        logger.info("Building endpoint for approved model %s (%s)", entry.model, entry.supplier)
        return LLMEndpoint.from_config(
            LLMEndpointConfig(
                supplier=entry.supplier,
                model=entry.model,
                llm_base_url=entry.base_url,
                env_variable_name=entry.env_variable_name,
            )
        )


if __name__ == "__main__":
    router = ApprovedModelRouter.from_environment()
    llm = router.endpoint_for(os.environ.get("WORKSPACE_MODEL"))
    print(llm.get_config().model)
