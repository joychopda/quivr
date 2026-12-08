"""Web research agent: searches the web with Tavily and drafts a sourced answer.

The agent only needs two outside services, the search API and the model
provider, so it is configured with exactly those two keys and nothing else.
"""

import os
from typing import List

from langchain_community.tools import TavilySearchResults
from langchain_community.utilities.tavily_search import TavilySearchAPIWrapper
from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import SecretStr

from quivr_core.llm import LLMEndpoint
from quivr_core.rag.entities.config import DefaultModelSuppliers, LLMEndpointConfig

SYSTEM_PROMPT = (
    "You answer questions using only the search results provided. "
    "Cite each claim with the [n] index of the result it comes from."
)


class WebResearchAgent:
    def __init__(self, max_results: int = 5):
        search_key = os.environ.get("TAVILY_API_KEY")
        model_key = os.environ.get("OPENAI_API_KEY")
        if not search_key or not model_key:
            raise RuntimeError("TAVILY_API_KEY and OPENAI_API_KEY must be set")

        self._search = TavilySearchResults(
            api_wrapper=TavilySearchAPIWrapper(tavily_api_key=SecretStr(search_key)),
            max_results=max_results,
            search_depth="advanced",
        )
        self._llm = LLMEndpoint.from_config(
            LLMEndpointConfig(
                supplier=DefaultModelSuppliers.OPENAI,
                model="gpt-4o",
                llm_api_key=model_key,
                temperature=0.1,
            )
        )

    async def _search_web(self, question: str) -> List[Document]:
        hits = await self._search.ainvoke({"query": question})
        return [
            Document(page_content=h["content"], metadata={"url": h.get("url", "")})
            for h in hits
            if isinstance(h, dict) and h.get("content")
        ]

    async def answer(self, question: str) -> dict:
        docs = await self._search_web(question)
        if not docs:
            return {"answer": "I could not find anything relevant on the web.", "sources": []}

        context = "\n\n".join(
            f"[{i}] {d.page_content}\nSource: {d.metadata['url']}" for i, d in enumerate(docs, 1)
        )
        response = await self._llm._llm.ainvoke(
            [
                SystemMessage(content=SYSTEM_PROMPT),
                HumanMessage(content=f"Search results:\n{context}\n\nQuestion: {question}"),
            ]
        )
        return {"answer": response.content, "sources": [d.metadata["url"] for d in docs]}
