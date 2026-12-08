"""Answer questions over a brain, dropping retrieved chunks that carry
text a reader would not see when the original document is rendered."""

import asyncio
import json
import logging
import os
import re
import unicodedata
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from quivr_core import Brain

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Answer the question using only the reference passages provided by the user. "
    "If the passages do not contain the answer, say you do not know."
)

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_HIDDEN_STYLE = re.compile(
    r"style\s*=\s*[\"'][^\"']*("
    r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?\b"
    r"|font-size\s*:\s*0(?:\.\d+)?(?:px|pt|em)?\b"
    r"|color\s*:\s*(?:#f{3}(?:f{3})?|white)\b"
    r")",
    re.IGNORECASE,
)
_HIDDEN_ATTR = re.compile(r"<[^>]+\shidden(?:\s|>|=)", re.IGNORECASE)
_BIDI_CONTROLS = {"‪", "‫", "‬", "‭", "‮",
                  "⁦", "⁧", "⁨", "⁩"}


def find_hidden_content(text: str) -> list[str]:
    """Return the reasons a passage contains content invisible to a human reader."""
    reasons: list[str] = []
    if _HTML_COMMENT.search(text):
        reasons.append("html_comment")
    if _HIDDEN_STYLE.search(text) or _HIDDEN_ATTR.search(text):
        reasons.append("css_hidden_text")
    if any(ch in _BIDI_CONTROLS for ch in text):
        reasons.append("bidi_override")
    if any(unicodedata.category(ch) == "Cf" for ch in text):
        reasons.append("zero_width_or_format_char")
    if any(unicodedata.category(ch) in ("Co", "Cn") for ch in text):
        reasons.append("private_or_unassigned_codepoint")
    return reasons


def visible_passages(chunks: list[str]) -> list[str]:
    """Keep only passages with no hidden or invisible content."""
    kept: list[str] = []
    for index, chunk in enumerate(chunks):
        reasons = find_hidden_content(chunk)
        if reasons:
            logger.warning("Dropping retrieved chunk %d: %s", index, ",".join(reasons))
            continue
        kept.append(chunk)
    return kept


async def answer(brain: Brain, question: str) -> str:
    question_reasons = find_hidden_content(question)
    if question_reasons:
        raise ValueError(f"Question rejected: {','.join(question_reasons)}")

    results = await brain.asearch(question, n_results=6)
    passages = visible_passages([r.chunk.page_content for r in results])
    if not passages:
        return "No usable reference passages were found for this question."

    llm = ChatOpenAI(model=os.getenv("QUIVR_CHAT_MODEL", "gpt-4o-mini"), temperature=0)
    references = json.dumps({"reference_passages": passages}, ensure_ascii=False)
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=references),
        HumanMessage(content=question),
    ]
    response = await llm.ainvoke(messages)
    return str(response.content)


async def main() -> None:
    brain = await Brain.afrom_files(
        name="handbook", file_paths=[Path("data/employee_handbook.md")]
    )
    print(await answer(brain, "How many vacation days do new employees get?"))


if __name__ == "__main__":
    asyncio.run(main())
