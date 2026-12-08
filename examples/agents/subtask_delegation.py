"""Answer decomposed sub-questions with dedicated sub-agents.

Each sub-question gets its own QuivrQARAGLangGraph run. Runs are capped by a
wall-clock timeout and a graph step limit, the number of sub-agents per
request is capped, and every run is tagged with the parent run id so its
trace can be joined back to the request that spawned it.
"""

import asyncio
import logging
import re
from typing import List
from uuid import UUID, uuid4

from langchain_core.documents import Document

from quivr_core.rag.entities.chat import ChatHistory
from quivr_core.rag.quivr_rag_langgraph import QuivrQARAGLangGraph, UserTasks

logger = logging.getLogger("quivr_core")

MAX_SUBAGENTS_PER_REQUEST = 4
SUBAGENT_TIMEOUT_S = 45.0
SUBAGENT_MAX_STEPS = 12
MAX_SUBTASK_CHARS = 500
_SUBTASK_PATTERN = re.compile(r"^[\w\s\-,.;:?'\"()/%&]+$")


def is_valid_subtask(definition: object) -> bool:
    return (
        isinstance(definition, str)
        and 0 < len(definition.strip()) <= MAX_SUBTASK_CHARS
        and _SUBTASK_PATTERN.match(definition) is not None
    )


async def run_subagent(
    parent: QuivrQARAGLangGraph,
    question: str,
    history: ChatHistory,
    *,
    parent_run_id: UUID,
    timeout_s: float,
    max_steps: int,
) -> str:
    if not is_valid_subtask(question) or timeout_s <= 0 or not 0 < max_steps <= SUBAGENT_MAX_STEPS:
        raise ValueError("Refusing to start sub-agent with invalid task or limits")
    logger.info(
        "Starting sub-agent QuivrQARAGLangGraph parent_run_id=%s timeout_s=%s max_steps=%s",
        parent_run_id, timeout_s, max_steps,
    )
    sub_agent = QuivrQARAGLangGraph(
        retrieval_config=parent.retrieval_config,
        llm=parent.llm_endpoint,
        vector_store=parent.vector_store,
    )
    graph = sub_agent.build_chain()
    state = await asyncio.wait_for(
        graph.ainvoke(
            {"messages": [("user", question)], "chat_history": history, "files": ""},
            config={
                "run_id": uuid4(),
                "recursion_limit": max_steps,
                "metadata": {"parent_run_id": str(parent_run_id)},
            },
        ),
        timeout=timeout_s,
    )
    return state["messages"][-1].content if state.get("messages") else ""


async def delegate_subtasks(
    parent: QuivrQARAGLangGraph, tasks: UserTasks, history: ChatHistory, parent_run_id: UUID
) -> UserTasks:
    spawned = 0
    for task_id in tasks.ids:
        if spawned >= MAX_SUBAGENTS_PER_REQUEST:
            logger.warning("Sub-agent cap reached for run %s; remaining sub-tasks answered inline", parent_run_id)
            break
        definition = tasks(task_id).definition
        if not is_valid_subtask(definition):
            logger.warning("Skipping malformed sub-task %s for run %s", task_id, parent_run_id)
            continue
        timeout_s, max_steps = SUBAGENT_TIMEOUT_S, SUBAGENT_MAX_STEPS
        assert timeout_s > 0 and 0 < max_steps <= SUBAGENT_MAX_STEPS
        spawned += 1
        logger.info(
            "Spawning sub-agent QuivrQARAGLangGraph parent_run_id=%s task_id=%s timeout_s=%s max_steps=%s",
            parent_run_id, task_id, timeout_s, max_steps,
        )
        try:
            answer = await run_subagent(
                parent, definition, history,
                parent_run_id=parent_run_id, timeout_s=timeout_s, max_steps=max_steps,
            )
        except asyncio.TimeoutError:
            logger.warning("Sub-agent for task %s (run %s) timed out after %ss", task_id, parent_run_id, timeout_s)
            continue
        tasks.set_docs(task_id, [Document(page_content=answer, metadata={"original_file_name": "sub_agent"})])
    return tasks
