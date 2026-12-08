"""Conversational assistant over a brain's vector store, with every model exchange logged.

Each request to the chat model (rewrite step, answer step and streamed
answers) is written to the `quivr_core.llm` logger with the conversation id,
model name, prompt, response and latency, and failures are logged before
they propagate.
"""

import logging
import time
import uuid
from typing import AsyncIterator

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.vectorstores import VectorStore

from quivr_core.llm import LLMEndpoint

llm_logger = logging.getLogger("quivr_core.llm")

REWRITE_PROMPT = "Rewrite the user's question as a standalone search query. Return only the query."
ANSWER_PROMPT = "Answer using only the provided context. Say you don't know if it is not there."


class ChatAssistant:
    def __init__(self, llm: LLMEndpoint, vector_store: VectorStore, k: int = 4):
        self._llm = llm
        self._model_name = llm.get_config().model
        self._vector_store = vector_store
        self._k = k

    def _log_request(self, conversation_id: str, step: str, messages: list[BaseMessage]) -> None:
        llm_logger.info(
            "llm.request conversation=%s step=%s model=%s messages=%s",
            conversation_id, step, self._model_name,
            [{"role": m.type, "content": m.content} for m in messages],
        )

    def _log_response(self, conversation_id: str, step: str, content: str, started: float) -> None:
        llm_logger.info(
            "llm.response conversation=%s step=%s model=%s latency_ms=%d content=%r",
            conversation_id, step, self._model_name, (time.monotonic() - started) * 1000, content,
        )

    async def _invoke(self, conversation_id: str, step: str, messages: list[BaseMessage]) -> str:
        self._log_request(conversation_id, step, messages)
        started = time.monotonic()
        try:
            result: AIMessage = await self._llm._llm.ainvoke(messages)
        except Exception:
            llm_logger.exception("llm.error conversation=%s step=%s model=%s", conversation_id, step, self._model_name)
            raise
        content = str(result.content)
        self._log_response(conversation_id, step, content, started)
        return content

    async def _context_for(self, conversation_id: str, question: str) -> str:
        query = await self._invoke(
            conversation_id, "rewrite",
            [SystemMessage(content=REWRITE_PROMPT), HumanMessage(content=question)],
        )
        docs = await self._vector_store.asimilarity_search(query, k=self._k)
        return "\n\n".join(d.page_content for d in docs)

    async def answer(self, question: str, conversation_id: str | None = None) -> str:
        conversation_id = conversation_id or str(uuid.uuid4())
        context = await self._context_for(conversation_id, question)
        return await self._invoke(
            conversation_id, "answer",
            [SystemMessage(content=ANSWER_PROMPT), HumanMessage(content=f"Context:\n{context}\n\nQuestion: {question}")],
        )

    async def answer_stream(self, question: str, conversation_id: str | None = None) -> AsyncIterator[str]:
        conversation_id = conversation_id or str(uuid.uuid4())
        context = await self._context_for(conversation_id, question)
        messages = [SystemMessage(content=ANSWER_PROMPT), HumanMessage(content=f"Context:\n{context}\n\nQuestion: {question}")]
        self._log_request(conversation_id, "answer_stream", messages)
        started = time.monotonic()
        chunks: list[str] = []
        try:
            async for chunk in self._llm._llm.astream(messages):
                text = str(chunk.content)
                chunks.append(text)
                yield text
        except Exception:
            llm_logger.exception("llm.error conversation=%s step=answer_stream model=%s", conversation_id, self._model_name)
            raise
        finally:
            self._log_response(conversation_id, "answer_stream", "".join(chunks), started)
