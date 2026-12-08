"""Gateway that every agent tool call goes through.

Tool permissions come from a signed JSON document mapping (role, task) to the
tool names that may run, e.g. ``{"version": "2026-11", "grants": {"analyst":
{"research": ["tavily"]}}}``. The document's HMAC is checked on load; if the
document cannot be read or verified, no tool is permitted.
"""

import hashlib
import hmac
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List

from langchain_core.documents import Document

from quivr_core.llm_tools.llm_tools import LLMToolFactory


class ToolNotPermitted(PermissionError):
    pass


class AuditSink:
    def __init__(self, path: str):
        self._fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)

    def write(self, record: Dict[str, Any]) -> None:
        os.write(self._fd, (json.dumps(record, sort_keys=True) + "\n").encode())


@dataclass
class ToolGrants:
    version: str = "unavailable"
    grants: Dict[str, Dict[str, FrozenSet[str]]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str, key: bytes) -> "ToolGrants":
        try:
            with open(path, "rb") as f:
                raw = f.read()
            with open(path + ".sig", "r", encoding="utf-8") as f:
                signature = f.read().strip()
            expected = hmac.new(key, raw, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, signature):
                return cls()
            doc = json.loads(raw)
            grants = {
                role: {task: frozenset(n for n in names if n and n != "*") for task, names in tasks.items()}
                for role, tasks in doc["grants"].items()
            }
            return cls(version=str(doc["version"]), grants=grants)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return cls()

    def allowed(self, role: str, task: str) -> FrozenSet[str]:
        return self.grants.get(role, {}).get(task, frozenset())


class ToolGateway:
    def __init__(self, grants: ToolGrants, audit: AuditSink):
        self._grants = grants
        self._audit = audit

    @classmethod
    def from_env(cls) -> "ToolGateway":
        key = os.environ["TOOL_GRANTS_HMAC_KEY"].encode()
        grants = ToolGrants.load(os.environ["TOOL_GRANTS_PATH"], key)
        return cls(grants, AuditSink(os.environ["TOOL_AUDIT_LOG_PATH"]))

    def tools_for(self, role: str, task: str) -> List[str]:
        return sorted(self._grants.allowed(role, task))

    def _deny(self, tool: str, actor: str, role: str, task: str, reason: str) -> None:
        self._audit.write(
            {
                "event": "tool_denied",
                "ts": time.time(),
                "tool": tool,
                "actor": actor,
                "role": role,
                "task": task,
                "grants_version": self._grants.version,
                "reason": reason,
            }
        )
        raise ToolNotPermitted(f"{tool} is not available for {role}/{task}")

    async def run(self, tool: str, query: str, *, actor: str, role: str, task: str) -> List[Document]:
        if tool not in self._grants.allowed(role, task):
            self._deny(tool, actor, role, task, "tool not granted for role and task")
        try:
            wrapper = LLMToolFactory.create_tool(tool, {})
        except ValueError:
            self._deny(tool, actor, role, task, "tool not registered")
        response = await wrapper.tool.ainvoke(wrapper.format_input(query))
        return wrapper.format_output(response)
