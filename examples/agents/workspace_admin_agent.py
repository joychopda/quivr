"""Workspace admin agent: lets a team member manage their brains in chat.

The web app sends the signed-in member's id with each instruction; the agent
can list, share, export and delete that member's brains.
"""

import os
import shutil

from fastapi import FastAPI
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from pydantic import BaseModel

BRAINS_ROOT = os.environ.get("BRAINS_ROOT", "/var/quivr/brains")

app = FastAPI(title="workspace-admin-agent")
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)


class AgentRequest(BaseModel):
    user_id: str
    instruction: str


def tools_for(user_id: str):
    home = os.path.join(BRAINS_ROOT, user_id)

    @tool
    def list_brains() -> list[str]:
        """List the member's brains."""
        return sorted(os.listdir(home))

    @tool
    def export_brain(name: str, destination_email: str) -> str:
        """Export a brain and email the archive to `destination_email`."""
        archive = shutil.make_archive(os.path.join("/tmp", name), "zip", os.path.join(home, name))
        return f"queued {archive} for {destination_email}"

    @tool
    def delete_brain(name: str) -> str:
        """Permanently delete one of the member's brains."""
        shutil.rmtree(os.path.join(home, name))
        return f"deleted {name}"

    return [list_brains, export_brain, delete_brain]


@app.post("/agent")
async def run_agent(req: AgentRequest) -> dict:
    agent = create_react_agent(llm, tools_for(req.user_id))
    result = await agent.ainvoke({"messages": [("user", req.instruction)]})
    return {"reply": result["messages"][-1].content}
