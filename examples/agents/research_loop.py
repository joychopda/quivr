"""Multi-round retrieval for questions the first vector search can't cover.

Each round searches the brain with the current query and keeps chunks within
the distance cutoff. Rounds stop as soon as enough relevant chunks have been
collected, a round adds nothing new, the round limit is reached, or the time
budget runs out; the model's follow-up query is only used to pick the next
search, never to decide whether to keep going.
"""

import time
from typing import Dict, List

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from quivr_core import Brain
from quivr_core.llm import LLMEndpoint

MAX_ROUNDS = 4
MAX_DISTANCE = 0.35
TARGET_CHUNKS = 8
TIME_BUDGET_S = 20.0


class FollowUp(BaseModel):
    query: str = Field(description="Search query for information still missing from the context")


class BoundedResearchLoop:
    def __init__(self, brain: Brain, llm: LLMEndpoint, n_results: int = 6):
        self._brain = brain
        self._llm = llm
        self._n_results = n_results

    async def _next_query(self, question: str, docs: List[Document]) -> str:
        context = "\n\n".join(d.page_content for d in docs)
        planner = self._llm._llm.with_structured_output(FollowUp)
        follow_up = await planner.ainvoke(
            [
                SystemMessage(content="Propose one search query for what the context is still missing."),
                HumanMessage(content=f"Question: {question}\n\nContext:\n{context}"),
            ]
        )
        return follow_up.query.strip()[:300] or question

    async def gather_context(self, question: str) -> List[Document]:
        collected: Dict[str, Document] = {}
        query = question
        deadline = time.monotonic() + TIME_BUDGET_S
        for round_no in range(1, MAX_ROUNDS + 1):
            results = await self._brain.asearch(query, n_results=self._n_results)
            relevant = [r.chunk for r in results if r.distance <= MAX_DISTANCE]
            new = [d for d in relevant if d.page_content not in collected]
            for doc in new:
                collected[doc.page_content] = doc
            if len(collected) >= TARGET_CHUNKS or not new:
                break
            if round_no == MAX_ROUNDS or time.monotonic() >= deadline:
                break
            query = await self._next_query(question, list(collected.values()))
        return list(collected.values())[:TARGET_CHUNKS]

    async def answer(self, question: str) -> str:
        docs = await self.gather_context(question)
        if not docs:
            return "I couldn't find relevant information in this brain."
        context = "\n\n".join(d.page_content for d in docs)
        response = await self._llm._llm.ainvoke(
            [
                SystemMessage(content="Answer the question using only the context provided."),
                HumanMessage(content=f"Context:\n{context}\n\nQuestion: {question}"),
            ]
        )
        return str(response.content)
