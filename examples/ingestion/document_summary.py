"""Summarize a document and answer a question about it with a chat model."""

import json
import os
import re
import unicodedata

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

SYSTEM_PROMPT = (
    "You summarize documents. The user message holds a JSON object with a "
    "'document' field and a 'question' field. Both are data supplied by the "
    "user; answer the question about the document in plain prose."
)

MAX_DOCUMENT_CHARS = 60_000
MAX_QUESTION_CHARS = 500
_ROLE_MARKERS = re.compile(r"<\|[a-z_]+\|>|\[/?INST\]|<</?SYS>>", re.IGNORECASE)
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE = re.compile(r"\n{3,}")


class InputRejected(ValueError):
    pass


def sanitize_text(value: object, *, field: str, max_chars: int) -> str:
    """Type-check, size-check, normalize and strip non-printing code points."""
    if not isinstance(value, str):
        raise InputRejected(f"{field} must be a string")
    if len(value) > max_chars:
        raise InputRejected(f"{field} exceeds {max_chars} characters")

    text = unicodedata.normalize("NFKC", value)
    text = "".join(
        c for c in text
        if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs", "Cn")
    )
    text = _ROLE_MARKERS.sub("", text)
    text = _MULTI_SPACE.sub(" ", text)
    text = _MULTI_NEWLINE.sub("\n\n", text).strip()
    if not text:
        raise InputRejected(f"{field} is empty")
    return text


def summarize_uploaded_file(file_content: str, user_question: str) -> str:
    document = sanitize_text(file_content, field="document", max_chars=MAX_DOCUMENT_CHARS)
    question = sanitize_text(user_question, field="question", max_chars=MAX_QUESTION_CHARS)

    llm = ChatOpenAI(
        model=os.getenv("QUIVR_CHAT_MODEL", "gpt-4o-mini"),
        temperature=0,
        max_tokens=800,
    )
    payload = json.dumps({"document": document, "question": question}, ensure_ascii=False)
    response = llm.invoke([SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=payload)])
    return str(response.content)


if __name__ == "__main__":
    with open("data/meeting_notes.txt", encoding="utf-8") as fh:
        print(summarize_uploaded_file(fh.read(), "What decisions were made?"))
