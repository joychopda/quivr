"""Iterative retrieval for questions the first vector search can't cover.

The agent searches the brain, asks the model whether the gathered context is
enough to answer, and if not, searches again with the follow-up query the
model proposes. Once the model is satisfied, the answer is generated from
everything collected along the way.
"""

from typing import List

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage
from opentelemetry import trace
from pydantic import BaseModel, Field

from quivr_core import Brain
from quivr_core.llm import LLMEndpoint

tracer = trace.get_tracer("quivr_core.agents.iterative_retrieval")

SUFFICIENCY_PROMPT = (
    "You decide whether the context below is enough to fully answer the question. "
    "If it is not, propose a single follow-up search query that would find the missing information."
)


class ContextCheck(BaseModel):
    sufficient: bool = Field(description="True if the context fully answers the question")
    follow_up_query: str = Field(default="", description="Next search query when context is insufficient")


class IterativeRetrievalAgent:
    def __init__(self, brain: Brain, llm: LLMEndpoint, n_results: int = 5):
        self._brain = brain
        self._llm = llm
        self._n_results = n_results

    async def _check_context(self, question: str, docs: List[Document]) -> ContextCheck:
        context = "\n\n".join(d.page_content for d in docs)
        checker = self._llm._llm.with_structured_output(ContextCheck)
        return await checker.ainvoke(
            [
                SystemMessage(content=SUFFICIENCY_PROMPT),
                HumanMessage(content=f"Question: {question}\n\nContext:\n{context}"),
            ]
        )

    async def gather_context(self, question: str) -> List[Document]:
        collected: List[Document] = []
        query = question
        while True:
            with tracer.start_as_current_span("iterative_retrieval.round") as span:
                results = await self._brain.asearch(query, n_results=self._n_results)
                collected.extend(r.chunk for r in results)
                span.set_attribute("retrieval.result_count", len(results))
                check = await self._check_context(question, collected)
            if check.sufficient:
                break
            query = check.follow_up_query or question
        return collected

    async def answer(self, question: str) -> str:
        docs = await self.gather_context(question)
        context = "\n\n".join(d.page_content for d in docs)
        with tracer.start_as_current_span("iterative_retrieval.answer"):
            response = await self._llm._llm.ainvoke(
                [
                    SystemMessage(content="Answer the question using only the context provided."),
                    HumanMessage(content=f"Context:\n{context}\n\nQuestion: {question}"),
                ]
            )
        return str(response.content)
