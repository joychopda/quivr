"""Brain question answering with an append-only audit trail for every model call.

Each request gets a trace id that links its retrieval and generation records.
Records are JSON lines written with O_APPEND to a day-partitioned directory;
files are opened write-only/append, never rewritten, and are retained for
QUIVR_AUDIT_RETENTION_DAYS by the storage lifecycle rule on that volume. If a
record cannot be written the request fails instead of returning an answer.
"""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.vectorstores import VectorStore

from quivr_core.llm import LLMEndpoint

SERVICE_IDENTITY = os.environ.get("QUIVR_SERVICE_ACCOUNT", "quivr-rag-service")


class AuditSinkUnavailable(RuntimeError):
    pass


class AppendOnlyAuditLog:
    def __init__(self, root: Path, retention_days: int):
        if retention_days <= 0:
            raise ValueError("retention_days must be positive")
        self._root = root
        self._retention = timedelta(days=retention_days)

    @classmethod
    def from_env(cls) -> "AppendOnlyAuditLog":
        return cls(Path(os.environ["QUIVR_AUDIT_DIR"]), int(os.environ["QUIVR_AUDIT_RETENTION_DAYS"]))

    def append(self, record: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc)
        record = {**record, "logged_at": now.isoformat(), "retain_until": (now + self._retention).isoformat()}
        line = (json.dumps(record, sort_keys=True, default=str) + "\n").encode("utf-8")
        path = self._root / f"{now:%Y/%m/%d}" / "decisions.jsonl"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
            try:
                os.write(fd, line)
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError as exc:
            raise AuditSinkUnavailable(f"Audit write failed for trace {record.get('trace_id')}") from exc


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Answer:
    trace_id: str
    text: str
    source_ids: list[str]


class AnswerService:
    def __init__(self, llm: LLMEndpoint, vector_store: VectorStore, audit: AppendOnlyAuditLog, k: int = 4):
        self._llm = llm
        self._vector_store = vector_store
        self._audit = audit
        self._k = k

    def answer(self, question: str, user_id: str, brain_id: str) -> Answer:
        trace_id = str(uuid.uuid4())
        base = {"trace_id": trace_id, "initiating_user": user_id, "service_identity": SERVICE_IDENTITY, "brain_id": brain_id}

        docs = self._vector_store.similarity_search_with_score(question, k=self._k)
        retrieved = [
            {"doc_id": d.metadata.get("id"), "source": d.metadata.get("source"),
             "chunk_hash": sha256(d.page_content), "score": float(score)}
            for d, score in docs
        ]
        self._audit.append({**base, "step": "retrieval", "query_hash": sha256(question), "retrieved": retrieved})

        context = "\n\n".join(d.page_content for d, _ in docs)
        messages = [
            SystemMessage(content="Answer from the context only."),
            HumanMessage(content=f"Context:\n{context}\n\nQuestion: {question}"),
        ]
        prompt_text = "\n".join(str(m.content) for m in messages)
        config = self._llm.get_config()
        started = datetime.now(timezone.utc)
        response = self._llm._llm.invoke(messages)
        output = str(response.content)

        self._audit.append({
            **base,
            "step": "generation",
            "model_id": config.model,
            "model_supplier": config.supplier.value,
            "model_version": response.response_metadata.get("model_name") or response.response_metadata.get("model"),
            "temperature": config.temperature,
            "input_hash": sha256(prompt_text),
            "retrieved_doc_ids": [r["doc_id"] for r in retrieved],
            "output": output,
            "inference_started_at": started.isoformat(),
        })
        return Answer(trace_id=trace_id, text=output, source_ids=[r["doc_id"] for r in retrieved])
