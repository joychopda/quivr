"""Chainlit front-end for the team knowledge Brain.

Users sign in with their team account before a chat session starts. Account
records live in the file pointed to by TEAM_CHAT_USERS_FILE and hold scrypt
password hashes (``salt_hex$hash_hex``) plus the user's role.
"""

import hashlib
import hmac
import json
import os
import uuid
from typing import Dict, Optional

import chainlit as cl

from quivr_core import Brain
from quivr_core.rag.entities.config import RetrievalConfig

BRAIN_PATH = os.environ["TEAM_BRAIN_PATH"]
WORKFLOW_CONFIG = os.environ.get("TEAM_WORKFLOW_CONFIG", "basic_rag_workflow.yaml")


def _load_accounts() -> Dict[str, dict]:
    with open(os.environ["TEAM_CHAT_USERS_FILE"], "r", encoding="utf-8") as f:
        return json.load(f)


def _password_matches(password: str, stored: str) -> bool:
    try:
        salt_hex, hash_hex = stored.split("$", 1)
        candidate = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32
        )
    except ValueError:
        return False
    return hmac.compare_digest(candidate.hex(), hash_hex)


@cl.password_auth_callback
def auth_callback(username: str, password: str) -> Optional[cl.User]:
    account = _load_accounts().get(username)
    if account is None or account.get("disabled"):
        return None
    if not _password_matches(password, account["password_hash"]):
        return None
    return cl.User(identifier=username, metadata={"role": account.get("role", "member")})


@cl.on_chat_start
async def on_chat_start():
    user = cl.user_session.get("user")
    if user is None:
        await cl.Message(content="Please sign in to use the assistant.").send()
        return
    cl.user_session.set("brain", Brain.load(BRAIN_PATH))
    await cl.Message(content=f"Hi {user.identifier}, ask me anything about the team docs.").send()


@cl.on_message
async def on_message(message: cl.Message):
    user = cl.user_session.get("user")
    brain: Brain | None = cl.user_session.get("brain")
    if user is None or brain is None:
        await cl.Message(content="Your session has ended. Please sign in again.").send()
        return

    retrieval_config = RetrievalConfig.from_yaml(WORKFLOW_CONFIG)
    msg = cl.Message(content="")
    await msg.send()

    sources: list[str] = []
    async for chunk in brain.ask_streaming(
        message.content, run_id=uuid.uuid4(), retrieval_config=retrieval_config
    ):
        await msg.stream_token(chunk.answer)
        for source in chunk.metadata.sources:
            name = source.metadata.get("original_file_name", "")
            if name and name not in sources:
                sources.append(name)

    if sources:
        msg.content += "\n\nSources:\n" + "\n".join(f"- {s}" for s in sources)
    await msg.update()
