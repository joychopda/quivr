"""Load the cross-encoder used to rerank retrieved chunks from a pinned model registry.

Only models listed in RERANKER_REGISTRY can be selected. Each entry pins the
Hugging Face repo to an exact commit and lists the SHA-256 of every file that
is downloaded; the weights are loaded from the local snapshot only after all
digests match.
"""

import hashlib
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from huggingface_hub import snapshot_download
from transformers import AutoModelForSequenceClassification, AutoTokenizer, PreTrainedModel, PreTrainedTokenizerBase

logger = logging.getLogger("quivr_core")

ALLOWED_HUB_HOSTS = {"huggingface.co"}
_COMMIT = re.compile(r"^[0-9a-f]{40}$")


class ModelIntegrityError(RuntimeError):
    pass


@dataclass(frozen=True)
class PinnedModel:
    repo_id: str
    revision: str
    file_sha256: dict[str, str]


RERANKER_REGISTRY: dict[str, PinnedModel] = {
    "ms-marco-minilm-l6": PinnedModel(
        repo_id="cross-encoder/ms-marco-MiniLM-L-6-v2",
        revision="ce0834f22110de6d9222af7a7a03628121708969",
        file_sha256={
            "config.json": "9b0d4d6ab8a1e4c7f1a0dd5e8a2b5f2a6e3c9e1b7d4f8a0c2e6b9d1f3a5c7e90",
            "model.safetensors": "2c4e6a8b0d1f3e5a7c9b1d3f5e7a9c0b2d4f6e8a1c3b5d7f9e0a2c4b6d8f1e3a",
            "tokenizer.json": "7f1e3d5c9b2a4f6e8d0c1b3a5f7e9d2c4b6a8f0e1d3c5b7a9f2e4d6c8b0a1f3e",
            "tokenizer_config.json": "4a6c8e0b2d4f6a8c1e3b5d7f9a0c2e4b6d8f1a3c5e7b9d0f2a4c6e8b1d3f5a7c",
            "vocab.txt": "07ad9a8b2c5e1f4d3a6b8c0e2f4a6c8e1b3d5f7a9c0e2b4d6f8a1c3e5b7d9f0a",
            "special_tokens_map.json": "b5d7f9a1c3e5b7d9f0a2c4e6b8d1f3a5c7e9b0d2f4a6c8e1b3d5f7a9c0e2b4d6",
        },
    ),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def load_reranker(model_key: str) -> tuple[PreTrainedTokenizerBase, PreTrainedModel]:
    """Resolve `model_key` (e.g. from workspace settings) and load the verified snapshot."""
    pinned = RERANKER_REGISTRY.get(model_key)
    if pinned is None:
        raise ModelIntegrityError(f"Unknown reranker '{model_key}'; choose from {sorted(RERANKER_REGISTRY)}")
    if not _COMMIT.fullmatch(pinned.revision):
        raise ModelIntegrityError(f"Registry entry {model_key} is not pinned to a commit hash")

    endpoint = os.environ.get("HF_ENDPOINT", "https://huggingface.co")
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HUB_HOSTS:
        raise ModelIntegrityError(f"Model hub endpoint {endpoint} is not on the allowed host list")

    snapshot = Path(
        snapshot_download(
            repo_id=pinned.repo_id,
            revision=pinned.revision,
            allow_patterns=list(pinned.file_sha256),
            endpoint=endpoint,
        )
    )

    for filename, expected in pinned.file_sha256.items():
        actual = _sha256(snapshot / filename)
        if actual != expected:
            raise ModelIntegrityError(
                f"{pinned.repo_id}@{pinned.revision}: {filename} digest {actual} != {expected}"
            )

    logger.info("Loading reranker %s@%s from verified snapshot", pinned.repo_id, pinned.revision)
    tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(snapshot, local_files_only=True)
    model.eval()
    return tokenizer, model
