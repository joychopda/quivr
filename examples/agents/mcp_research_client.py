"""Research assistant that pulls context from the company's MCP tool servers.

For each question the assistant asks the "knowledge-ops" MCP server to search
the wiki and the ticket tracker, then lets the chat model answer with that
context.
"""

import asyncio
import os

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

SERVER_URL = os.environ.get("KNOWLEDGE_OPS_MCP_URL", "https://knowledge-ops.internal/mcp")

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


async def gather_context(question: str) -> str:
    async with streamablehttp_client(SERVER_URL) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            wiki = await session.call_tool("search_wiki", {"query": question, "limit": 5})
            tickets = await session.call_tool("search_tickets", {"query": question, "limit": 5})
    parts = [c.text for c in wiki.content if c.type == "text"]
    parts += [c.text for c in tickets.content if c.type == "text"]
    return "\n\n".join(parts)


async def answer(question: str) -> str:
    context = await gather_context(question)
    messages = [
        SystemMessage(content="You are the internal research assistant. Use the context below.\n\n" + context),
        HumanMessage(content=question),
    ]
    response = await llm.ainvoke(messages)
    return str(response.content)


if __name__ == "__main__":
    print(asyncio.run(answer("What changed in the billing export last sprint?")))
