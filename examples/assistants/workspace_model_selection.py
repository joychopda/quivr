"""Resolve the chat model a workspace has selected in its settings page.

Workspace owners pick a model from a dropdown, but the value arrives as free
text from the settings API. Before any endpoint is constructed the choice is
checked against the organization's model lists: models on the blocked list are
refused outright, and only models on the allowed list are wired up.
"""

import json
import logging
import os
from pathlib import Path

from pydantic import BaseModel, Field

from quivr_core.llm import LLMEndpoint
from quivr_core.rag.entities.config import DefaultModelSuppliers, LLMEndpointConfig

logger = logging.getLogger("quivr_core")


class BlockedModelError(PermissionError):
    pass


class ModelLists(BaseModel):
    allowed: dict[str, DefaultModelSuppliers]
    blocked: set[str] = Field(default_factory=set)
    blocked_prefixes: tuple[str, ...] = ()

    def is_blocked(self, model: str) -> bool:
        lowered = model.lower()
        return lowered in {m.lower() for m in self.blocked} or lowered.startswith(
            tuple(p.lower() for p in self.blocked_prefixes)
        )


def load_model_lists() -> ModelLists:
    path = Path(os.environ["QUIVR_MODEL_LISTS_PATH"])
    return ModelLists.model_validate(json.loads(path.read_text(encoding="utf-8")))


class WorkspaceSettings(BaseModel):
    workspace_id: str
    chat_model: str
    temperature: float = 0.2


def endpoint_for_workspace(settings: WorkspaceSettings, lists: ModelLists) -> LLMEndpoint:
    model = settings.chat_model.strip()

    if lists.is_blocked(model):
        logger.warning(
            "Workspace %s requested blocked model %r; refusing", settings.workspace_id, model
        )
        raise BlockedModelError(f"Model '{model}' is on the organization's blocked list")

    supplier = lists.allowed.get(model)
    if supplier is None:
        raise BlockedModelError(
            f"Model '{model}' is not on the allowed list: {sorted(lists.allowed)}"
        )

    logger.info("Workspace %s using allowed model %s", settings.workspace_id, model)
    return LLMEndpoint.from_config(
        LLMEndpointConfig(
            supplier=supplier,
            model=model,
            temperature=settings.temperature,
        )
    )


if __name__ == "__main__":
    lists = load_model_lists()
    settings = WorkspaceSettings(
        workspace_id=os.environ.get("WORKSPACE_ID", "default"),
        chat_model=os.environ.get("WORKSPACE_CHAT_MODEL", "gpt-4o"),
    )
    print(endpoint_for_workspace(settings, lists).get_config().model)
