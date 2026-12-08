"""Support triage agent: classifies a ticket, looks up related docs, drafts a reply.

Each model call and tool call is recorded as an OpenTelemetry span carrying the
agent id, the activity kind and timing. Ticket text, prompts and model output
are never attached to spans.
"""

import os
from typing import List, Literal

from langchain_core.documents import Document
from langchain_core.messages import HumanMessage, SystemMessage
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel

from quivr_core import Brain
from quivr_core.llm import LLMEndpoint

AGENT_ID = "support-triage"
tracer = trace.get_tracer("quivr_core.agents.support_triage")


class TicketClass(BaseModel):
    category: Literal["billing", "bug", "how_to", "account", "other"]
    urgent: bool


class SupportTriageAgent:
    def __init__(self, llm: LLMEndpoint, brain: Brain):
        self._llm = llm
        self._brain = brain
        self._tenant = os.environ.get("QUIVR_TENANT_ID", "default")

    def _span(self, activity: str, name: str):
        return tracer.start_as_current_span(
            f"{AGENT_ID}.{name}",
            attributes={
                "agent.id": AGENT_ID,
                "agent.tenant": self._tenant,
                "agent.activity": activity,
                "agent.step": name,
            },
        )

    async def _classify(self, ticket: str) -> TicketClass:
        with self._span("agent_to_llm", "classify") as span:
            model = self._llm._llm.with_structured_output(TicketClass)
            result = await model.ainvoke(
                [SystemMessage(content="Classify this support ticket."), HumanMessage(content=ticket)]
            )
            span.set_attribute("ticket.category", result.category)
            return result

    async def _lookup_docs(self, ticket: str) -> List[Document]:
        with self._span("tool_call", "search_brain") as span:
            results = await self._brain.asearch(ticket, n_results=4)
            span.set_attribute("tool.result_count", len(results))
            return [r.chunk for r in results]

    async def _draft_reply(self, ticket: str, label: TicketClass, docs: List[Document]) -> str:
        with self._span("agent_to_llm", "draft_reply") as span:
            context = "\n\n".join(d.page_content for d in docs)
            response = await self._llm._llm.ainvoke(
                [
                    SystemMessage(content=f"Draft a reply for a {label.category} ticket using the docs below.\n{context}"),
                    HumanMessage(content=ticket),
                ]
            )
            span.set_attribute("llm.output_chars", len(str(response.content)))
            return str(response.content)

    async def handle(self, ticket: str) -> dict:
        with self._span("agent_run", "handle_ticket") as span:
            try:
                label = await self._classify(ticket)
                docs = await self._lookup_docs(ticket)
                reply = await self._draft_reply(ticket, label, docs)
            except Exception as exc:
                span.set_attribute("error.type", type(exc).__name__)
                span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                raise
            span.set_attribute("ticket.urgent", label.urgent)
            return {"category": label.category, "urgent": label.urgent, "reply": reply}
